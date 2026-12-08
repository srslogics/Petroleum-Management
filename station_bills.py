"""Bills sent by managers to the owner of their station."""

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass

from database import transaction


BILL_SCHEMA = """
CREATE TABLE IF NOT EXISTS station_bills (
    id INTEGER PRIMARY KEY,
    station_id INTEGER NOT NULL REFERENCES stations(id),
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    uploaded_at TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime TEXT NOT NULL,
    digest TEXT NOT NULL,
    content TEXT NOT NULL,
    UNIQUE (station_id, uploaded_by, digest)
);
CREATE INDEX IF NOT EXISTS station_bills_by_date ON station_bills(station_id, id DESC);
CREATE INDEX IF NOT EXISTS station_bills_by_manager ON station_bills(station_id, uploaded_by, id DESC);
"""

BILL_MAX_BYTES = 4 * 1024 * 1024
BILL_BODY_LIMIT = 4 * ((BILL_MAX_BYTES + 2) // 3) + 4096
BILL_FILE_ROUTE = re.compile(r"/bills/([0-9]{1,18})/file")
BILL_EXTENSIONS = {
    "application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
}


@dataclass(frozen=True)
class BillFile:
    content: bytes
    mime: str


def bill_mime(content):
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def station_bills_route(db, user, method, route, body, query, *, now, fail, required_note):
    if route != "/bills" and not route.startswith("/bills/"):
        return None

    scope = "b.station_id = ?"
    args = (user["station_id"],)
    if user["role"] == "manager":
        scope += " AND b.uploaded_by = ?"
        args += (user["id"],)

    if method == "GET" and route == "/bills":
        before = query.get("before", [""])[0]
        if before:
            if not re.fullmatch(r"[0-9]{1,18}", before):
                fail("Choose a valid page of bills.")
            scope += " AND b.id < ?"
            args += (int(before),)
        page_size = 30
        rows = [dict(row) for row in db.execute(f"""SELECT b.id, b.filename, b.uploaded_at, u.name AS manager
            FROM station_bills b JOIN users u ON u.id = b.uploaded_by
            WHERE {scope} ORDER BY b.id DESC LIMIT ?""", (*args, page_size + 1))]
        return {"bills": rows[:page_size], "before": rows[page_size - 1]["id"] if len(rows) > page_size else None}

    match = BILL_FILE_ROUTE.fullmatch(route)
    if method == "GET" and match:
        bill = db.execute(f"SELECT b.mime, b.content FROM station_bills b WHERE {scope} AND b.id = ?",
                          (*args, int(match[1]))).fetchone()
        if not bill:
            fail("Bill not found.", 404)
        return BillFile(base64.b64decode(bill["content"], validate=True), bill["mime"])

    if method != "POST" or route != "/bills":
        return None
    if user["role"] != "manager":
        fail("Bills are uploaded from the Manager app.", 403)

    filename = required_note(body.get("filename"), "a bill file name", 180)
    encoded = body.get("file")
    if not isinstance(encoded, str) or not encoded:
        fail("Choose a bill to upload.")
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        fail("Could not read this bill. Choose the file again.")
    if len(content) > BILL_MAX_BYTES:
        fail("Choose a bill that is 4 MB or smaller.", 413)
    mime = bill_mime(content)
    if not mime:
        fail("Choose a PDF, JPG, PNG or WebP bill.")
    digest = hashlib.sha256(content).hexdigest()
    stamp = now()
    with transaction(db, immediate=True):
        same_bill = db.execute("""SELECT id, filename, uploaded_at FROM station_bills
            WHERE station_id = ? AND uploaded_by = ? AND digest = ?""", (*args, digest)).fetchone()
        bill = same_bill or db.execute("""INSERT INTO station_bills
            (station_id, uploaded_by, uploaded_at, filename, mime, digest, content)
            VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id, filename, uploaded_at""",
            (*args, stamp, filename, mime, digest, encoded)).fetchone()
    return {"bill": dict(bill) | {"manager": user["name"]}, "already_sent": same_bill is not None}

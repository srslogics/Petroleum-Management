"""Petroleum Management WSGI application."""
import argparse
import hashlib
import gzip
from collections import defaultdict
from html import escape
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from getpass import getpass
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlsplit
from wsgiref.simple_server import WSGIServer, make_server
from zoneinfo import ZoneInfo

import whatsapp
from automation import AUTOMATION_SCHEMA, Automation, accept_feed
from security import Throttle, client_address
from contacts import CONTACTS_SCHEMA, contact_query, contacts_route
from shift_metrics import owner_metrics, shift_testing_litres
from financial import FINANCIAL_SCHEMA, financial_queries, journal_route, ledger_report, validate_fuel_payment
from mfa import MFA, MFA_SCHEMA, mfa_cipher
from manager_drafts import DRAFT_SCHEMA, draft_route, draft_query, save_draft, unpack_draft
from outgoings import OUTGOING_SCHEMA, Ledger, outgoing_route
from database import TursoDatabase, execute_many, open_db, read_snapshot, transaction
from station_items import ITEM_SCHEMA, station_items_route
from station_bills import BILL_BODY_LIMIT, BILL_EXTENSIONS, BILL_FILE_ROUTE, BILL_SCHEMA, BillFile, station_bills_route
from shift_tills import TILL_SCHEMA, add_till, save_till, load_tills, report_tills, till_revision, till_route

ROOT = Path(__file__).resolve().parent
TZ = ZoneInfo("Asia/Kolkata")
FUELS = ("Petrol", "Diesel")
METHODS = ("cash", "upi", "card", "credit")
FLEET_METHODS = ("hp_pay", "dt_plus")
MIN_PASSWORD_LENGTH = 15
MAX_SESSIONS_PER_USER = 10
JSON_BODY_LIMIT = 64 * 1024
# 300 detailed entries can contain 135,000 characters, including escaped Unicode.
SHIFT_BODY_LIMIT = 2 * 1024 * 1024
DEMO_USERS = (
    ("manager", "manager@demo.local", "Asha Patil", "ManagerDemo123!"),
    ("owner", "owner@demo.local", "Rohan Deshmukh", "OwnerDemo123!"),
)
ACCOUNT_AUDIT_TABLE = """
CREATE TABLE IF NOT EXISTS account_audit (
    id INTEGER PRIMARY KEY,
    station_id INTEGER NOT NULL REFERENCES stations(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    target_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS stations (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS opening_stock_confirmations (
    station_id INTEGER PRIMARY KEY REFERENCES stations(id)
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    role TEXT NOT NULL CHECK(role IN ('manager','owner')), login_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    expiry INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_expiry ON sessions(expiry);
CREATE INDEX IF NOT EXISTS sessions_by_user ON sessions(user_id, expiry);
{ACCOUNT_AUDIT_TABLE};
CREATE INDEX IF NOT EXISTS account_audit_by_station ON account_audit(station_id, id);
CREATE TABLE IF NOT EXISTS fuels (
    station_id INTEGER NOT NULL REFERENCES stations(id),
    fuel TEXT NOT NULL CHECK(fuel IN ('Petrol','Diesel')),
    rate INTEGER NOT NULL, opening_stock INTEGER NOT NULL, PRIMARY KEY(station_id, fuel)
);
CREATE TABLE IF NOT EXISTS nozzles (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    code TEXT NOT NULL COLLATE NOCASE, fuel TEXT NOT NULL, UNIQUE(station_id, code),
    FOREIGN KEY(station_id, fuel) REFERENCES fuels(station_id, fuel)
);
CREATE TABLE IF NOT EXISTS retired_nozzles (
    nozzle_id INTEGER PRIMARY KEY REFERENCES nozzles(id)
);
CREATE TABLE IF NOT EXISTS machines (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    name TEXT NOT NULL COLLATE NOCASE, UNIQUE(station_id, name)
);
CREATE TABLE IF NOT EXISTS nozzle_machines (
    nozzle_id INTEGER PRIMARY KEY REFERENCES nozzles(id),
    machine_id INTEGER REFERENCES machines(id)
);
CREATE TABLE IF NOT EXISTS nozzle_opening_readings (
    nozzle_id INTEGER PRIMARY KEY REFERENCES nozzles(id),
    reading INTEGER NOT NULL CHECK(reading >= 0)
);
CREATE TABLE IF NOT EXISTS manager_opening_readings (
    nozzle_id INTEGER PRIMARY KEY REFERENCES nozzles(id),
    reading INTEGER NOT NULL CHECK(reading >= 0),
    manager_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS shifts (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    business_date TEXT NOT NULL, opened_at TEXT NOT NULL, opened_by INTEGER NOT NULL REFERENCES users(id),
    opening_json TEXT NOT NULL, submitted_at TEXT, submitted_by INTEGER REFERENCES users(id),
    report_json TEXT
);
CREATE TABLE IF NOT EXISTS shift_cancellations (
    shift_id INTEGER PRIMARY KEY REFERENCES shifts(id), cancelled_by INTEGER NOT NULL REFERENCES users(id),
    cancelled_at TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS uncancelled_shifts AS
    SELECT s.* FROM shifts s WHERE NOT EXISTS (
        SELECT 1 FROM shift_cancellations c WHERE c.shift_id = s.id
    );
CREATE TABLE IF NOT EXISTS manager_shift_nozzles (
    shift_id INTEGER NOT NULL REFERENCES shifts(id),
    manager_id INTEGER NOT NULL REFERENCES users(id),
    nozzle_ids TEXT NOT NULL,
    PRIMARY KEY(shift_id, manager_id)
);
DROP INDEX IF EXISTS one_open_shift;
CREATE UNIQUE INDEX IF NOT EXISTS one_open_shared_shift ON shifts(station_id)
    WHERE submitted_at IS NULL AND json_extract(opening_json, '$.independent') IS NULL;
CREATE TABLE IF NOT EXISTS manager_shift_finishes (
    shift_id INTEGER NOT NULL REFERENCES shifts(id), manager_id INTEGER NOT NULL REFERENCES users(id),
    till_version INTEGER NOT NULL, PRIMARY KEY(shift_id, manager_id)
);
CREATE TABLE IF NOT EXISTS manager_meter_handoffs (
    shift_id INTEGER NOT NULL REFERENCES shifts(id), nozzle_id INTEGER NOT NULL REFERENCES nozzles(id),
    reading INTEGER NOT NULL, PRIMARY KEY(shift_id, nozzle_id)
);
CREATE INDEX IF NOT EXISTS submitted_shifts_by_date ON shifts(station_id, business_date, id)
    WHERE submitted_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS shift_owner_credits (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    shift_id INTEGER NOT NULL REFERENCES shifts(id), party TEXT NOT NULL, amount INTEGER NOT NULL,
    reference TEXT NOT NULL COLLATE NOCASE, note TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id), voided_at TEXT,
    UNIQUE(shift_id, reference)
);
CREATE TABLE IF NOT EXISTS manager_controls (
    user_id INTEGER PRIMARY KEY REFERENCES users(id), disabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tanks (
    station_id INTEGER NOT NULL REFERENCES stations(id), fuel TEXT NOT NULL,
    capacity INTEGER NOT NULL, low_level INTEGER NOT NULL, PRIMARY KEY(station_id, fuel)
);
CREATE TABLE IF NOT EXISTS daily_opening_stock (
    station_id INTEGER NOT NULL REFERENCES stations(id), business_date TEXT NOT NULL,
    petrol INTEGER NOT NULL, diesel INTEGER NOT NULL,
    version INTEGER NOT NULL CHECK(version BETWEEN 1 AND 3),
    PRIMARY KEY(station_id, business_date)
);
CREATE TABLE IF NOT EXISTS customers (
    station_id INTEGER NOT NULL REFERENCES stations(id), customer_key TEXT NOT NULL,
    name TEXT NOT NULL, due_date TEXT NOT NULL DEFAULT '', PRIMARY KEY(station_id, customer_key)
);
CREATE TABLE IF NOT EXISTS credit_allocations (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id), shift_id INTEGER NOT NULL REFERENCES shifts(id),
    name TEXT NOT NULL, amount INTEGER NOT NULL, reference TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
    UNIQUE(station_id, reference)
);
CREATE TABLE IF NOT EXISTS repayments (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id), customer_key TEXT NOT NULL,
    amount INTEGER NOT NULL, method TEXT NOT NULL, paid_on TEXT NOT NULL, reference TEXT NOT NULL,
    note TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
    UNIQUE(station_id, reference)
);
CREATE TABLE IF NOT EXISTS record_voids (
    station_id INTEGER NOT NULL REFERENCES stations(id), record_type TEXT NOT NULL, record_id INTEGER NOT NULL,
    reason TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
    PRIMARY KEY(station_id, record_type, record_id)
);
CREATE TABLE IF NOT EXISTS bank_records (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id), source TEXT NOT NULL,
    method TEXT NOT NULL, amount INTEGER NOT NULL, fees INTEGER NOT NULL, bank_date TEXT NOT NULL,
    reference TEXT NOT NULL, note TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
    UNIQUE(station_id, reference)
);
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id), shift_id INTEGER NOT NULL REFERENCES shifts(id),
    requested_by INTEGER NOT NULL REFERENCES users(id), requested_at TEXT NOT NULL, reason TEXT NOT NULL,
    response TEXT NOT NULL DEFAULT '', responded_by INTEGER REFERENCES users(id), responded_at TEXT,
    resolved_at TEXT, resolved_by INTEGER REFERENCES users(id), resolution TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS shift_revisions (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id), shift_id INTEGER NOT NULL REFERENCES shifts(id),
    user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL, reason TEXT NOT NULL,
    original_json TEXT NOT NULL, replacement_json TEXT NOT NULL, original_review TEXT NOT NULL DEFAULT 'null'
);
CREATE TABLE IF NOT EXISTS exception_acknowledgements (
    station_id INTEGER NOT NULL REFERENCES stations(id), exception_key TEXT NOT NULL, signature TEXT NOT NULL,
    note TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
    PRIMARY KEY(station_id, exception_key)
);
CREATE INDEX IF NOT EXISTS repayments_by_station ON repayments(station_id, customer_key);
CREATE INDEX IF NOT EXISTS bank_records_by_source ON bank_records(station_id, source, method);
CREATE TABLE IF NOT EXISTS market_receivables (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    kind TEXT NOT NULL, party TEXT NOT NULL, party_key TEXT NOT NULL,
    reference TEXT NOT NULL, reference_key TEXT NOT NULL, amount INTEGER NOT NULL,
    recorded_on TEXT NOT NULL, due_date TEXT NOT NULL, note TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS market_receivables_by_reference ON market_receivables(station_id, party_key, reference_key);
CREATE TABLE IF NOT EXISTS market_receipts (
    id INTEGER PRIMARY KEY, station_id INTEGER NOT NULL REFERENCES stations(id),
    receivable_id INTEGER NOT NULL REFERENCES market_receivables(id),
    amount INTEGER NOT NULL, method TEXT NOT NULL, paid_on TEXT NOT NULL,
    reference TEXT NOT NULL, reference_key TEXT NOT NULL, note TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,
    UNIQUE(station_id, reference_key)
);
CREATE INDEX IF NOT EXISTS market_receipts_by_receivable ON market_receipts(station_id, receivable_id);
CREATE INDEX IF NOT EXISTS corrections_by_station ON corrections(station_id, shift_id);
CREATE INDEX IF NOT EXISTS revisions_by_station ON shift_revisions(station_id, shift_id);
CREATE TABLE IF NOT EXISTS reviews (
    shift_id INTEGER PRIMARY KEY REFERENCES shifts(id), user_id INTEGER NOT NULL REFERENCES users(id),
    reviewed_at TEXT NOT NULL, note TEXT NOT NULL
);
"""

SCHEMA += OUTGOING_SCHEMA + DRAFT_SCHEMA + AUTOMATION_SCHEMA + MFA_SCHEMA + CONTACTS_SCHEMA + FINANCIAL_SCHEMA + ITEM_SCHEMA
SCHEMA += TILL_SCHEMA + BILL_SCHEMA + whatsapp.SCHEMA

INSTALL_APPS = {
    "owner": ("Tuljai Owner", "#10213c"),
    "manager": ("Tuljai Manager", "#073d4b"),
}

STATIC_FILES = {
    "/theme.css": "text/css",
    "/manager-language.js": "text/javascript",
    "/app.js": "text/javascript", "/styles.css": "text/css", "/workspace.css": "text/css", "/daily-report.js": "text/javascript",
    "/typography.css": "text/css", "/money.css": "text/css", "/money.js": "text/javascript", "/contacts.js": "text/javascript",
    "/ledger.js": "text/javascript", "/outgoings.js": "text/javascript", "/outgoings.css": "text/css",
    "/manager-workflow.js": "text/javascript", "/manager-workflow.css": "text/css",
    "/shift-tills.js": "text/javascript",
    "/mfa.js": "text/javascript", "/auth.css": "text/css",
    "/automation.js": "text/javascript", "/automation.css": "text/css",
    "/station-bills.js": "text/javascript",
    "/items.js": "text/javascript", "/items.css": "text/css",
    "/fonts/inter-latin.woff2": "font/woff2", "/fonts/inter-latin-ext.woff2": "font/woff2",
    "/tuljai-logo.jpg": "image/jpeg",
    "/manager-entries.js": "text/javascript",
    "/sharing.js": "text/javascript",
    "/owner-business.js": "text/javascript",
    "/pwa.js": "text/javascript", "/sw.js": "text/javascript", "/offline.html": "text/html",
    "/offline.css": "text/css", "/owner.webmanifest": "application/manifest+json",
    "/manager.webmanifest": "application/manifest+json",
    "/icons/icon-192.png": "image/png", "/icons/icon-512.png": "image/png",
    "/icons/apple-touch-icon.png": "image/png",
    **{f"/icons/{role}-{size}.png": "image/png" for role in INSTALL_APPS for size in (192, 512)},
}


def asset_version(body):
    return hashlib.sha256(body).hexdigest()[:16]


class RequestError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def fail(message, status=400):
    raise RequestError(status, message)


def now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def indian_mobile(value):
    if not isinstance(value, str):
        return None
    number = re.sub(r"[ -]", "", value.strip())
    match = re.fullmatch(r"(?:(?:\+?91))?([6-9][0-9]{9})", number)
    return "+91" + match[1] if match else None


def valid_unicode(value):
    try:
        value.encode("utf-8")
        return True
    except UnicodeError:
        return False


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result or not valid_unicode(key):
            raise ValueError("Invalid JSON object key.")
        result[key] = value
    return result


def reject_json_constant(value):
    raise ValueError("JSON numbers must be finite.")


def audit_account(db, sid, actor, target, action):
    db.execute("INSERT INTO account_audit(station_id,actor_id,target_id,action,created_at) VALUES (?,?,?,?,?)",
               (sid, actor, target, action, now()))


def valid_new_password(password):
    return (isinstance(password, str) and MIN_PASSWORD_LENGTH <= len(password) <= 200
            and valid_unicode(password)
            and bool(password.strip())
            and password not in (account[3] for account in DEMO_USERS))


def insert_user(db, station_id, role, login_id, name, salt, digest):
    db.execute("""INSERT INTO users(station_id, role, login_id, name, salt, password_hash)
                  VALUES (?, ?, ?, ?, ?, ?)""", (station_id, role, login_id, name, salt, digest))


def initialize(database, demo, env):
    if isinstance(database, Path):
        database.parent.mkdir(parents=True, exist_ok=True)
    with closing(open_db(database)) as db, transaction(db, immediate=True):
        schema = [(statement.strip(), ()) for statement in SCHEMA.split(";") if statement.strip()]
        *_, info = execute_many(db, [*schema, ("PRAGMA table_info(users)", ())])
        columns = {row["name"] for row in info}
        if "email" in columns and "login_id" not in columns:
            db.execute("ALTER TABLE users RENAME COLUMN email TO login_id")
        backfill_meter_handoffs(db)
        if db.execute("SELECT 1 FROM stations LIMIT 1").fetchone():
            if not demo and db.execute("SELECT 1 FROM users WHERE login_id IN (?, ?)",
                                     tuple(user[1] for user in DEMO_USERS)).fetchone():
                raise RuntimeError("Use a fresh hosted database. The configured database contains demo accounts.")
            return
        if not demo:
            station = (env.get("PETROLEUM_STATION_NAME", "Fuel Station"),
                       env.get("PETROLEUM_STATION_CODE", "STATION-01"))
            fuels = [(fuel, 0, 0) for fuel in FUELS]
        else:
            station = ("Horizon Fuel Station", "HZN-01")
            fuels = [("Petrol", 10450, 8000000), ("Diesel", 9230, 10000000)]
        db.execute("INSERT INTO stations VALUES (1, ?, ?)", station)
        for fuel, rate, stock in fuels:
            db.execute("INSERT INTO fuels VALUES (1, ?, ?, ?)", (fuel, rate, stock))
        for code, fuel in (("P-01", "Petrol"), ("D-01", "Diesel")):
            db.execute("INSERT INTO nozzles(station_id, code, fuel) VALUES (1, ?, ?)", (code, fuel))
        for role, login_id, name, password in DEMO_USERS if demo else ():
            salt = secrets.token_hex(16)
            insert_user(db, 1, role, login_id, name, salt, password_hash(password, salt))


def owner_credentials(phone, password):
    phone = indian_mobile(phone)
    if not phone:
        raise RuntimeError("Enter the owner's Indian mobile number.")
    if not valid_new_password(password):
        raise RuntimeError("Use a password of 15–200 characters.")
    salt = secrets.token_hex(16)
    return phone, salt, password_hash(password, salt)


def setup_owner(database, env, phone, password):
    phone, salt, digest = owner_credentials(phone, password)
    initialize(database, demo=False, env=env)
    with closing(open_db(database)) as db, transaction(db, immediate=True):
        if db.execute("SELECT 1 FROM users WHERE role = 'owner' AND station_id = 1").fetchone():
            raise RuntimeError("An owner already exists for this station.")
        if db.execute("SELECT 1 FROM users WHERE login_id = ?", (phone,)).fetchone():
            raise RuntimeError("That mobile number is already registered.")
        insert_user(db, 1, "owner", phone, "Owner", salt, digest)


def reset_owner(database, phone, password):
    phone, salt, digest = owner_credentials(phone, password)
    with closing(open_db(database)) as db, transaction(db, immediate=True):
        owners = list(db.execute("SELECT id FROM users WHERE station_id = 1 AND role = 'owner' LIMIT 2"))
        if len(owners) != 1:
            raise RuntimeError("Owner reset requires exactly one existing owner for this station.")
        owner_id = owners[0]["id"]
        if db.execute("SELECT 1 FROM users WHERE login_id = ? AND id <> ?", (phone, owner_id)).fetchone():
            raise RuntimeError("That mobile number is already registered to a different account.")
        db.execute("UPDATE users SET login_id = ?, salt = ?, password_hash = ? WHERE id = ?",
                   (phone, salt, digest, owner_id))
        db.execute("DELETE FROM sessions WHERE user_id = ?", (owner_id,))
        db.execute(ACCOUNT_AUDIT_TABLE)
        audit_account(db, 1, owner_id, owner_id, "owner_reset")


def number(value, places, label, optional=False):
    if optional and (value is None or value == ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        fail(f"Enter a valid {label}.")
    try:
        parsed = Decimal(str(value).strip())
        if not parsed.is_finite() or not 0 <= parsed <= 1_000_000_000:
            raise InvalidOperation
        if parsed != parsed.quantize(Decimal(1).scaleb(-places)):
            raise InvalidOperation
        return int(parsed.scaleb(places))
    except (InvalidOperation, ValueError):
        fail(f"Enter {label} from 0 to 1,000,000,000 with up to {places} decimal places.")


def mapping(value, label, allowed=None):
    if not isinstance(value, dict):
        fail(f"Enter valid {label}.")
    if allowed is not None and value.keys() - set(allowed):
        fail(f"Unrecognised field in {label}. Check the entries and try again.")
    return value


def note(value, label, limit=250):
    if not isinstance(value, str) or not valid_unicode(value) or len(value.strip()) > limit:
        fail(f"Enter {label} of up to {limit} characters.")
    return value.strip()


def config_queries(sid):
    return [
        ("SELECT fuel, rate, opening_stock FROM fuels WHERE station_id = ?", (sid,)),
        ("""SELECT n.id, n.code, n.fuel, nm.nozzle_id AS machine_configured, m.id AS machine_id, m.name AS machine_name
            FROM nozzles n LEFT JOIN nozzle_machines nm ON nm.nozzle_id = n.id
            LEFT JOIN machines m ON m.id = nm.machine_id AND m.station_id = n.station_id
            LEFT JOIN retired_nozzles r ON r.nozzle_id = n.id
            WHERE n.station_id = ? AND r.nozzle_id IS NULL ORDER BY n.id""", (sid,)),
    ]


def unpack_config(fuels, nozzles):
    result = []
    for row in nozzles:
        nozzle = {key: row[key] for key in ("id", "code", "fuel")}
        if row["machine_configured"] is not None:
            nozzle.update(machine_id=row["machine_id"], machine_name=row["machine_name"])
        result.append(nozzle)
    return {"fuels": {row["fuel"]: dict(row) for row in fuels}, "nozzles": result}


def config(db, sid):
    return unpack_config(*execute_many(db, config_queries(sid)))


OPEN_SHIFT_QUERY = """SELECT * FROM uncancelled_shifts WHERE station_id = ? AND submitted_at IS NULL
                      AND json_extract(opening_json, '$.independent') IS NULL"""
UNRECONCILED_SHIFTS_QUERY = "SELECT * FROM uncancelled_shifts WHERE station_id = ? AND submitted_at IS NULL ORDER BY id"
LATEST_SHIFT_QUERY = """SELECT id, business_date, submitted_at, report_json FROM shifts
                        WHERE station_id = ? AND submitted_at IS NOT NULL
                        ORDER BY business_date DESC, json_extract(opening_json, '$.shift_slot') DESC, id DESC LIMIT 1"""
NOZZLE_OPENINGS_QUERY = """SELECT n.id, r.reading FROM nozzles n
                          JOIN nozzle_opening_readings r ON r.nozzle_id = n.id
                          WHERE n.station_id = ?"""


MANAGER_OPENINGS_QUERY = """SELECT n.id, r.reading, u.name AS manager FROM nozzles n
                           JOIN manager_opening_readings r ON r.nozzle_id = n.id
                           JOIN users u ON u.id = r.manager_id
                           WHERE n.station_id = ?"""


def previous_closings(latest):
    return {nozzle["id"]: nozzle["closing"] for nozzle in json.loads(latest["report_json"])["nozzles"]} if latest else {}


def get_open(db, sid):
    return db.execute(OPEN_SHIFT_QUERY, (sid,)).fetchone()


def backfill_meter_handoffs(db):
    """Retain readings from managers who finished using the earlier shared-shift flow."""
    rows = list(db.execute("""
        SELECT s.id, s.opening_json, d.data_json FROM shifts s
        JOIN manager_shift_drafts d ON d.shift_id = s.id
        WHERE s.submitted_at IS NULL AND json_extract(s.opening_json, '$.independent') IS NULL
          AND EXISTS (SELECT 1 FROM manager_shift_finishes f WHERE f.shift_id = s.id)
        """))
    for row in rows:
        nozzles = {n["id"]: n for n in json.loads(row["opening_json"])["nozzles"]}
        selections = {item["manager_id"]: json.loads(item["nozzle_ids"]) for item in db.execute(
            "SELECT manager_id, nozzle_ids FROM manager_shift_nozzles WHERE shift_id = ?", (row["id"],))}
        versions = {item["manager_id"]: item["till_version"] for item in db.execute(
            "SELECT manager_id, till_version FROM manager_shift_finishes WHERE shift_id = ?", (row["id"],))}
        complete, busy = set(), set()
        for till in load_tills(db, row["id"]):
            nozzles_for_till = selections.get(till["manager_id"], nozzles)
            (complete if till["closed_at"] and versions.get(till["manager_id"]) == till["version"] else busy).update(nozzles_for_till)
        values = json.loads(row["data_json"])["values"]
        for nozzle_id in (complete - busy) & nozzles.keys():
            try:
                reading = number(values.get(f"closing_{nozzle_id}"), 3, "closing reading")
            except RequestError:
                continue
            if nozzles[nozzle_id]["opening"] is not None and reading >= nozzles[nozzle_id]["opening"]:
                db.execute("INSERT INTO manager_meter_handoffs VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                           (row["id"], nozzle_id, reading))


def shift_identity(row):
    return {key: row[key] for key in ("id", "business_date", "opened_at")}


def shift_slot(opened_at):
    hour = datetime.fromisoformat(opened_at).astimezone(TZ).hour
    if 8 <= hour < 14:
        return 1
    if 14 <= hour < 20:
        return 2
    return 3


def open_shift_public(row):
    return {"shift_slot": shift_slot(row["opened_at"]), **shift_identity(row), **json.loads(row["opening_json"])}


def manager_active_query(sid, manager_id):
    return ("""SELECT s.* FROM uncancelled_shifts s
        LEFT JOIN shift_tills t ON t.shift_id = s.id AND t.manager_id = ?
        LEFT JOIN manager_shift_finishes f ON f.shift_id = s.id AND f.manager_id = t.manager_id
            AND f.till_version = t.version
        WHERE s.station_id = ? AND s.submitted_at IS NULL AND f.manager_id IS NULL
          AND (t.manager_id IS NOT NULL OR
               (s.opened_by = ? AND NOT COALESCE(json_extract(s.opening_json, '$.per_till'), 0)))
        ORDER BY s.id DESC LIMIT 1""", (manager_id, sid, manager_id))


def manager_active_shift(db, sid, manager_id):
    return db.execute(*manager_active_query(sid, manager_id)).fetchone()


METER_CLOSINGS_QUERY = """
        WITH readings AS (
            SELECT s.id, s.business_date, json_extract(s.opening_json, '$.shift_slot') AS slot,
                   h.nozzle_id, h.reading, 0 AS submitted
            FROM manager_meter_handoffs h JOIN shifts s ON s.id = h.shift_id WHERE s.station_id = ?
            UNION ALL
            SELECT s.id, s.business_date, json_extract(s.opening_json, '$.shift_slot'),
                   json_extract(n.value, '$.id'), json_extract(n.value, '$.closing'), 1
            FROM shifts s, json_each(s.report_json, '$.nozzles') n
            WHERE s.station_id = ? AND s.submitted_at IS NOT NULL
        ), ranked AS (
            SELECT nozzle_id, reading, ROW_NUMBER() OVER (PARTITION BY nozzle_id
                ORDER BY business_date DESC, slot DESC, id DESC, submitted DESC) AS rank
            FROM readings
        )
        SELECT nozzle_id, reading FROM ranked WHERE rank = 1
        """


BUSY_NOZZLES_QUERY = """
        SELECT DISTINCT n.value AS nozzle_id
        FROM uncancelled_shifts s JOIN shift_tills t ON t.shift_id = s.id
        LEFT JOIN manager_shift_finishes f ON f.shift_id = s.id AND f.manager_id = t.manager_id
            AND f.till_version = t.version
        LEFT JOIN manager_shift_nozzles p ON p.shift_id = s.id AND p.manager_id = t.manager_id
        JOIN json_each(COALESCE(p.nozzle_ids, (
            SELECT json_group_array(json_extract(j.value, '$.id')) FROM json_each(s.opening_json, '$.nozzles') j))) n
        WHERE s.station_id = ? AND s.submitted_at IS NULL AND f.manager_id IS NULL
        UNION
        SELECT json_extract(n.value, '$.id') AS nozzle_id
        FROM uncancelled_shifts s, json_each(s.opening_json, '$.nozzles') n
        WHERE s.station_id = ? AND s.submitted_at IS NULL
          AND json_extract(s.opening_json, '$.independent') IS NULL
          AND NOT EXISTS (SELECT 1 FROM manager_meter_handoffs h
                          WHERE h.shift_id = s.id AND h.nozzle_id = json_extract(n.value, '$.id'))
        """


def personal_meter_state(db, sid):
    readings = {row["nozzle_id"]: row["reading"] for row in db.execute(METER_CLOSINGS_QUERY, (sid, sid))}
    busy = {row["nozzle_id"] for row in db.execute(BUSY_NOZZLES_QUERY, (sid, sid))}
    return readings, busy


def manager_state(db, sid, *, in_write=False, manager_id=None):
    if manager_id is not None and not in_write:
        with transaction(db):
            return manager_state(db, sid, in_write=True, manager_id=manager_id)
    setup_queries = [*config_queries(sid), (LATEST_SHIFT_QUERY, (sid,)), (NOZZLE_OPENINGS_QUERY, (sid,)),
                     (MANAGER_OPENINGS_QUERY, (sid,))]
    if in_write:
        active = get_open(db, sid) if manager_id is None else manager_active_shift(db, sid, manager_id)
        if active:
            result = open_shift_public(active)
            if manager_id is not None:
                result["draft"] = unpack_draft(db.execute(*draft_query(sid, active["id"])).fetchone())
            return {"active": result}
        fuels, nozzles, latest, owner_openings, manager_openings = [list(rows) for rows in execute_many(db, setup_queries)]
    else:
        active, fuels, nozzles, latest, owner_openings, manager_openings, draft = read_snapshot(
            db, [(OPEN_SHIFT_QUERY, (sid,)), *setup_queries, draft_query(sid)])
        if active:
            return {"active": open_shift_public(active[0]) | {"draft": unpack_draft(draft[0] if draft else None)}}
    current = unpack_config(fuels, nozzles)
    last = None
    readings = previous_closings(latest[0] if latest else None)
    busy = set()
    if manager_id is not None:
        readings, busy = personal_meter_state(db, sid)
    preset = {row["id"]: row["reading"] for row in owner_openings}
    shared = {row["id"]: row for row in manager_openings}
    if latest:
        row = latest[0]
        last = {key: row[key] for key in ("id", "business_date", "submitted_at")}
    for nozzle in current["nozzles"]:
        ident = nozzle["id"]
        if ident in busy:
            nozzle["in_use"] = True
        nozzle["opening"] = readings.get(ident, preset.get(ident))
        if ident not in readings and ident in preset:
            nozzle["opening_source"] = "owner"
        elif manager_id is None and nozzle["opening"] is None and ident in shared:
            saved = shared[ident]
            nozzle.update(opening=saved["reading"], opening_source="manager",
                          opening_saved_by=saved["manager"])
    return {"active": None, "setup": current, "last": last, "shift_slot": shift_slot(now())}


def apply_manager_opening_readings(db, user, state, body):
    """Check the opening round and each changed nozzle under the station write lock."""
    after_shift = body.get("after_shift")
    if "after_shift" not in body or (after_shift is not None and type(after_shift) is not int):
        fail("Refresh readings before saving.")
    if after_shift != (state["last"] or {}).get("id"):
        fail("A shift has finished since you opened this screen. Refresh readings before saving.", 409)
    nozzles = {str(nozzle["id"]): nozzle for nozzle in state["setup"]["nozzles"]}
    changes = mapping(body.get("opening_changes"), "opening readings", nozzles)
    for key, change in changes.items():
        nozzle = nozzles[key]
        label = f'{nozzle["code"]} opening reading'
        change = mapping(change, label, ("previous", "reading"))
        previous = change.get("previous")
        if "previous" not in change or (previous is not None and type(previous) is not int):
            fail("Refresh readings before saving.")
        if nozzle["opening"] is not None and nozzle.get("opening_source") != "manager":
            fail(f"{nozzle['code']} already has an opening reading from the last shift or the owner.", 409)
        reading = number(change.get("reading"), 3, label)
        if reading == nozzle["opening"]:
            continue
        if previous != nozzle["opening"]:
            fail(f"{nozzle['code']} was updated by another manager. Refresh readings and compare before saving.", 409)
        nozzle.update(opening=reading, opening_source="manager", opening_saved_by=user["name"])
        db.execute("""INSERT INTO manager_opening_readings(nozzle_id, reading, manager_id)
                      VALUES (?, ?, ?) ON CONFLICT(nozzle_id) DO UPDATE SET reading = excluded.reading,
                      manager_id = excluded.manager_id""", (nozzle["id"], reading, user["id"]))


def save_manager_openings(db, user, body):
    with transaction(db, immediate=True):
        state = manager_state(db, user["station_id"], in_write=True)
        if state["active"]:
            fail("The shift has opened. Use Join open shift to continue.", 409)
        apply_manager_opening_readings(db, user, state, body)
        return state


def prepare_history_entry(db, user, setup, day, slot):
    day = business_date(day)
    if day > now()[:10] or slot not in (1, 2, 3):
        fail("Choose a shift for today or an earlier date.")
    records = manager_shift_history(db, user, day)[slot - 1]["records"]
    if any(record["status"] != "cancelled" for record in records):
        fail("This shift already exists. Refresh Past shifts.", 409)
    # Today's meter values are not valid references for a missing shift.
    for nozzle in setup["nozzles"]:
        nozzle["opening"] = None
        nozzle.pop("opening_source", None)
    apply_history_rates(setup, list(db.execute(*history_rates_query(user["station_id"], day, slot))))
    return day


def history_rates_query(sid, day, slot):
    return ("""
        SELECT json_extract(opening_json, '$.rates') AS rates FROM uncancelled_shifts
        WHERE station_id = ? AND business_date = ?
        ORDER BY abs(COALESCE(json_extract(opening_json, '$.shift_slot'), 0) - ?), id DESC
        LIMIT 1""", (sid, day, slot))


def apply_history_rates(setup, snapshots):
    if snapshots:
        for fuel, rate in json.loads(snapshots[0]["rates"]).items():
            setup["fuels"][fuel]["rate"] = rate
    setup["current_rates"] = not snapshots


def start_shift(db, user, body):
    sid = user["station_id"]
    manual = mapping(body.get("openings", {}), "opening readings")
    independent = body.get("independent") is True
    opening_cash = None
    if independent or "opening_cash" in body:
        opening_cash = number(body.get("opening_cash", 0), 2, "opening cash")
    allow_pending = body.get("allow_pending_openings") is True and opening_cash is not None
    selected_slot = body.get("shift_slot")
    if selected_slot is not None and (type(selected_slot) is not int or selected_slot not in (1, 2, 3)):
        fail("Choose Shift 1, Shift 2 or Shift 3.")
    with transaction(db, immediate=True):
        if not independent and db.execute("""SELECT 1 FROM uncancelled_shifts WHERE station_id = ? AND submitted_at IS NULL
                AND json_extract(opening_json, '$.independent') = 1 LIMIT 1""", (sid,)).fetchone():
            fail("Reload the Manager app to start your own shift.", 409)
        state = manager_state(db, sid, in_write=True, manager_id=user["id"] if independent else None)
        if state["active"]:
            fail("A shift is already open. Reload to resume it.", 409)
        setup = state["setup"]
        history_day = None
        if "history_date" in body:
            if not independent:
                fail("Choose a personal shift.")
            history_day = prepare_history_entry(db, user, setup, body["history_date"], selected_slot)
            if body.get("history_rates") != {fuel: setup["fuels"][fuel]["rate"] for fuel in FUELS}:
                fail("Fuel rates changed. Refresh readings before continuing.", 409)
        if not setup["nozzles"]:
            fail("Configure at least one nozzle before opening a shift.", 409)
        if any(setup["fuels"][fuel]["rate"] <= 0 for fuel in FUELS):
            fail("Ask the owner to set both fuel rates before opening a shift.", 409)
        changes = {}
        if independent:
            selected = shift_nozzle_selection(setup["nozzles"], body.get("nozzle_ids"), required=True)
            setup["nozzles"] = [nozzle for nozzle in setup["nozzles"] if nozzle["id"] in selected]
            if any(nozzle.get("in_use") for nozzle in setup["nozzles"]):
                fail("A selected nozzle is in use. Refresh readings and choose an available nozzle.", 409)
            changes = mapping(body.get("opening_changes", {}), "opening readings",
                              [str(nozzle_id) for nozzle_id in selected])
            manual = mapping(manual, "opening readings", [str(nozzle_id) for nozzle_id in selected])
        elif "opening_changes" in body:
            apply_manager_opening_readings(db, user, state, body)
        for nozzle in setup["nozzles"]:
            key = str(nozzle["id"])
            label = f'{nozzle["code"]} opening reading'
            if independent and key not in changes and manual.get(key) in (None, ""):
                fail("Enter the opening readings for the nozzles you selected.")
            if key in changes:
                change = mapping(changes[key], label, ("previous", "reading"))
                previous = change.get("previous")
                if "previous" not in change or (previous is not None and type(previous) is not int):
                    fail("Refresh readings before starting.")
                if previous != nozzle["opening"]:
                    fail(f'{nozzle["code"]} has a new opening reading. Go back and tap Refresh readings.', 409)
                reading = number(change.get("reading"), 3, label)
                nozzle.update(opening=reading, opening_source="manager", opening_saved_by=user["name"])
            elif independent:
                reading = number(manual[key], 3, label)
                if nozzle["opening"] is not None and reading != nozzle["opening"]:
                    fail("A nozzle opening changed. Refresh readings before starting.", 409)
                nozzle.update(opening=reading, opening_source="manager", opening_saved_by=user["name"])
            nozzle["carried"] = nozzle["opening"] is not None and not nozzle.get("opening_source")
            if nozzle["opening"] is None:
                nozzle["opening"] = number(manual.get(key), 3, label, optional=allow_pending and not independent)
        selected = None
        if "nozzle_ids" in body:
            selected = shift_nozzle_selection(setup["nozzles"], body["nozzle_ids"], required=True)
            if any(nozzle["opening"] is None for nozzle in setup["nozzles"] if nozzle["id"] in selected):
                fail("Enter the opening readings for the nozzles you selected.")
        opened = now()
        added = db.execute("""INSERT INTO shifts(station_id, business_date, opened_at, opened_by, opening_json)
                      VALUES (?, ?, ?, ?, ?) RETURNING *""",
                   (sid, history_day or opened[:10], opened, user["id"], json.dumps({
                       **({"history_entry": True} if history_day else {}),
                       "nozzles": setup["nozzles"],
                       "rates": {fuel: setup["fuels"][fuel]["rate"] for fuel in FUELS},
                       "per_till": opening_cash is not None,
                       "shift_slot": selected_slot or shift_slot(opened),
                       **({"independent": True, "manager_id": user["id"]} if independent else {}),
                   }))).fetchone()
        if not independent:
            db.execute("""DELETE FROM manager_opening_readings
                          WHERE nozzle_id IN (SELECT id FROM nozzles WHERE station_id = ?)""", (sid,))
        shift = open_shift_public(added)
        if opening_cash is not None:
            add_till(db, shift["id"], user["id"], opening_cash, opened)
        if selected is not None:
            save_shift_selection(db, shift["id"], user["id"], selected)
            shift["my_nozzle_ids"] = selected
        return shift


def shift_nozzle_selection(nozzles, selected, *, required=False):
    allowed = {nozzle["id"] for nozzle in nozzles}
    if (not isinstance(selected, list) or (required and not selected) or len(selected) > len(allowed)
            or any(type(ident) is not int or ident not in allowed for ident in selected)
            or len(set(selected)) != len(selected)):
        fail("Choose nozzles from this shift.")
    return selected


def save_shift_selection(db, shift_id, manager_id, selected):
    db.execute("""INSERT INTO manager_shift_nozzles VALUES (?, ?, ?)
                  ON CONFLICT(shift_id, manager_id) DO UPDATE SET nozzle_ids = excluded.nozzle_ids""",
               (shift_id, manager_id, json.dumps(selected)))


def join_shift(db, user, shift_id, body):
    with transaction(db, immediate=True):
        row = get_open(db, user["station_id"])
        if not row or row["id"] != shift_id:
            fail("The station shift changed. Refresh before joining.", 409)
        current = manager_active_shift(db, user["station_id"], user["id"])
        if current and current["id"] != shift_id:
            fail("Finish your current shift before joining another one.", 409)
        if db.execute("SELECT 1 FROM manager_shift_finishes WHERE shift_id = ? AND manager_id = ?",
                      (shift_id, user["id"])).fetchone():
            fail("This shift has already been handed over.", 409)
        shift = open_shift_public(row)
        if not shift.get("per_till"):
            fail("This shift uses a single cash count. Refresh to continue.", 409)
        selected = shift_nozzle_selection(shift["nozzles"], body.get("nozzle_ids"), required=True)
        by_id = {str(nozzle["id"]): nozzle for nozzle in shift["nozzles"] if nozzle["id"] in selected}
        readings = mapping(body.get("readings", {}), "opening readings", by_id)
        changed = False
        for key, nozzle in by_id.items():
            if key in readings or nozzle["opening"] is None:
                reading = number(readings.get(key), 3, f'{nozzle["code"]} opening reading')
                if nozzle["opening"] is None:
                    nozzle.update(opening=reading, opening_source="manager", opening_saved_by=user["name"])
                    changed = True
                elif nozzle["opening"] != reading:
                    fail(f'{nozzle["code"]} already has an opening reading. Refresh readings to check it.', 409)
        if changed:
            opening = json.loads(row["opening_json"])
            opening["nozzles"] = shift["nozzles"]
            db.execute("UPDATE shifts SET opening_json = ? WHERE id = ?", (json.dumps(opening), shift_id))
        if not db.execute("SELECT 1 FROM shift_tills WHERE shift_id = ? AND manager_id = ?",
                          (shift_id, user["id"])).fetchone():
            add_till(db, shift_id, user["id"], number(body.get("opening_cash", 0), 2, "opening cash"), now())
        save_shift_selection(db, shift_id, user["id"], selected)
        draft = unpack_draft(db.execute(*draft_query(user["station_id"], shift_id)).fetchone())
        return shift | {"my_nozzle_ids": selected, "draft": draft}


def save_manager_shift_nozzles(db, user, shift_id, body):
    with transaction(db, immediate=True):
        shift = manager_active_shift(db, user["station_id"], user["id"]) or get_open(db, user["station_id"])
        if not shift or shift["id"] != shift_id:
            fail("Refresh the Manager app to select nozzles for the current shift.", 409)
        opening = json.loads(shift["opening_json"])
        selected = shift_nozzle_selection(opening["nozzles"], body.get("nozzle_ids"))
        if opening.get("independent") and set(selected) != {nozzle["id"] for nozzle in opening["nozzles"]}:
            fail("Finish this shift before starting work on a different set of nozzles.", 409)
        save_shift_selection(db, shift_id, user["id"], selected)
        return {"my_nozzle_ids": selected}


def active_opening_readings(db, user, method, shift_id, body):
    with transaction(db, immediate=method == "POST"):
        shift = db.execute("SELECT opening_json, submitted_at FROM uncancelled_shifts WHERE id = ? AND station_id = ?",
                           (shift_id, user["station_id"])).fetchone()
        if not shift:
            fail("Shift not found.", 404)
        if shift["submitted_at"]:
            fail("This shift has already been submitted.", 409)
        opening = json.loads(shift["opening_json"])
        if opening.get("independent") and opening["manager_id"] != user["id"]:
            fail("Shift not found.", 404)
        if method == "POST":
            by_id = {str(nozzle["id"]): nozzle for nozzle in opening["nozzles"]}
            readings = mapping(body.get("readings"), "opening readings", by_id)
            changed = False
            for key, value in readings.items():
                nozzle = by_id[key]
                reading = number(value, 3, f'{nozzle["code"]} opening reading')
                if nozzle["opening"] == reading:
                    continue
                if nozzle["opening"] is not None:
                    fail(f'{nozzle["code"]} already has an opening reading. Refresh shift to see it.', 409)
                nozzle.update(opening=reading, opening_source="manager", opening_saved_by=user["name"])
                changed = True
            if changed:
                db.execute("UPDATE shifts SET opening_json = ? WHERE id = ?", (json.dumps(opening), shift_id))
        return {"nozzles": opening["nozzles"]}


def report(db, sid, shift_id):
    row = db.execute("""SELECT s.*, u.name AS submitter, r.reviewed_at, r.note AS review_note,
                               reviewer.name AS reviewer
                        FROM shifts s JOIN users u ON u.id = s.submitted_by
                        LEFT JOIN reviews r ON r.shift_id = s.id
                        LEFT JOIN users reviewer ON reviewer.id = r.user_id
                        WHERE s.station_id = ? AND s.id = ?""", (sid, shift_id)).fetchone()
    if not row:
        fail("Submitted shift not found.", 404)
    review = None
    if row["reviewed_at"]:
        review = {key: row[key] for key in ("reviewed_at", "review_note", "reviewer")}
    return {"shift_slot": shift_slot(row["opened_at"]), **shift_identity(row), **owner_metrics(json.loads(row["report_json"])),
            "submitted_at": row["submitted_at"], "submitter": row["submitter"], "review": review,
            "version": hashlib.sha256(row["report_json"].encode()).hexdigest(),
            "corrections": correction_list(db, sid, shift_id),
            "revisions": [dict(item) for item in db.execute(
                "SELECT r.*, u.name AS actor FROM shift_revisions r JOIN users u ON u.id = r.user_id WHERE r.station_id = ? AND r.shift_id = ? ORDER BY r.id", (sid, shift_id))]}


def shift_entries(body, payment_limit=100):
    entries = {}
    for category in ("payments", "deliveries", "expenses"):
        rows = body.get("entries", {}).get(category, [])
        limit = payment_limit if category == "payments" else 100
        if not isinstance(rows, list) or len(rows) > limit:
            fail(f"Enter up to {limit} {category} entries.")
        entries[category] = []
        for row in rows:
            row = mapping(row, "entry")
            fields = ("party", "reference", "note")
            parsed = {field: note(row.get(field, ""), field, 150) for field in fields}
            if category == "deliveries":
                if row.get("fuel") not in FUELS:
                    fail("Choose Petrol or Diesel for the delivery.")
                parsed["fuel"] = row["fuel"]
                parsed["quantity"] = number(row.get("quantity"), 3, "delivery litres")
                if parsed["quantity"] == 0:
                    fail("Delivery litres must be greater than zero.")
            else:
                parsed["amount"] = number(row.get("amount"), 2, "entry amount")
                if parsed["amount"] == 0:
                    fail("Entry amount must be greater than zero.")
                if category == "payments":
                    if row.get("method") not in METHODS:
                        fail("Choose a valid payment method.")
                    parsed["method"] = row["method"]
                    if parsed["method"] == "credit" and not parsed["party"]:
                        fail("Enter a customer name for credit sales.")
                elif not parsed["note"]:
                    fail("Describe the till expense.")
            entries[category].append(parsed)
    return entries


def pending_credit_query(sid, shift_id=None):
    sql = """SELECT c.id, c.shift_id, c.party, c.amount, c.reference, c.note FROM shift_owner_credits c
             JOIN shifts s ON s.id = c.shift_id WHERE c.station_id = ? AND s.station_id = ?
             AND s.submitted_at IS NULL AND c.voided_at IS NULL"""
    if shift_id is not None:
        return sql + " AND c.shift_id = ? ORDER BY c.id", (sid, sid, shift_id)
    return sql + " ORDER BY c.id", (sid, sid)


def write_pending_credit(db, user, shift_id, body, existing_count, credit_id=None):
    """Validate and write a sale within the caller's station transaction."""
    sid = user["station_id"]
    party = required_note(body.get("party"), "a customer name", 150)
    amount = number(body.get("amount"), 2, "credit amount")
    if amount <= 0:
        fail("Credit amount must be greater than zero.")
    reference = required_note(body.get("reference"), "a sale reference", 150)
    message = note(body.get("note", ""), "a note", 150)
    try:
        if credit_id is None:
            if existing_count >= 100:
                fail("The shift already has 100 credit entries.", 409)
            db.execute("""INSERT INTO shift_owner_credits(station_id, shift_id, party, amount, reference, note, user_id)
                          VALUES (?, ?, ?, ?, ?, ?, ?)""",
                       (sid, shift_id, party, amount, reference, message, user["id"]))
        else:
            db.execute("UPDATE shift_owner_credits SET party = ?, amount = ?, reference = ?, note = ? WHERE id = ?",
                       (party, amount, reference, message, credit_id))
    except sqlite3.IntegrityError:
        fail("This sale reference has already been used for this shift.", 409)


def save_shift_credit(db, user, body, credit_id=None):
    sid = user["station_id"]
    shift_id = body.get("shift_id")
    action = body.get("action")
    if type(shift_id) is not int:
        fail("Reopen Money to select the current shift.")
    if action not in (("record",) if credit_id is None else ("edit", "void")):
        fail("Choose a valid credit action.")
    with transaction(db, immediate=True):
        active = db.execute("SELECT id FROM uncancelled_shifts WHERE station_id = ? AND id = ? AND submitted_at IS NULL",
                            (sid, shift_id)).fetchone()
        if not active:
            fail("The shift has closed or changed. Refresh Money before recording credit.", 409)
        existing = list(db.execute(*pending_credit_query(sid, shift_id)))
        if credit_id is not None and not any(row["id"] == credit_id for row in existing):
            fail("This credit entry is no longer pending. Refresh Money.", 409)
        if action == "void":
            db.execute("UPDATE shift_owner_credits SET voided_at = ? WHERE id = ?", (now(), credit_id))
            return {"ok": True}
        write_pending_credit(db, user, shift_id, body, len(existing), credit_id)
    return {"ok": True}


def submit_shift(db, user, shift_id, body, *, revision=False, from_draft=False, after_handoff=False):
    sid = user["station_id"]
    with transaction(db, immediate=True):
        row = db.execute("SELECT * FROM uncancelled_shifts WHERE id = ? AND station_id = ?", (shift_id, sid)).fetchone()
        if not row:
            fail("Shift not found.", 404)
        if row["submitted_at"] and not revision:
            fail("This shift has already been submitted.", 409)
        draft = json.loads(row["opening_json"])
        if draft.get("independent") and not revision:
            if user["role"] != "owner":
                fail("The owner reconciles this shift.", 403)
            if not db.execute("SELECT 1 FROM manager_shift_finishes WHERE shift_id = ?", (shift_id,)).fetchone():
                fail("This manager is still working.", 409)
        if from_draft:
            if not draft.get("per_till"):
                fail("This shift uses the manager’s closing form.", 409)
            saved = unpack_draft(db.execute(*draft_query(sid, shift_id)).fetchone())
            if type(body.get("draft_version")) is not int or body["draft_version"] != saved["version"]:
                fail("The shift entries changed. Reopen the review to see the latest figures.", 409)
            data = saved["data"] or {"values": {}, "entries": {}}
            values = data["values"]
            overrides = mapping(body.get("testing_corrections", {}), "testing corrections", FUELS)
            if overrides and user["role"] != "owner":
                fail("Only the owner can correct testing at reconciliation.", 403)
            body = {
                "draft_version": saved["version"],
                "till_revision": body.get("till_revision"),
                "closings": {str(nozzle["id"]): values.get(f"closing_{nozzle['id']}") for nozzle in draft["nozzles"]},
                "testing_fuel": {key: values["testing_" + key]
                                 for key in (*FUELS, *(str(n["id"]) for n in draft["nozzles"]))
                                 if "testing_" + key in values} | overrides,
                "collections": {method: values.get(method) for method in ("upi", "card")},
                "fleet_payments": {method: values.get(method) for method in FLEET_METHODS},
                "deliveries": {fuel: values.get("delivery_" + fuel) for fuel in FUELS},
                "physical": {fuel: values.get("physical_" + fuel) for fuel in FUELS},
                "shift_note": values.get("shift_note", ""),
                # Credit is now in the owner's pending list, including any owner corrections.
                "entries": {k: v for k, v in data["entries"].items() if k != "credits"},
            }
            if draft.get("independent"):
                body["entries"]["expenses"] = []
            if after_handoff:
                finished = {row["manager_id"]: row["till_version"] for row in db.execute(
                    "SELECT manager_id, till_version FROM manager_shift_finishes WHERE shift_id = ?", (shift_id,))}
                if any(till["version"] != finished.get(till["manager_id"]) for till in load_tills(db, shift_id)):
                    fail("Other managers are still finishing their work.", 409)
        payment_limit = 100
        original = None
        if revision:
            if not row["submitted_at"]:
                fail("Only a submitted shift can be corrected.", 409)
            if db.execute("SELECT 1 FROM uncancelled_shifts WHERE station_id = ? AND id > ? LIMIT 1", (sid, shift_id)).fetchone():
                fail("A later shift already uses these readings. Resolve through a documented clarification; historical figures cannot be rewritten.", 409)
            if db.execute("SELECT 1 FROM bank_records WHERE station_id = ? AND source = ?", (sid, f"shift:{shift_id}")).fetchone():
                fail("This shift has bank reconciliation records. Its figures cannot be rewritten.", 409)
            if db.execute("SELECT 1 FROM credit_allocations WHERE station_id = ? AND shift_id = ?", (sid, shift_id)).fetchone():
                fail("This shift's credit has been allocated to customers. Its figures cannot be rewritten.", 409)
            if db.execute("SELECT 1 FROM repayments WHERE station_id = ? LIMIT 1", (sid,)).fetchone():
                fail("Customer repayments already exist. Resolve with a documented clarification to preserve customer balances.", 409)
            reason = required_note(body.get("correction_reason"), "a correction reason", 500)
            version = required_note(body.get("expected_version"), "the report version; reopen the report to correct it", 64)
            if version != hashlib.sha256(row["report_json"].encode()).hexdigest():
                fail("This report changed while you were editing. Reopen it before correcting the figures.", 409)
            original = json.loads(row["report_json"])
            payment_limit = max(payment_limit, len(original.get("entries", {}).get("payments", [])))
        mapping(body.get("entries", {}), "shift entries", ("payments", "deliveries", "expenses"))
        entries = shift_entries(body, payment_limit)
        if user["role"] == "manager":
            if any(entry["method"] == "credit" or entry["party"] for entry in entries["payments"]):
                fail("Managers record cash, UPI and card without customer details. Credit is recorded by the owner.")
            credit = body.get("collections", {}).get("credit") if isinstance(body.get("collections"), dict) else None
            if credit not in (None, "") and number(credit, 2, "credit") != 0:
                fail("Credit is recorded by the owner, not the manager.")
            saved = db.execute("SELECT version FROM manager_shift_drafts WHERE shift_id = ? AND station_id = ?", (shift_id, sid)).fetchone()
            if saved or "draft_version" in body:
                if type(body.get("draft_version")) is not int or body.get("draft_version") != (saved["version"] if saved else 0):
                    fail("This draft changed elsewhere. Reload the saved entries before submitting.", 409)
        pending = [nozzle["code"] for nozzle in draft["nozzles"] if nozzle["opening"] is None]
        if pending:
            fail("Add the opening readings before submitting: " + ", ".join(pending) + ".", 409)
        tills = report_tills(db, shift_id, body, original, fail, number, mapping) if draft.get("per_till") else []
        closings = mapping(body.get("closings"), "closing readings", (str(n["id"]) for n in draft["nozzles"]))
        testing = mapping(body.get("testing_fuel", {}), "testing fuel", (*FUELS, *(str(n["id"]) for n in draft["nozzles"])))
        prior_testing = {str(n["id"]): n.get("testing_fuel", 0) for n in original["nozzles"]} if original else {}
        collections_input = mapping(body.get("collections"), "collections", METHODS)
        if tills and (entries["expenses"] or any(entry["method"] == "cash" for entry in entries["payments"])
                      or number(collections_input.get("cash"), 2, "cash collection", optional=True)
                      or number(body.get("expenses"), 2, "till expenses", optional=True)
                      or body.get("counted") not in ("", None)):
            fail("This shift records cash collections, expenses and counts in its individual tills.")
        owner_credit = 0
        if not revision:
            pending = list(db.execute(*pending_credit_query(sid, shift_id)))
            if pending and (any(entry["method"] == "credit" for entry in entries["payments"])
                            or number(collections_input.get("credit"), 2, "credit", optional=True)):
                fail("Credit is already pending in Money for this shift. Review it there before submitting.", 409)
            for item in pending:
                entries["payments"].append({key: item[key] for key in ("party", "amount", "reference", "note")} | {"method": "credit"})
                owner_credit += item["amount"]
        deliveries_input = mapping(body.get("deliveries", {}), "deliveries", FUELS)
        physical_input = mapping(body.get("physical", {}), "physical stock readings", FUELS)
        litres = dict.fromkeys(FUELS, 0)
        for nozzle in draft["nozzles"]:
            closing_reading = number(closings.get(str(nozzle["id"])), 3, f'{nozzle["code"]} closing reading')
            if closing_reading < nozzle["opening"]:
                fail(f'{nozzle["code"]} closing reading must be at least its opening reading.')
            nozzle["closing"] = closing_reading
            nozzle["litres"] = closing_reading - nozzle["opening"]
            key = str(nozzle["id"])
            if key in testing:
                nozzle["testing_fuel"] = number(testing[key], 3, f'{nozzle["code"]} testing fuel', optional=True) or 0
            else:
                nozzle["testing_fuel"] = prior_testing.get(key, 0)
            litres[nozzle["fuel"]] += nozzle["litres"]
        fuels = {}
        for fuel in FUELS:
            rate = draft["rates"][fuel]
            delivered = [entry["quantity"] for entry in entries["deliveries"] if entry["fuel"] == fuel]
            fuels[fuel] = {
                "litres": litres[fuel], "rate": rate,
                "delivery": sum(delivered) if delivered else (
                    number(deliveries_input.get(fuel), 3, f"{fuel} delivery", optional=True) or 0),
                "physical": number(physical_input.get(fuel), 3, f"{fuel} physical stock", optional=True),
            }
            if fuel in testing:
                fuels[fuel]["testing_fuel"] = number(testing[fuel], 3, f"{fuel} testing fuel", optional=True) or 0
            elif original and "testing_fuel" in original["fuels"][fuel]:
                fuels[fuel]["testing_fuel"] = original["fuels"][fuel]["testing_fuel"]
        collections = {}
        for method in METHODS:
            amounts = [entry["amount"] for entry in entries["payments"] if entry["method"] == method]
            collections[method] = sum(amounts) if amounts else (
                number(collections_input.get(method), 2, f"{method} collection", optional=True) or 0)
        if tills:
            collections["cash"] = sum(till["cash"] for till in tills)
            expenses = sum(till["expenses"] for till in tills)
            counted = sum(till["counted"] for till in tills)
            opening_cash = sum(till["opening_cash"] for till in tills)
            for till in tills:
                for category in ("payments", "expenses"):
                    entries[category].extend(till["entries"][category])
        else:
            expenses = (sum(entry["amount"] for entry in entries["expenses"]) if entries["expenses"] else
                        number(body.get("expenses"), 2, "till expenses", optional=True) or 0)
            counted = number(body.get("counted"), 2, "actual cash counted")
            opening_cash = 0
        expected = opening_cash + collections["cash"] - expenses
        fleet_input = mapping(body.get("fleet_payments", {}), "HP Pay and DT Plus payments", FLEET_METHODS)
        fleet = original.get("fleet_payments", {}).copy() if original else {}
        for method, amount in fleet_input.items():
            fleet[method] = number(amount, 2, method.replace("_", " "), optional=True) or 0
        collection_total = sum(collections.values()) + sum(fleet.values())
        payload = {
            "nozzles": draft["nozzles"], "fuels": fuels, "collections": collections,
            "expenses": expenses, "counted": counted, "expected": expected,
            "cash_difference": counted - expected,
            "collection_total": collection_total,
            "expense_note": note(body.get("expense_note", ""), "an expense note"),
            "shift_note": note(body.get("shift_note", ""), "shift notes", 1000), "entries": entries,
            "shift_slot": draft.get("shift_slot", shift_slot(row["opened_at"])),
        }
        if tills:
            payload.update(tills=tills, opening_cash=opening_cash)
        if any(fleet.values()):
            payload["fleet_payments"] = dict.fromkeys(FLEET_METHODS, 0) | fleet
        payload = owner_metrics(payload)
        for fuel, item in payload["fuels"].items():
            if original and "original_testing_fuel" in original["fuels"][fuel]:
                item["original_testing_fuel"] = original["fuels"][fuel]["original_testing_fuel"]
            if from_draft and fuel in overrides:
                prior = draft_testing(values, draft["nozzles"], fuel)
                if overrides[fuel] in (None, ""):
                    fail("Enter the corrected testing litres.")
                if prior <= item["litres"]:
                    fail("Only excessive testing readings can be corrected at reconciliation.")
                item["original_testing_fuel"] = prior
            if item["testing_fuel"] > item["litres"]:
                fail(f"{fuel} testing cannot exceed the meter litres.")
        if revision:
            prior_review = db.execute("SELECT * FROM reviews WHERE shift_id = ?", (shift_id,)).fetchone()
            db.execute("""INSERT INTO shift_revisions(station_id, shift_id, user_id, created_at, reason, original_json, replacement_json, original_review)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                       (sid, shift_id, user["id"], now(), reason, row["report_json"], json.dumps(payload),
                        json.dumps(dict(prior_review) if prior_review else None)))
            db.execute("UPDATE shifts SET report_json = ? WHERE id = ?", (json.dumps(payload), shift_id))
            db.execute("DELETE FROM reviews WHERE shift_id = ?", (shift_id,))
        else:
            db.execute("""UPDATE shifts SET submitted_at = ?, submitted_by = ?, report_json = ? WHERE id = ?""",
                       (now(), user["id"], json.dumps(payload), shift_id))
        if not revision:
            db.execute("DELETE FROM manager_shift_drafts WHERE shift_id = ? AND station_id = ?", (shift_id, sid))
        result = report(db, sid, shift_id)
        if user["role"] == "manager" and tills:
            result["tills"] = [till for till in tills if till["manager_id"] == user["id"]]
            result["entries"] = {
                **result["entries"],
                "payments": [entry for entry in result["entries"]["payments"] if entry["method"] != "cash"],
                "expenses": [],
            }
            for till in result["tills"]:
                for category in ("payments", "expenses"):
                    result["entries"][category].extend(till["entries"][category])
        if user["role"] == "manager" and owner_credit:
            result["entries"]["payments"] = [item for item in result["entries"]["payments"] if item["method"] != "credit"]
            result["collections"]["credit"] = 0
            result["collection_total"] -= owner_credit
            result["collection_difference"] -= owner_credit
        return result


def cancellation_entries(opening, data):
    """Keep draft figures separate from posted sales, including incomplete inputs."""
    meters = {"closing_" + str(n["id"]): n for n in opening["nozzles"]}
    labels = {"counted": "Cash counted", "upi": "UPI", "card": "Card", "expenses": "Till expenses",
              "hp_pay": "HP Pay", "dt_plus": "DT Plus"}
    rows = []
    for key, value in data.get("values", {}).items():
        if not value or key in ("shift_note", "expense_note"):
            continue
        meter = meters.get(key)
        try:
            amount = Decimal(value)
            baseline = meter["opening"] if meter else 0
            if amount.is_finite() and baseline is not None and amount == Decimal(baseline).scaleb(-3):
                continue
        except (InvalidOperation, ValueError):
            pass
        if meter:
            rows.append((meter["code"] + " closing (L)", value))
        else:
            rows.append((labels.get(key, key.replace("_", " ").capitalize()), value))
    for category, entries in data.get("entries", {}).items():
        for entry in entries:
            detail = " · ".join(str(v) for v in entry.values() if v)
            if detail:
                rows.append((category.capitalize(), detail))
    return rows


def cancel_personal_shift(db, user, shift_id, body):
    sid, manager = user["station_id"], user["id"]
    reason = required_note(body.get("reason"), "a reason for cancelling the shift", 500)
    with transaction(db, immediate=True):
        row = db.execute("SELECT * FROM shifts WHERE id = ? AND station_id = ? AND opened_by = ?",
                         (shift_id, sid, manager)).fetchone()
        if not row:
            fail("Shift not found.", 404)
        opening = json.loads(row["opening_json"])
        if not opening.get("independent") or opening.get("manager_id") != manager:
            fail("Only your own personal shift can be cancelled.", 409)
        if db.execute("SELECT 1 FROM shift_cancellations WHERE shift_id = ?", (shift_id,)).fetchone():
            return {"cancelled": True}
        if row["submitted_at"] or db.execute(
                "SELECT 1 FROM manager_shift_finishes WHERE shift_id = ?", (shift_id,)).fetchone():
            fail("This shift has already been handed over.", 409)
        saved = unpack_draft(db.execute(*draft_query(sid, shift_id)).fetchone())
        if type(body.get("draft_version")) is not int or body["draft_version"] != saved["version"]:
            fail("The entries changed. Refresh the shift and check again.", 409)
        data = saved["data"] or {}
        tills = load_tills(db, shift_id)
        if (len(tills) != 1 or any(t["closed_at"] or t["cash"] or t["expenses"] or t["counted"]
                                   or any(t["entries"].values()) for t in tills)):
            fail("This till has saved activity. Review it with the owner before cancelling.", 409)
        if db.execute(*pending_credit_query(sid, shift_id)).fetchone():
            fail("Ask the owner to review pending credit before cancelling this shift.", 409)
        if db.execute("""SELECT 1 FROM automation_imports WHERE station_id = ?
                         AND matched_type = 'shift' AND matched_id = ?""", (sid, str(shift_id))).fetchone():
            fail("This shift has imported records. Review them with the owner.", 409)
        if cancellation_entries(opening, data) and body.get("confirm_mistake") is not True:
            if body.get("check_draft") is True:
                return {"cancelled": False, "needs_confirmation": True}
            fail("Confirm that the draft entries were made by mistake.", 409)
        db.execute("INSERT INTO shift_cancellations (shift_id, cancelled_by, cancelled_at, reason) VALUES (?, ?, ?, ?)",
                   (shift_id, manager, now(), reason))
        return {"cancelled": True}


def manager_finish_shift(db, user, shift_id, body):
    sid = user["station_id"]
    manager_id = user["id"]
    action = body.get("action")
    with transaction(db, immediate=True):
        row = db.execute("SELECT * FROM uncancelled_shifts WHERE station_id = ? AND id = ?", (sid, shift_id)).fetchone()
        if not row:
            fail("Shift not found.", 404)
        if row["submitted_at"]:
            return {"closed": True}
        opening = json.loads(row["opening_json"])
        independent = opening.get("independent")
        if independent and opening["manager_id"] != manager_id:
            fail("Shift not found.", 404)
        if action == "resume":
            if independent or db.execute("SELECT 1 FROM manager_meter_handoffs WHERE shift_id = ?", (shift_id,)).fetchone():
                fail("This shift has been handed over for reconciliation.", 409)
            db.execute("DELETE FROM manager_shift_finishes WHERE shift_id = ? AND manager_id = ?", (shift_id, manager_id))
            return {"closed": False}
        if action != "finish" or not open_shift_public(row).get("per_till"):
            fail("Choose a valid shift handoff.")
        tills = load_tills(db, shift_id)
        till = next((till for till in tills if till["manager_id"] == manager_id), None)
        inline = independent and "till_version" in body
        if independent and db.execute("SELECT 1 FROM manager_shift_finishes WHERE shift_id = ? AND manager_id = ?",
                                 (shift_id, manager_id)).fetchone():
            return {"closed": True}
        if not till or (not inline and not till["closed_at"]):
            fail("Close your till before finishing.", 409)
        saved = unpack_draft(db.execute(*draft_query(sid, shift_id)).fetchone())
        if type(body.get("draft_version")) is not int or body["draft_version"] != saved["version"]:
            fail("The entries changed. Review your work again.", 409)
        selection = db.execute("SELECT nozzle_ids FROM manager_shift_nozzles WHERE shift_id = ? AND manager_id = ?",
                               (shift_id, manager_id)).fetchone()
        values = (saved["data"] or {}).get("values", {})
        if independent:
            entries = shift_entries(saved["data"] or {})
            # Hand off credit once, in the same transaction as the till and meters.
            credits = (saved["data"] or {}).get("entries", {}).get("credits", [])
            if credits:
                count = len(list(db.execute(*pending_credit_query(sid, shift_id))))
                for index, sale in enumerate(credits, 1):
                    reference = sale.get("reference") or f"Shift {shift_id} credit {index}"
                    write_pending_credit(db, user, shift_id, sale | {"reference": reference}, count)
                    count += 1
            if inline:
                if type(body["till_version"]) is not int or body["till_version"] != till["version"]:
                    fail("Cash entries changed. Reload the shift before submitting.", 409)
                counted = number(values.get("counted"), 2, "cash counted")
                expenses = (sum(item["amount"] for item in entries["expenses"]) if entries["expenses"]
                            else number(values.get("expenses"), 2, "till expenses", optional=True) or 0)
                till.update(counted=counted, cash=counted, cash_from_count=True, expenses=expenses,
                            expense_note=note(values.get("expense_note", ""), "an expense note", 250),
                            entries={**till["entries"], "expenses": entries["expenses"]})
                save_till(db, shift_id, manager_id, till, closed_at=now())
                till["version"] += 1
            for method in ("upi", "card", *FLEET_METHODS):
                number(values.get(method), 2, f"{method.replace('_', ' ')} collection", optional=True)
            for fuel in FUELS:
                number(values.get("delivery_" + fuel), 3, f"{fuel} delivery", optional=True)
                number(values.get("physical_" + fuel), 3, f"{fuel} physical stock", optional=True)
        for fuel in FUELS:
            number(values.get("testing_" + fuel), 3, f"{fuel} testing fuel", optional=True)
        selected = set(json.loads(selection["nozzle_ids"])) if selection else None
        unfinished_elsewhere = set()
        if not independent and body.get("personal") is True:
            selections = {item["manager_id"]: json.loads(item["nozzle_ids"]) for item in db.execute(
                "SELECT manager_id, nozzle_ids FROM manager_shift_nozzles WHERE shift_id = ?", (shift_id,))}
            finished = {item["manager_id"]: item["till_version"] for item in db.execute(
                "SELECT manager_id, till_version FROM manager_shift_finishes WHERE shift_id = ?", (shift_id,))}
            for other in tills:
                if other["manager_id"] != manager_id and finished.get(other["manager_id"]) != other["version"]:
                    unfinished_elsewhere.update(selections.get(other["manager_id"], [n["id"] for n in opening["nozzles"]]))
        movement = dict.fromkeys(FUELS, 0)
        for nozzle in opening["nozzles"]:
            if selected is not None and nozzle["id"] not in selected:
                continue
            label = f'{nozzle["code"]} closing reading'
            closing = number(values.get(f'closing_{nozzle["id"]}'), 3, label)
            number(values.get(f'testing_{nozzle["id"]}'), 3, f'{nozzle["code"]} testing fuel', optional=True)
            if nozzle["opening"] is None or closing < nozzle["opening"]:
                fail(f"Check the opening and closing readings for {nozzle['code']}.")
            movement[nozzle["fuel"]] += closing - nozzle["opening"]
            if independent or (body.get("personal") is True and nozzle["id"] not in unfinished_elsewhere):
                db.execute("""INSERT INTO manager_meter_handoffs VALUES (?, ?, ?)
                    ON CONFLICT(shift_id, nozzle_id) DO UPDATE SET reading = excluded.reading""",
                           (shift_id, nozzle["id"], closing))
        if independent:
            for fuel in FUELS:
                if draft_testing(values, opening["nozzles"], fuel) > movement[fuel]:
                    fail(f"{fuel} testing cannot exceed the meter litres.")
        db.execute("""INSERT INTO manager_shift_finishes VALUES (?, ?, ?)
                      ON CONFLICT(shift_id, manager_id) DO UPDATE SET till_version = excluded.till_version""",
                   (shift_id, manager_id, till["version"]))
        db.execute("""INSERT INTO handoff_times VALUES (?,?,?,?)
                      ON CONFLICT(shift_id,manager_id) DO UPDATE SET
                      finished_at=excluded.finished_at,till_version=excluded.till_version""",
                   (shift_id, manager_id, till["version"], now()))
        versions = {"draft_version": saved["version"], "till_revision": till_revision(tills)}
    if independent or body.get("personal") is True:
        return {"closed": True}
    try:
        submit_shift(db, user, shift_id, versions, from_draft=True, after_handoff=True)
    except RequestError:
        # Keep the personal handoff saved when station figures still need attention.
        return {"closed": False}
    return {"closed": True}


def stock_query(sid, fuel):
    path = f"$.fuels.{fuel}"
    return ("""
        WITH totals AS (
          SELECT COUNT(*) AS submitted,
                 COALESCE(SUM(json_extract(report_json, ?)), 0) AS delivery,
                 COALESCE(SUM(json_extract(report_json, ?)), 0) AS sold,
                 MAX(CASE WHEN json_extract(report_json, ?) IS NOT NULL THEN id END) AS reading_id
          FROM shifts WHERE station_id = ? AND submitted_at IS NOT NULL
        )
        SELECT totals.*, s.submitted_at AS measured_at, json_extract(s.report_json, ?) AS measured
        FROM totals LEFT JOIN shifts s ON s.id = totals.reading_id
        """, (path + ".delivery", path + ".litres", path + ".physical", sid, path + ".physical"))


def owner_state(db, sid, selected):
    queries = [
        *config_queries(sid), *(stock_query(sid, fuel) for fuel in FUELS),
        ("SELECT 1 FROM opening_stock_confirmations WHERE station_id = ?", (sid,)),
        ("""SELECT s.id, s.opened_at, s.submitted_at, s.report_json, u.name AS submitter, r.reviewed_at
            FROM shifts s JOIN users u ON u.id = s.submitted_by LEFT JOIN reviews r ON r.shift_id = s.id
            WHERE s.station_id = ? AND s.business_date = ? AND s.submitted_at IS NOT NULL ORDER BY s.id DESC""",
         (sid, selected)),
    ]
    fuels, nozzles, petrol, diesel, stock_confirmation, rows, *business_rows = read_snapshot(db, [*queries, *business_queries(sid)])
    business = business_state(db, sid, results=business_rows)
    setup = unpack_config(fuels, nozzles)
    daily = {fuel: {"litres": 0, "sales": 0} for fuel in FUELS}
    rates = {fuel: [] for fuel in FUELS}
    stock = {}
    for fuel, totals in zip(FUELS, (petrol[0], diesel[0])):
        opening = setup["fuels"][fuel]["opening_stock"]
        physical = None if totals["measured"] is None else {
            "litres": totals["measured"], "shift_id": totals["reading_id"], "at": totals["measured_at"],
        }
        stock[fuel] = {
            "opening": opening, "delivery": totals["delivery"], "sold": totals["sold"],
            "calculated": opening + totals["delivery"] - totals["sold"], "physical": physical,
        }
    shifts = []
    for row in rows:
        payload = owner_metrics(json.loads(row["report_json"]))
        for fuel in FUELS:
            item = payload["fuels"][fuel]
            daily[fuel]["litres"] += item["sold_litres"]
            daily[fuel]["sales"] += item["sales"]
            if item["litres"] and item["rate"] not in rates[fuel]:
                rates[fuel].append(item["rate"])
        shifts.append({key: row[key] for key in ("id", "submitted_at", "submitter", "reviewed_at")} | {
            "sales": payload["sales"], "cash_difference": payload["cash_difference"],
            "shift_slot": payload.get("shift_slot", shift_slot(row["opened_at"])),
        })
    return {"date": selected, "daily": daily, "rates": rates, "stock": stock, "shifts": shifts, "setup": setup,
            "can_edit_opening_stock": not petrol[0]["submitted"],
            "opening_stock_confirmed": bool(stock_confirmation or any(row["opening_stock"] for row in fuels)),
            "business": {"active": business["active"], "active_shifts": business["active_shifts"], "tanks": business["tanks"],
                         "exceptions_count": sum(not issue["acknowledgement"] for issue in business["exceptions"]),
                         "customer_balance": business["unallocated_credit"] + sum(c["balance"] for c in business["customers"]),
                         "market_balance": sum(item["balance"] for item in business["market_receivables"])}}


def daily_stock_query(sid, day):
    return ("SELECT petrol, diesel, version FROM daily_opening_stock WHERE station_id = ? AND business_date = ?", (sid, day))


def daily_stock_public(row, day, *, editable):
    version = row["version"] if row else 0
    return {"date": day, "version": version, "locked": not editable or version >= 3,
            "amounts": {"Petrol": row["petrol"], "Diesel": row["diesel"]} if row else None}


def manager_stock_date_is_editable(db, user, day):
    if day == now()[:10]:
        return True
    active = manager_active_shift(db, user["station_id"], user["id"])
    return active is not None and active["business_date"] == day


def manager_daily_stock(db, user, day, body=None):
    sid = user["station_id"]
    if body is None:
        row = db.execute(*daily_stock_query(sid, day)).fetchone()
        return daily_stock_public(row, day, editable=manager_stock_date_is_editable(db, user, day))
    values = mapping(body, "opening stock", ("Petrol", "Diesel", "date", "version"))
    petrol, diesel = (number(values.get(fuel), 3, f"{fuel} opening stock") for fuel in FUELS)
    with transaction(db, immediate=True):
        if not manager_stock_date_is_editable(db, user, day):
            fail("You can enter opening stock for today or for your open shift.", 409)
        row = db.execute(*daily_stock_query(sid, day)).fetchone()
        current = daily_stock_public(row, day, editable=True)
        if type(values.get("version")) is not int:
            fail("Reload the opening stock before saving.", 409)
        if row and (row["petrol"], row["diesel"]) == (petrol, diesel):
            return current
        if current["locked"]:
            fail("Opening stock is locked.", 409)
        if values["version"] != current["version"]:
            fail("Someone changed the opening stock. Reopen it to see the latest numbers.", 409)
        db.execute("""INSERT INTO daily_opening_stock(station_id, business_date, petrol, diesel, version)
                      VALUES (?, ?, ?, ?, 1) ON CONFLICT(station_id, business_date)
                      DO UPDATE SET petrol = excluded.petrol, diesel = excluded.diesel, version = daily_opening_stock.version + 1""",
                   (sid, day, petrol, diesel))
        return daily_stock_public(db.execute(*daily_stock_query(sid, day)).fetchone(), day, editable=True)


def daily_owner_report(db, sid, selected, *, in_write=False):
    reader = (lambda connection, queries: [list(result) for result in execute_many(connection, queries)]) if in_write else read_snapshot
    pending, opening_rows, prior_rows, daily_stock, rows = reader(db, [
        ("""SELECT s.id, u.name AS manager, json_extract(s.opening_json, '$.shift_slot') AS slot
            FROM uncancelled_shifts s JOIN users u ON u.id = s.opened_by
            WHERE s.station_id = ? AND s.business_date = ? AND s.submitted_at IS NULL
            AND EXISTS (SELECT 1 FROM manager_shift_finishes f JOIN shift_tills t ON t.shift_id=f.shift_id
                        AND t.manager_id=f.manager_id AND t.version=f.till_version WHERE f.shift_id = s.id)
            ORDER BY s.id""", (sid, selected)),
        ("SELECT fuel, opening_stock FROM fuels WHERE station_id = ?", (sid,)),
        ("""
        SELECT
          COALESCE(SUM(json_extract(report_json, '$.fuels.Petrol.delivery')
                       - json_extract(report_json, '$.fuels.Petrol.litres')), 0) AS Petrol,
          COALESCE(SUM(json_extract(report_json, '$.fuels.Diesel.delivery')
                       - json_extract(report_json, '$.fuels.Diesel.litres')), 0) AS Diesel
        FROM shifts WHERE station_id = ? AND business_date < ? AND submitted_at IS NOT NULL
        """, (sid, selected)),
        daily_stock_query(sid, selected),
        ("""
        SELECT s.id, s.opened_at, s.submitted_at, s.report_json, u.name AS submitter,
               r.reviewed_at, r.note AS review_note, reviewer.name AS reviewer,
               (SELECT COUNT(*) FROM corrections c JOIN users manager ON manager.id = c.requested_by
                WHERE c.station_id = s.station_id AND c.shift_id = s.id AND c.resolved_at IS NULL
                  AND manager.role = 'manager') AS pending_manager_edits
        FROM shifts s JOIN users u ON u.id = s.submitted_by
        LEFT JOIN reviews r ON r.shift_id = s.id
        LEFT JOIN users reviewer ON reviewer.id = r.user_id
        WHERE s.station_id = ? AND s.business_date = ? AND s.submitted_at IS NOT NULL ORDER BY s.id
        """, (sid, selected)),
    ])
    opening = dict.fromkeys(FUELS, 0) | {row["fuel"]: row["opening_stock"] for row in opening_rows}
    prior = prior_rows[0]
    fuels = {
        fuel: {"opening_stock": opening[fuel] + prior[fuel], "litres": 0, "sales": 0,
               "delivery": 0, "meter_litres": 0, "testing_fuel": 0, "rates": [],
               "closing_stock": opening[fuel] + prior[fuel], "physical": None}
        for fuel in FUELS
    }
    payments = dict.fromkeys(METHODS, 0)
    fleet = dict.fromkeys(FLEET_METHODS, 0)
    till = dict.fromkeys(("opening_cash", "expenses", "expected", "counted", "cash_difference", "shortage", "overage"), 0)
    shifts = []
    nozzles = {}
    for row in rows:
        payload = owner_metrics(json.loads(row["report_json"]))
        for method in METHODS:
            payments[method] += payload["collections"].get(method, 0)
        for method, amount in payload.get("fleet_payments", {}).items():
            fleet[method] += amount
        for field in ("expenses", "expected", "counted", "cash_difference"):
            if payload[field] is None:
                till[field] = None
            elif till[field] is not None:
                till[field] += payload[field]
        till["opening_cash"] += payload.get("opening_cash", 0)
        for drawer in payload.get("tills") or [payload]:
            variance = drawer["cash_difference"]
            if variance is None:
                continue
            till["shortage"] += max(0, -variance)
            till["overage"] += max(0, variance)
        shift_fuels = {}
        for fuel, summary in fuels.items():
            entry = payload["fuels"][fuel]
            meter_litres = entry["litres"]
            testing = entry["testing_fuel"]
            sold = entry["sold_litres"]
            shift_fuels[fuel] = entry | {
                "litres": sold,
                "meter_litres": meter_litres, "testing_fuel": testing,
            }
            for field in ("litres", "sales", "delivery", "meter_litres", "testing_fuel"):
                summary[field] += shift_fuels[fuel][field]
            if meter_litres and entry["rate"] not in summary["rates"]:
                summary["rates"].append(entry["rate"])
            summary["closing_stock"] += entry["delivery"] - meter_litres
            if entry.get("physical") is not None:
                summary["physical"] = {
                    "litres": entry["physical"], "shift_id": row["id"],
                    "submitted_at": row["submitted_at"], "book_at_reading": summary["closing_stock"],
                    "difference": entry["physical"] - summary["closing_stock"],
                }
        for nozzle in payload["nozzles"]:
            meter = nozzles.setdefault(nozzle["id"], {
                "code": nozzle["code"], "fuel": nozzle["fuel"], "opening": nozzle["opening"], "litres": 0, "testing_fuel": 0,
            })
            meter["closing"] = nozzle["closing"]
            meter["litres"] += nozzle["litres"]
            meter["testing_fuel"] += nozzle.get("testing_fuel", 0)
        shift_sales = payload["sales"]
        fields = ("id", "opened_at", "submitted_at", "submitter", "reviewed_at", "review_note", "reviewer",
                  "pending_manager_edits")
        shifts.append({key: row[key] for key in fields} | {
            key: payload[key] for key in ("expenses", "expected", "counted", "cash_difference", "expense_note")
        } | {"sales": shift_sales, "collection_difference": payload["collection_total"] - shift_sales,
             "payments": {method: payload["collections"].get(method, 0) for method in METHODS},
             "shift_slot": payload.get("shift_slot", shift_slot(row["opened_at"])), "fleet_payments": payload.get("fleet_payments", {}),
             "opening_cash": payload.get("opening_cash", 0), "tills": payload.get("tills", []),
             "litres": sum(fuel["litres"] for fuel in shift_fuels.values()),
             "testing_fuel": sum(fuel["testing_fuel"] for fuel in shift_fuels.values()),
             "fuels": shift_fuels, "nozzles": payload["nozzles"],
             "entries": payload.get("entries", {}), "shift_note": payload.get("shift_note", "")})
    sales = sum(fuel["sales"] for fuel in fuels.values())
    accounted = sum(payments.values()) + sum(fleet.values())
    return {
        "date": selected, "pending": list(map(dict, pending)), "payments": payments, "fleet_payments": fleet, "till": till, "fuels": fuels, "shifts": shifts,
        "recorded_opening_stock": daily_stock_public(daily_stock[0] if daily_stock else None, selected, editable=selected == now()[:10]),
        "testing_fuel": sum(fuel["testing_fuel"] for fuel in fuels.values()),
        "nozzles": list(nozzles.values()), "sales": sales, "litres": sum(fuel["litres"] for fuel in fuels.values()),
        "receipts": accounted - payments["credit"], "accounted": accounted, "sales_difference": accounted - sales,
    }


def review_shift(db, user, shift_id, body):
    sid = user["station_id"]
    review_note = note(body.get("note", ""), "a review note", 500)
    with transaction(db, immediate=True):
        existing = report(db, sid, shift_id)
        if existing["review"]:
            fail("This shift has already been reviewed.", 409)
        db.execute("INSERT INTO reviews VALUES (?, ?, ?, ?)", (shift_id, user["id"], now(), review_note))
        return report(db, sid, shift_id)


def save_nozzle_machine(db, sid, nozzle_id, machine_id):
    if machine_id is not None and (
            type(machine_id) is not int or not 0 < machine_id < 10**18 or
            not db.execute("SELECT 1 FROM machines WHERE station_id = ? AND id = ?", (sid, machine_id)).fetchone()):
        fail("Choose a machine from this station.")
    db.execute("""INSERT INTO nozzle_machines(nozzle_id, machine_id) VALUES (?, ?)
                  ON CONFLICT(nozzle_id) DO UPDATE SET machine_id = excluded.machine_id""",
               (nozzle_id, machine_id))


MACHINES_QUERY = "SELECT id, name FROM machines WHERE station_id = ? ORDER BY id"


def save_config(db, sid, body):
    with transaction(db, immediate=True):
        if "machine" in body:
            machine = mapping(body["machine"], "machine details", ("name",))
            name = required_note(machine.get("name", ""), "a machine name", 40)
            try:
                db.execute("INSERT INTO machines(station_id, name) VALUES (?, ?)", (sid, name))
            except sqlite3.IntegrityError:
                fail("A machine with that name already exists.", 409)
        if "rates" in body:
            rates = mapping(body["rates"], "fuel rates")
            for fuel in FUELS:
                rate = number(rates.get(fuel), 2, f"{fuel} rate")
                if not 0 < rate <= 100_000:
                    fail(f"{fuel} rate must be between ₹0.01 and ₹1,000 per litre.")
                db.execute("UPDATE fuels SET rate = ? WHERE station_id = ? AND fuel = ?", (rate, sid, fuel))
        if "nozzle" in body:
            nozzle = mapping(body["nozzle"], "nozzle details")
            code = note(nozzle.get("code", ""), "a nozzle code", 20)
            fuel = nozzle.get("fuel")
            if not code or fuel not in FUELS:
                fail("Enter a nozzle code and pick Petrol or Diesel.")
            count = db.execute("""SELECT COUNT(*) AS total FROM nozzles n LEFT JOIN retired_nozzles r ON r.nozzle_id = n.id
                                  WHERE n.station_id = ? AND r.nozzle_id IS NULL""", (sid,)).fetchone()["total"]
            if count >= 50:
                fail("This station has reached the limit of 50 nozzles.", 409)
            try:
                added = db.execute("INSERT INTO nozzles(station_id, code, fuel) VALUES (?, ?, ?) RETURNING id",
                                   (sid, code, fuel)).fetchone()
            except sqlite3.IntegrityError:
                fail("A nozzle with that code already exists.", 409)
            if "machine_id" in nozzle:
                save_nozzle_machine(db, sid, added["id"], nozzle["machine_id"])
        if "rename_nozzle" in body:
            rename = mapping(body["rename_nozzle"], "nozzle details", ("id", "code", "machine_id"))
            ident = rename.get("id")
            if type(ident) is not int or not 0 < ident < 10**18:
                fail("Choose a valid nozzle.")
            code = required_note(rename.get("code", ""), "a nozzle name", 20)
            try:
                renamed = db.execute("""UPDATE nozzles SET code = ? WHERE station_id = ? AND id = ?
                                        AND id NOT IN (SELECT nozzle_id FROM retired_nozzles) RETURNING id""",
                                     (code, sid, ident)).fetchone()
            except sqlite3.IntegrityError:
                fail("A nozzle with that name already exists.", 409)
            if not renamed:
                fail("Nozzle not found.", 404)
            if "machine_id" in rename:
                save_nozzle_machine(db, sid, ident, rename["machine_id"])
        if "remove_nozzle" in body:
            ident = body["remove_nozzle"]
            if type(ident) is not int or not 0 < ident < 10**18:
                fail("Choose a valid nozzle.")
            removed = db.execute("""INSERT INTO retired_nozzles(nozzle_id)
                                    SELECT id FROM nozzles WHERE station_id = ? AND id = ?
                                    ON CONFLICT(nozzle_id) DO UPDATE SET nozzle_id = excluded.nozzle_id
                                    RETURNING nozzle_id""", (sid, ident)).fetchone()
            if not removed:
                fail("Nozzle not found.", 404)
        if "opening_stock" in body:
            stock = mapping(body["opening_stock"], "opening stock")
            if db.execute("SELECT 1 FROM shifts WHERE station_id = ? AND submitted_at IS NOT NULL", (sid,)).fetchone():
                fail("Opening stock is locked once the first shift is submitted.", 409)
            for fuel in FUELS:
                quantity = number(stock.get(fuel), 3, f"{fuel} opening stock")
                db.execute("UPDATE fuels SET opening_stock = ? WHERE station_id = ? AND fuel = ?",
                           (quantity, sid, fuel))
            db.execute("INSERT INTO opening_stock_confirmations VALUES (?) ON CONFLICT DO NOTHING", (sid,))
        if "nozzle_openings" in body:
            save_nozzle_openings(db, sid, body["nozzle_openings"])
        return config(db, sid)


def save_nozzle_openings(db, sid, readings):
    nozzles, active = execute_many(db, [
        config_queries(sid)[1], (UNRECONCILED_SHIFTS_QUERY, (sid,)),
    ])
    nozzles = {str(row["id"]): row["code"] for row in nozzles}
    readings = mapping(readings, "nozzle opening readings", nozzles)
    openings = {row["id"]: json.loads(row["opening_json"]) for row in active}
    running = {str(nozzle["id"]): (shift_id, nozzle)
               for shift_id, opening in openings.items() for nozzle in opening["nozzles"]}
    changed = set()
    closings, _ = personal_meter_state(db, sid)
    for key, value in readings.items():
        ident = int(key)
        if key in running:
            shift_id, nozzle = running[key]
            if nozzle["opening"] is not None:
                fail(f"{nozzles[key]} already has an opening reading for this shift.", 409)
            nozzle.update(opening=number(value, 3, f"{nozzles[key]} opening reading"),
                          opening_source="owner")
            changed.add(shift_id)
            continue
        if ident in closings:
            fail(f"{nozzles[key]} uses the last submitted closing reading.", 409)
        reading = number(value, 3, f"{nozzles[key]} opening reading", optional=True)
        if reading is None:
            db.execute("DELETE FROM nozzle_opening_readings WHERE nozzle_id = ?", (ident,))
        else:
            db.execute("DELETE FROM manager_opening_readings WHERE nozzle_id = ?", (ident,))
            db.execute("""INSERT INTO nozzle_opening_readings VALUES (?, ?)
                       ON CONFLICT(nozzle_id) DO UPDATE SET reading = excluded.reading""", (ident, reading))
    for shift_id in changed:
        db.execute("UPDATE shifts SET opening_json = ? WHERE id = ?", (json.dumps(openings[shift_id]), shift_id))


def draft_testing(values, nozzles, fuel):
    keys = ["testing_" + fuel] if "testing_" + fuel in values else [
        f"testing_{n['id']}" for n in nozzles if n["fuel"] == fuel]
    return sum(number(values.get(k), 3, f"{fuel} testing", optional=True) or 0 for k in keys)


def shift_meter_readings(db, user, method, shift_id, body):
    sid = user["station_id"]
    with transaction(db, immediate=method == "POST"):
        shift = db.execute("SELECT * FROM uncancelled_shifts WHERE station_id = ? AND id = ?", (sid, shift_id)).fetchone()
        if not shift:
            fail("Shift not found.", 404)
        if shift["submitted_at"]:
            fail("This shift has already been submitted. Open its report to correct readings.", 409)
        draft = unpack_draft(db.execute(*draft_query(sid, shift_id)).fetchone())
        opening = json.loads(shift["opening_json"])
        nozzles = opening["nozzles"]
        data = draft["data"] or {"values": {}, "entries": {}}
        if method == "GET":
            tills = load_tills(db, shift_id) if opening.get("per_till") else []
            return {"version": draft["version"], "till_revision": till_revision(tills), "tills": tills,
                    "testing": {fuel: draft_testing(data["values"], nozzles, fuel) for fuel in FUELS},
                    "nozzles": [
                {**nozzle, "closing": data["values"].get(f'closing_{nozzle["id"]}', "")} for nozzle in nozzles]}
        if type(body.get("version")) is not int or body["version"] != draft["version"]:
            fail("The shift draft changed. Close this form and reopen it to load the latest readings.", 409)
        by_id = {str(nozzle["id"]): nozzle for nozzle in nozzles}
        openings = mapping(body.get("openings", {}), "opening readings", by_id)
        for key, value in openings.items():
            nozzle = by_id[key]
            if nozzle["opening"] is not None:
                fail(f'{nozzle["code"]} already has an opening reading. Reopen this form.', 409)
            nozzle.update(opening=number(value, 3, f'{nozzle["code"]} opening reading'),
                          opening_source="owner", opening_saved_by=user["name"])
        if openings:
            db.execute("UPDATE shifts SET opening_json = ? WHERE id = ?", (json.dumps(opening), shift_id))
        readings = mapping(body.get("closings"), "closing readings", by_id)
        handed_off = {row["nozzle_id"]: row["reading"] for row in db.execute(
            "SELECT nozzle_id, reading FROM manager_meter_handoffs WHERE shift_id = ?", (shift_id,))}
        for key, value in readings.items():
            nozzle = by_id[key]
            field = f"closing_{key}"
            reading = number(value, 3, f'{nozzle["code"]} closing reading', optional=True)
            if nozzle["id"] in handed_off and reading != handed_off[nozzle["id"]]:
                fail(f'{nozzle["code"]} was handed over to the next shift.', 409)
            if reading is None:
                data["values"].pop(field, None)
            elif nozzle["opening"] is None:
                fail(f'Enter the opening reading for {nozzle["code"]} first.', 409)
            elif reading < nozzle["opening"]:
                fail(f'{nozzle["code"]} closing reading must be at least its opening reading.')
            else:
                data["values"][field] = str(Decimal(reading).scaleb(-3))
        return (save_draft(db, user, shift_id, draft["version"], data, now) if readings or openings
                else {"version": draft["version"]})


def list_managers(db, station_id):
    return [dict(row) for row in db.execute(
        """SELECT u.id, u.name, u.login_id, COALESCE(mc.disabled, 0) AS disabled FROM users u
        LEFT JOIN manager_controls mc ON mc.user_id = u.id
        WHERE u.station_id = ? AND u.role = 'manager' ORDER BY u.id""",
        (station_id,),
    )]


def create_manager(db, user, data):
    station_id = user["station_id"]
    name = note(data.get("name", ""), "the manager's name", 80)
    if not name:
        fail("Enter the manager's name.")
    phone = indian_mobile(data.get("phone"))
    if not phone:
        fail("Enter a valid Indian mobile number.")
    password = data.get("password")
    if not valid_new_password(password):
        fail("Use a password of 15–200 characters.")
    salt = secrets.token_hex(16)
    digest = password_hash(password, salt)
    with transaction(db, immediate=True):
        if db.execute("SELECT 1 FROM users WHERE login_id = ?", (phone,)).fetchone():
            fail("That mobile number is already registered.", 409)
        insert_user(db, station_id, "manager", phone, name, salt, digest)
        target = db.execute("SELECT id FROM users WHERE login_id = ?", (phone,)).fetchone()
        audit_account(db, station_id, user["id"], target["id"], "create")
    return {"name": name, "login_id": phone}


def required_note(value, label, limit=150):
    value = note(value, label, limit)
    if not value:
        fail(f"Enter {label}.")
    return value


def business_date(value, label="a date"):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        fail(f"Enter {label} as YYYY-MM-DD.")


def corrections_query(sid, shift_id=None, requester_role=None):
    return ("""SELECT c.*, u.name AS requester, u.role AS requester_role, m.name AS responder,
                      s.business_date, s.submitted_at
        FROM corrections c JOIN users u ON u.id = c.requested_by JOIN shifts s ON s.id = c.shift_id
        LEFT JOIN users m ON m.id = c.responded_by
        WHERE c.station_id = ? AND (? IS NULL OR c.shift_id = ?)
          AND (? IS NULL OR u.role = ?) ORDER BY c.id DESC""",
            (sid, shift_id, shift_id, requester_role, requester_role))


def correction_list(db, sid, shift_id=None, requester_role=None):
    return list(map(dict, db.execute(*corrections_query(sid, shift_id, requester_role))))


def manager_edit_query(user, condition, value):
    return ("""SELECT s.*, n.nozzle_ids
        FROM shifts s LEFT JOIN shift_tills t ON t.shift_id = s.id AND t.manager_id = ?
        LEFT JOIN manager_shift_finishes f ON f.shift_id = s.id AND f.manager_id = t.manager_id
            AND f.till_version = t.version
        LEFT JOIN manager_shift_nozzles n ON n.shift_id = s.id AND n.manager_id = ?
        WHERE s.station_id = ? AND """ + condition + """
          AND ((s.submitted_at IS NOT NULL AND (t.manager_id IS NOT NULL OR
               (s.opened_by = ? AND NOT COALESCE(json_extract(s.opening_json, '$.per_till'), 0))))
               OR f.manager_id IS NOT NULL)
        ORDER BY s.id DESC""", (user["id"], user["id"], user["station_id"], value, user["id"]))


def manager_shift_history(db, user, day, *, include_setup=False):
    manager = user["id"]
    sid = user["station_id"]
    history = ("""
        SELECT s.id, s.opened_at, json_extract(s.opening_json, '$.shift_slot') AS slot,
               CASE WHEN c.shift_id IS NOT NULL THEN 'cancelled'
                    WHEN s.submitted_at IS NOT NULL OR f.manager_id IS NOT NULL THEN 'completed'
                    ELSE 'in_progress' END AS status
        FROM shifts s
        LEFT JOIN shift_cancellations c ON c.shift_id = s.id
        LEFT JOIN shift_tills t ON t.shift_id = s.id AND t.manager_id = ?
        LEFT JOIN manager_shift_finishes f ON f.shift_id = s.id AND f.manager_id = t.manager_id
            AND f.till_version = t.version
        WHERE s.station_id = ? AND s.business_date = ?
          AND (t.manager_id IS NOT NULL OR
               (s.opened_by = ? AND NOT COALESCE(json_extract(s.opening_json, '$.per_till'), 0)))
        ORDER BY s.id DESC""", (manager, user["station_id"], day, manager))
    slots = {slot: [] for slot in (1, 2, 3)}
    if include_setup:
        # Batch the list and setup in one read. Opening the shift still rechecks
        # ownership, availability and rates inside the write transaction.
        rows, active, fuels, nozzles, busy, *rates = read_snapshot(db, [
            history, manager_active_query(sid, manager), *config_queries(sid),
            (BUSY_NOZZLES_QUERY, (sid, sid)),
            *(history_rates_query(sid, day, slot) for slot in slots),
        ])
    else:
        rows = db.execute(*history)
    for row in rows:
        slot = row["slot"] or shift_slot(row["opened_at"])
        slots[slot].append({"id": row["id"], "status": row["status"]})
    result = [{"shift_slot": slot, "records": records} for slot, records in slots.items()]
    if include_setup:
        busy_ids = {row["nozzle_id"] for row in busy}
        for item, snapshots in zip(result, rates):
            if active or any(record["status"] != "cancelled" for record in item["records"]):
                continue
            setup = unpack_config(fuels, nozzles)
            for nozzle in setup["nozzles"]:
                nozzle.update(opening=None, in_use=nozzle["id"] in busy_ids)
            apply_history_rates(setup, snapshots)
            item["setup"] = setup
    return result


def manager_past_shifts(db, user, day):
    rows = db.execute(*manager_edit_query(user, "s.business_date = ?", day))
    return [{"id": row["id"], "shift_slot": open_shift_public(row)["shift_slot"]} for row in rows]


def manager_edit_fields(db, user, row):
    opening = open_shift_public(row)
    saved_report = json.loads(row["report_json"]) if row["submitted_at"] else None
    tills = saved_report.get("tills", []) if saved_report is not None else load_tills(db, row["id"])
    till = next((t for t in tills if t["manager_id"] == user["id"]), None)
    all_fields = opening.get("independent") or (row["opened_by"] == user["id"] and len(tills) <= 1)
    selected = set(json.loads(row["nozzle_ids"])) if row["nozzle_ids"] is not None else set()
    draft = {} if saved_report is not None else (
        unpack_draft(db.execute(*draft_query(user["station_id"], row["id"])).fetchone())["data"] or {})
    values = draft.get("values", {})
    fields = {}

    def add(key, label, value, scale=0, minimum=0, optional=False):
        fields[key] = {"label": label, "value": value, "scale": scale,
                       "minimum": minimum, "optional": optional}

    def draft_number(key, scale):
        value = values.get(key)
        if value in ("", None):
            return None
        try:
            return number(value, scale, key)
        except RequestError:
            return None

    for nozzle in (saved_report or opening)["nozzles"]:
        if not all_fields and nozzle["id"] not in selected:
            continue
        ident = nozzle["id"]
        closing = nozzle.get("closing") if saved_report is not None else draft_number(f"closing_{ident}", 3)
        add(f"opening_{ident}", f"{nozzle['code']} opening reading", nozzle["opening"], 3)
        add(f"closing_{ident}", f"{nozzle['code']} closing reading", closing, 3, nozzle["opening"] or 0)
    if till:
        add("opening_cash", "Opening cash", till["opening_cash"], 2)
        add("cash", "Cash collected", till["cash"], 2)
        add("expenses", "Till expenses", till["expenses"], 2)
        add("counted", "Cash counted", till["counted"], 2)
        add("expense_note", "Expense note", till.get("expense_note", ""))
    elif all_fields and saved_report is not None and not opening.get("per_till"):
        add("cash", "Cash collected", saved_report["collections"]["cash"], 2)
        for key, label in (("expenses", "Till expenses"), ("counted", "Cash counted")):
            add(key, label, saved_report[key], 2)
        add("expense_note", "Expense note", saved_report.get("expense_note", ""))
    if all_fields:
        figures = (saved_report.get("collections", {}) | saved_report.get("fleet_payments", {})) if saved_report else {}
        for method, label in (("upi", "UPI"), ("card", "Card"), ("hp_pay", "HP Pay"), ("dt_plus", "DT Plus")):
            add(method, label + " collected", figures.get(method, 0) if saved_report else draft_number(method, 2) or 0, 2)
        for fuel in FUELS:
            testing_key = "testing_" + fuel
            if saved_report is not None:
                tested = shift_testing_litres(saved_report, fuel)
            elif testing_key in values:
                tested = draft_number(testing_key, 3) or 0
            else:
                tested = sum(draft_number(f"testing_{n['id']}", 3) or 0 for n in opening["nozzles"] if n["fuel"] == fuel)
            add(testing_key, f"Testing {fuel.lower()} (L)", tested, 3)
            for kind, label in (("delivery", f"{fuel} delivered"), ("physical", f"{fuel} left in tank")):
                key = f"{kind}_{fuel}"
                value = saved_report["fuels"][fuel][kind] if saved_report else draft_number(key, 3)
                add(key, label, value if kind == "physical" else value or 0, 3, optional=kind == "physical")
        add("shift_note", "Shift note", (saved_report or values).get("shift_note", ""))
    add("other", "Other entry details", "")
    return fields


def manager_past_shift(db, user, method, shift_id, body):
    with transaction(db, immediate=method == "POST"):
        row = db.execute(*manager_edit_query(user, "s.id = ?", shift_id)).fetchone()
        if not row:
            fail("Shift not found.", 404)
        fields = manager_edit_fields(db, user, row)
        if method == "GET":
            edits = [item for item in correction_list(db, user["station_id"], shift_id, "manager")
                     if item["requested_by"] == user["id"]]
            return {"id": shift_id, "date": row["business_date"], "fields": fields, "edits": edits}
        values = mapping(body, "shift edit", ("field", "before", "value", "reason"))
        key = values.get("field")
        if not isinstance(key, str) or key not in fields:
            fail("Choose an entry to edit.")
        field = fields[key]
        before = values.get("before")
        if "before" not in values or type(before) is not type(field["value"]) or before != field["value"]:
            fail("This entry changed. Go back and open it again.", 409)
        value = values.get("value")
        label = field["label"]
        if field["scale"]:
            value = number(value, field["scale"], label, optional=field["optional"])
            if value is not None and value < field["minimum"]:
                fail("The closing reading must be at least the opening reading.")
        else:
            value = note(value, label, 1000)
        if value == before:
            fail("Enter a different value.")
        reason = required_note(values.get("reason"), "a reason for the edit", 500)
        response = json.dumps({"field": key, "label": label, "before": before, "after": value, "scale": field["scale"]})
        duplicate = db.execute("""SELECT id FROM corrections WHERE station_id = ? AND shift_id = ?
            AND requested_by = ? AND response = ? AND resolved_at IS NULL""",
            (user["station_id"], shift_id, user["id"], response)).fetchone()
        if not duplicate:
            stamp = now()
            db.execute("""INSERT INTO corrections(station_id, shift_id, requested_by, requested_at, reason,
                response, responded_by, responded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (user["station_id"], shift_id, user["id"], stamp, reason, response, user["id"], stamp))
        return {"ok": True}


def respond_correction(db, user, correction_id, body):
    response = required_note(body.get("response"), "a clarification or proposed correction", 1000)
    with transaction(db, immediate=True):
        row = db.execute("SELECT * FROM corrections WHERE id = ? AND station_id = ?", (correction_id, user["station_id"])).fetchone()
        if not row:
            fail("Correction request not found.", 404)
        if row["resolved_at"] or row["responded_at"]:
            fail("This request has already been answered or closed.", 409)
        db.execute("UPDATE corrections SET response = ?, responded_by = ?, responded_at = ? WHERE id = ?",
                   (response, user["id"], now(), correction_id))
    return {"ok": True}


def active_shift_summary(row):
    hours = max(0, (datetime.fromisoformat(now()) - datetime.fromisoformat(row["opened_at"])).total_seconds() / 3600)
    return {**open_shift_public(row), "opener": row["opener"], "hours": round(hours, 1), "overdue": hours >= 12}


def business_queries(sid):
    return [
        ("""SELECT s.*, u.name AS opener,
                EXISTS(SELECT 1 FROM manager_shift_finishes f JOIN shift_tills t ON t.shift_id=f.shift_id
                       AND t.manager_id=f.manager_id AND t.version=f.till_version WHERE f.shift_id = s.id) AS handed_over
                FROM uncancelled_shifts s JOIN users u ON u.id = s.opened_by WHERE s.station_id = ? ORDER BY s.id""", (sid,)),
        ("SELECT * FROM customers WHERE station_id = ?", (sid,)),
        ("SELECT r.*, u.name AS actor FROM repayments r JOIN users u ON u.id = r.user_id WHERE r.station_id = ? ORDER BY r.id", (sid,)),
        ("SELECT b.*, u.name AS actor FROM bank_records b JOIN users u ON u.id = b.user_id WHERE b.station_id = ? ORDER BY b.id", (sid,)),
        ("SELECT * FROM tanks WHERE station_id = ?", (sid,)),
        ("SELECT r.shift_id FROM reviews r JOIN shifts s ON s.id = r.shift_id WHERE s.station_id = ?", (sid,)),
        ("SELECT * FROM exception_acknowledgements WHERE station_id = ?", (sid,)),
        ("SELECT fuel, opening_stock FROM fuels WHERE station_id = ?", (sid,)),
        corrections_query(sid),
        ("SELECT * FROM credit_allocations WHERE station_id = ? ORDER BY id", (sid,)),
        ("SELECT v.*, u.name AS actor FROM record_voids v JOIN users u ON u.id = v.user_id WHERE v.station_id = ?", (sid,)),
        ("SELECT r.*, u.name AS actor FROM market_receivables r JOIN users u ON u.id = r.user_id WHERE r.station_id = ? ORDER BY r.id DESC", (sid,)),
        ("SELECT r.*, u.name AS actor FROM market_receipts r JOIN users u ON u.id = r.user_id WHERE r.station_id = ? ORDER BY r.id DESC", (sid,)),
    ]


def business_state(db, sid, *, in_write=False, results=None):
    if results is None:
        queries = business_queries(sid)
        results = ([list(rows) for rows in execute_many(db, queries)] if in_write else read_snapshot(db, queries))
    shifts, configs, repayments, bank, tanks, reviews, acks, fuels, corrections, allocations, voids, market, market_receipts = results
    void_lookup = {(row["record_type"], row["record_id"]): dict(row) for row in voids}
    repayment_history = [dict(row) | {"void": void_lookup.get(("repayment", row["id"]))} for row in repayments]
    bank_history = [dict(row) | {"void": void_lookup.get(("bank", row["id"]))} for row in bank]
    repayments = [row for row in repayment_history if not row["void"]]
    bank = [row for row in bank_history if not row["void"]]
    bank_by_source = defaultdict(list)
    allocations_by_shift = defaultdict(list)
    for row in bank:
        bank_by_source[row["source"], row["method"]].append(row)
    for row in allocations:
        allocations_by_shift[row["shift_id"]].append(row)
    customers = {row["customer_key"]: dict(row) | {"sales": 0, "repaid": 0, "transactions": []} for row in configs}
    settlements = []
    exceptions = []
    stock = {row["fuel"]: row["opening_stock"] for row in fuels}
    reviewed = {row["shift_id"] for row in reviews}
    active = None
    active_shifts = []
    unallocated = 0
    unallocated_shifts = []

    def customer(name):
        key = name.strip().casefold()
        return customers.setdefault(key, {"customer_key": key, "name": name.strip(), "due_date": "", "sales": 0, "repaid": 0, "transactions": []})

    def issue(key, kind, message, signature, shift_id=None):
        exceptions.append({"key": key, "kind": kind, "message": message, "signature": str(signature), "shift_id": shift_id})

    def receivable(source, method, expected, label, available_on):
        records = bank_by_source.get((source, method), [])
        gross = sum(item["amount"] + item["fees"] for item in records)
        settlements.append({"source": source, "method": method, "label": label, "expected": expected,
                            "banked": sum(item["amount"] for item in records), "fees": sum(item["fees"] for item in records),
                            "remaining": expected - gross, "records": records, "available_on": available_on})

    for row in shifts:
        if not row["submitted_at"]:
            active = active_shift_summary(row)
            active_shifts.append({"handed_over": bool(row["handed_over"])} | {key: active[key] for key in ("id", "opener", "business_date")})
            if active["overdue"] and not row["handed_over"]:
                issue(f"overdue:{row['id']}", "Overdue shift", f"Shift #{row['id']} has been open for {active['hours']:.1f} hours.", row["opened_at"], row["id"])
            continue
        payload = owner_metrics(json.loads(row["report_json"]))
        shift_id = row["id"]
        if payload.get("tills"):
            for till in payload["tills"]:
                difference = till["cash_difference"]
                if difference:
                    issue(f"till_cash_difference:{shift_id}:{till['manager_id']}", "Till cash difference",
                          f"Shift #{shift_id}, {till['manager']}: ₹{difference / 100:,.2f}.", difference, shift_id)
        elif payload["cash_difference"]:
            difference = payload["cash_difference"]
            issue(f"cash_difference:{shift_id}", "Cash difference",
                  f"Shift #{shift_id}: ₹{difference / 100:,.2f}.", difference, shift_id)
        if payload["collection_difference"]:
            difference = payload["collection_difference"]
            issue(f"collection_difference:{shift_id}", "Collection difference",
                  f"Shift #{shift_id}: ₹{difference / 100:,.2f}.", difference, shift_id)
        if shift_id not in reviewed:
            issue(f"review:{shift_id}", "Pending review", f"Shift #{shift_id} is awaiting owner review.", hashlib.sha256(row["report_json"].encode()).hexdigest(), shift_id)
        for fuel in FUELS:
            item = payload["fuels"][fuel]
            if item["testing_fuel"] > item["litres"]:
                issue(f"testing:{shift_id}:{fuel}", "Check testing fuel",
                      f"Shift #{shift_id} · {fuel} testing exceeds the meter litres.",
                      item["testing_fuel"] - item["litres"], shift_id)
            stock[fuel] += item["delivery"] - item["litres"]
            if item["physical"] is not None and item["physical"] != stock[fuel]:
                diff = item["physical"] - stock[fuel]
                issue(f"stock:{shift_id}:{fuel}", "Stock difference", f"Shift #{shift_id}, {fuel}: physical minus book stock {diff / 1000:,.3f} L.", diff, shift_id)
        credit_entries = [item for item in payload.get("entries", {}).get("payments", []) if item["method"] == "credit"]
        if not credit_entries:
            assigned = allocations_by_shift.get(shift_id, [])
            remaining = payload["collections"].get("credit", 0) - sum(item["amount"] for item in assigned)
            unallocated += remaining
            if remaining:
                unallocated_shifts.append({"shift_id": shift_id, "remaining": remaining})
            for allocation in assigned:
                item = customer(allocation["name"])
                item["sales"] += allocation["amount"]
                item["transactions"].append({"date": row["business_date"], "type": "Allocated credit sale", "amount": allocation["amount"],
                                             "reference": allocation["reference"], "note": "Allocated by owner", "shift_id": shift_id})
        for entry in credit_entries:
            item = customer(entry["party"])
            item["sales"] += entry["amount"]
            item["transactions"].append({"date": row["business_date"], "type": "Credit sale", "amount": entry["amount"],
                                         "reference": entry["reference"], "note": entry["note"], "shift_id": shift_id})
        received = payload["collections"] | payload.get("fleet_payments", {})
        received["cash"] = max(0, payload["counted"] - payload.get("opening_cash", 0))
        for method in ("upi", "card", "cash", *FLEET_METHODS):
            expected = received.get(method, 0)
            if expected:
                receivable(f"shift:{shift_id}", method, expected, f"Shift #{shift_id} · {row['business_date']}", row["business_date"])
    for row in repayments:
        item = customers.get(row["customer_key"])
        if item is None:
            continue
        item["repaid"] += row["amount"]
        item["transactions"].append({"date": row["paid_on"], "type": "Repayment", "amount": -row["amount"],
                                     "reference": row["reference"], "note": row["note"], "actor": row["actor"]})
        if row["method"] == "cash":
            receivable(f"repayment:{row['id']}", "cash", row["amount"], f"Cash repayment · {item['name']} · {row['paid_on']}", row["paid_on"])
    today = now()[:10]
    market_by_id = {row["id"]: dict(row) | {"received": 0, "void": void_lookup.get(("market-due", row["id"]))} for row in market}
    market_history = [dict(row) | {"void": void_lookup.get(("market-receipt", row["id"]))} for row in market_receipts]
    for row in market_history:
        item = market_by_id[row["receivable_id"]]
        if row["void"]:
            continue
        item["received"] += row["amount"]
        if row["method"] == "cash":
            receivable(f"market-receipt:{row['id']}", "cash", row["amount"], f"Cash received · {item['party']} · {row['paid_on']}", row["paid_on"])
    for item in market_by_id.values():
        item["balance"] = 0 if item["void"] else item["amount"] - item["received"]
        item["overdue"] = bool(item["balance"] > 0 and item["due_date"] and item["due_date"] < today)
        if item["overdue"]:
            issue(f"market-due:{item['id']}", "Overdue receivable",
                  f"{item['party']} · {item['reference']}: ₹{item['balance'] / 100:,.2f} due since {item['due_date']}.",
                  f"{item['balance']}:{item['due_date']}")
    for item in customers.values():
        item["balance"] = item["sales"] - item["repaid"]
        item["transactions"].sort(key=lambda entry: entry["date"])
        item["overdue"] = bool(item["balance"] > 0 and item["due_date"] and item["due_date"] < today)
        if item["overdue"]:
            issue("credit:" + item["customer_key"], "Overdue customer", f"{item['name']}: ₹{item['balance'] / 100:,.2f} due since {item['due_date']}.", f"{item['balance']}:{item['due_date']}")
    for row in tanks:
        if stock[row["fuel"]] > row["capacity"]:
            issue("capacity:" + row["fuel"], "Above tank capacity", f"{row['fuel']}: calculated stock exceeds configured capacity.", stock[row["fuel"]])
        if stock[row["fuel"]] <= row["low_level"]:
            issue("low:" + row["fuel"], "Low stock", f"{row['fuel']}: {stock[row['fuel']] / 1000:,.3f} L remaining.", stock[row["fuel"]])
    for item in settlements:
        if item["remaining"] > 0:
            label = {"hp_pay": "HP Pay", "dt_plus": "DT Plus", "upi": "UPI"}.get(item["method"], item["method"])
            issue(f"bank:{item['source']}:{item['method']}", "Cash awaiting deposit" if item["method"] == "cash" else "Pending bank settlement",
                  f"{item['label']}, {label}: ₹{item['remaining'] / 100:,.2f} outstanding.", item["remaining"])
    if unallocated:
        issue("unallocated-credit", "Unallocated customer credit", f"₹{unallocated / 100:,.2f} credit needs customer allocation.", unallocated)
    for row in corrections:
        if not row["resolved_at"]:
            if row["requester_role"] == "manager":
                issue(f"correction:{row['id']}", "Manager edit", f"Shift #{row['shift_id']} · {row['requester']}",
                      row["requested_at"], row["shift_id"])
            else:
                issue(f"correction:{row['id']}", "Correction request", f"Shift #{row['shift_id']}: {row['reason']}" + (" · Manager responded" if row["responded_at"] else " · Awaiting manager"), row["responded_at"] or row["requested_at"], row["shift_id"])
    acknowledged = {row["exception_key"]: dict(row) for row in acks}
    for item in exceptions:
        ack = acknowledged.get(item["key"])
        item["acknowledgement"] = ack if ack and ack["signature"] == item["signature"] else None
    return {"active": active, "active_shifts": active_shifts,
            "customers": sorted(customers.values(), key=lambda item: item["name"].casefold()),
            "unallocated_credit": unallocated, "unallocated_shifts": unallocated_shifts, "settlements": settlements, "bank_records": bank_history,
            "repayments": repayment_history, "tanks": {row["fuel"]: dict(row) for row in tanks},
            "stock": stock, "exceptions": exceptions, "corrections": [dict(row) for row in corrections],
            "market_receivables": list(market_by_id.values()), "market_receipts": market_history, "today": today}


def operations_state(db, sid):
    cancelled, shifts, tills, tanks, corrections, fuels, petrol, diesel = read_snapshot(db, [
        ("""SELECT s.id, s.business_date, s.opened_at, u.name AS manager, c.cancelled_at, c.reason,
                   json_extract(s.opening_json, '$.shift_slot') AS shift_slot, s.opening_json, d.data_json
            FROM shift_cancellations c JOIN shifts s ON s.id = c.shift_id JOIN users u ON u.id = c.cancelled_by
            LEFT JOIN manager_shift_drafts d ON d.shift_id = s.id AND d.station_id = s.station_id
            WHERE s.station_id = ? ORDER BY c.cancelled_at DESC, s.id DESC""", (sid,)),
        ("""SELECT s.*, u.name AS opener FROM uncancelled_shifts s JOIN users u ON u.id = s.opened_by
            WHERE s.station_id = ? AND s.submitted_at IS NULL ORDER BY s.id""", (sid,)),
        ("""SELECT t.shift_id, u.name AS manager, t.closed_at, f.manager_id IS NOT NULL AS finished FROM shift_tills t
            JOIN uncancelled_shifts s ON s.id = t.shift_id JOIN users u ON u.id = t.manager_id
            LEFT JOIN manager_shift_finishes f ON f.shift_id = t.shift_id AND f.manager_id = t.manager_id
                AND f.till_version = t.version
            WHERE s.station_id = ? AND s.submitted_at IS NULL ORDER BY t.manager_id""", (sid,)),
        ("SELECT * FROM tanks WHERE station_id = ?", (sid,)),
        corrections_query(sid),
        ("SELECT fuel, opening_stock FROM fuels WHERE station_id = ?", (sid,)),
        *(stock_query(sid, fuel) for fuel in FUELS),
    ])
    opening = {row["fuel"]: row["opening_stock"] for row in fuels}
    stock = {fuel: opening.get(fuel, 0) + rows[0]["delivery"] - rows[0]["sold"]
             for fuel, rows in zip(FUELS, (petrol, diesel))}
    by_shift = defaultdict(list)
    for till in tills:
        by_shift[till["shift_id"]].append({"manager": till["manager"], "closed": till["closed_at"] is not None,
                                         "finished": bool(till["finished"])})
    pending = [active_shift_summary(row) | {"till_status": by_shift[row["id"]]} for row in shifts]
    history = []
    for record in cancelled:
        item = dict(record)
        item["draft_entries"] = cancellation_entries(json.loads(item.pop("opening_json")),
                                                     json.loads(item.pop("data_json") or "{}"))
        history.append(item)
    return {"active": pending[0] if pending else None, "pending_shifts": pending, "cancelled_shifts": history,
            "tanks": {row["fuel"]: dict(row) for row in tanks}, "stock": stock,
            "corrections": list(map(dict, corrections))}


def owner_control_route(db, user, method, route, body):
    outgoing = outgoing_route(db, user, method, route, body, now=now, fail=fail, number=number, note=note)
    if outgoing is not None:
        return outgoing
    sid = user["station_id"]
    if method == "GET" and route == "/business":
        return business_state(db, sid)
    credit_match = re.fullmatch(r"/shift-credit(?:/([0-9]{1,18}))?", route)
    if method == "POST" and credit_match:
        return save_shift_credit(db, user, body, int(credit_match[1]) if credit_match[1] else None)
    void_match = re.fullmatch(r"/money-records/(repayment|bank|market-due|market-receipt)/([0-9]{1,18})/void", route)
    if method == "POST" and void_match:
        kind, record_id = void_match[1], int(void_match[2])
        reason = required_note(body.get("reason"), "the reason for voiding this record", 500)
        with transaction(db, immediate=True):
            state = business_state(db, sid, in_write=True)
            group = {"repayment": "repayments", "bank": "bank_records",
                     "market-due": "market_receivables", "market-receipt": "market_receipts"}[kind]
            target = next((row for row in state[group] if row["id"] == record_id), None)
            if not target:
                fail("Money record not found.", 404)
            if target["void"]:
                fail("This record is already void.", 409)
            if kind in ("repayment", "market-receipt") and any(row["source"] == f"{kind}:{record_id}" and not row["void"] for row in state["bank_records"]):
                fail("Void the linked cash deposit before voiding this payment.", 409)
            if kind == "market-due" and target["received"]:
                fail("Void the linked payments before voiding this receivable.", 409)
            db.execute("INSERT INTO record_voids VALUES (?, ?, ?, ?, ?, ?)", (sid, kind, record_id, reason, user["id"], now()))
        return {"ok": True}
    if method == "POST" and route in ("/receivables", "/receivables/payments"):
        amount = number(body.get("amount"), 2, "amount")
        if amount <= 0:
            fail("Amount must be greater than zero.")
        reference = required_note(body.get("reference"), "a reference", 150)
        message = note(body.get("note", ""), "a description", 500)
        created = now()
        with transaction(db, immediate=True):
            try:
                if route == "/receivables":
                    kind = body.get("kind")
                    if kind not in ("invoice", "supplier", "loan", "reimbursement", "opening", "other"):
                        fail("Choose a receivable type.")
                    party = required_note(body.get("party"), "the person or company that owes you", 150)
                    recorded = business_date(body.get("recorded_on"), "the date owed")
                    due = business_date(body["due_date"], "the due date") if body.get("due_date") else ""
                    if recorded > created[:10] or due and due < recorded:
                        fail("Enter a date owed up to today and a due date on or after it.")
                    existing = db.execute("""SELECT 1 FROM market_receivables r WHERE r.station_id = ?
                        AND r.party_key = ? AND r.reference_key = ? AND NOT EXISTS (
                            SELECT 1 FROM record_voids v WHERE v.station_id = r.station_id
                            AND v.record_type = 'market-due' AND v.record_id = r.id
                        )""", (sid, party.casefold(), reference.casefold())).fetchone()
                    if existing:
                        fail("This receivable reference has already been recorded for this party.", 409)
                    db.execute("""INSERT INTO market_receivables(station_id, kind, party, party_key, reference,
                        reference_key, amount, recorded_on, due_date, note, user_id, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (sid, kind, party, party.casefold(), reference, reference.casefold(), amount, recorded, due, message, user["id"], created))
                else:
                    ident = body.get("receivable_id")
                    if type(ident) is not int or not 0 < ident < 10**18:
                        fail("Choose a valid receivable.")
                    state = business_state(db, sid, in_write=True)
                    target = next((item for item in state["market_receivables"] if item["id"] == ident), None)
                    if target is None:
                        fail("Receivable not found.", 404)
                    if target["void"] or amount > target["balance"]:
                        fail("Payment exceeds the remaining balance.", 409)
                    if body.get("method") not in ("bank", "cash"):
                        fail("Choose cash or a confirmed bank receipt.")
                    paid_on = business_date(body.get("paid_on"), "the receipt date")
                    if not target["recorded_on"] <= paid_on <= created[:10]:
                        fail("Enter a receipt date between the date owed and today.")
                    if any(row["reference"].casefold() == reference.casefold() for row in state["repayments"]):
                        fail("This receipt reference has already been recorded.", 409)
                    db.execute("""INSERT INTO market_receipts(station_id, receivable_id, amount, method, paid_on,
                        reference, reference_key, note, user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (sid, ident, amount, body["method"], paid_on, reference, reference.casefold(), message, user["id"], created))
            except sqlite3.IntegrityError:
                fail("This reference has already been recorded.", 409)
        return {"ok": True}
    match = re.fullmatch(r"/managers/([0-9]{1,18})", route)
    if method == "POST" and match:
        manager_id = int(match[1])
        with transaction(db, immediate=True):
            target = db.execute("SELECT * FROM users WHERE id = ? AND station_id = ? AND role = 'manager'", (manager_id, sid)).fetchone()
            if not target:
                fail("Manager not found.", 404)
            action = body.get("action")
            if action in ("disable", "enable"):
                db.execute("INSERT INTO manager_controls(user_id, disabled) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET disabled = excluded.disabled", (manager_id, int(action == "disable")))
            elif action == "reset_password":
                password = body.get("password")
                if not valid_new_password(password):
                    fail("Use a password of 15–200 characters.")
                salt = secrets.token_hex(16)
                db.execute("UPDATE users SET salt = ?, password_hash = ? WHERE id = ?", (salt, password_hash(password, salt), manager_id))
            elif action == "edit":
                name = required_note(body.get("name"), "the manager's name", 80)
                phone = indian_mobile(body.get("phone"))
                if not phone:
                    fail("Enter a valid Indian mobile number.")
                if db.execute("SELECT 1 FROM users WHERE login_id = ? AND id <> ?", (phone, manager_id)).fetchone():
                    fail("That mobile number is already registered.", 409)
                db.execute("UPDATE users SET name = ?, login_id = ? WHERE id = ?", (name, phone, manager_id))
            elif action != "revoke_sessions":
                fail("Choose a valid manager action.")
            db.execute("DELETE FROM sessions WHERE user_id = ?", (manager_id,))
            audit_account(db, sid, user["id"], manager_id, action)
        return {"ok": True}
    if method == "POST" and route == "/tanks":
        fuel = body.get("fuel")
        if fuel not in FUELS:
            fail("Choose Petrol or Diesel.")
        capacity = number(body.get("capacity"), 3, "tank capacity")
        threshold = number(body.get("low_level"), 3, "low stock threshold")
        if not 0 < capacity or threshold >= capacity:
            fail("Capacity must be positive and the low stock threshold must be below capacity.")
        with transaction(db, immediate=True):
            db.execute("INSERT INTO tanks VALUES (?, ?, ?, ?) ON CONFLICT(station_id, fuel) DO UPDATE SET capacity = excluded.capacity, low_level = excluded.low_level", (sid, fuel, capacity, threshold))
        return {"ok": True}
    if method == "POST" and route in ("/customers", "/repayments", "/bank-records", "/exceptions/acknowledge", "/credit-allocations"):
        with transaction(db, immediate=True):
            state = business_state(db, sid, in_write=True)
            if route == "/credit-allocations":
                target = next((item for item in state["unallocated_shifts"] if item["shift_id"] == body.get("shift_id")), None)
                if not target:
                    fail("No unallocated credit found for this shift.", 404)
                amount = number(body.get("amount"), 2, "credit allocation")
                if not 0 < amount <= target["remaining"]:
                    fail("Allocate a positive amount within the unallocated balance.", 409)
                name = required_note(body.get("name"), "a customer name", 150)
                reference = required_note(body.get("reference"), "a unique allocation reference", 150)
                try:
                    db.execute("INSERT INTO credit_allocations(station_id, shift_id, name, amount, reference, user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (sid, target["shift_id"], name, amount, reference, user["id"], now()))
                except sqlite3.IntegrityError:
                    fail("This allocation reference has already been recorded.", 409)
            elif route == "/customers":
                name = required_note(body.get("name"), "a customer name", 150)
                due = business_date(body["due_date"]) if body.get("due_date") else ""
                db.execute("INSERT INTO customers VALUES (?, ?, ?, ?) ON CONFLICT(station_id, customer_key) DO UPDATE SET name = excluded.name, due_date = excluded.due_date", (sid, name.casefold(), name, due))
            elif route == "/exceptions/acknowledge":
                key = note(body.get("key"), "an exception", 250)
                issue = next((item for item in state["exceptions"] if item["key"] == key), None)
                if not issue:
                    fail("This exception is no longer active. Refresh the inbox.", 409)
                message = required_note(body.get("note"), "a follow-up note", 500)
                db.execute("INSERT INTO exception_acknowledgements VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(station_id, exception_key) DO UPDATE SET signature = excluded.signature, note = excluded.note, user_id = excluded.user_id, created_at = excluded.created_at", (sid, key, issue["signature"], message, user["id"], now()))
            else:
                amount = number(body.get("amount"), 2, "amount")
                if amount <= 0:
                    fail("Amount must be greater than zero.")
                reference = required_note(body.get("reference"), "a unique bank or receipt reference", 150)
                message = note(body.get("note", ""), "a note", 500)
                if route == "/repayments":
                    if any(row["reference"].casefold() == reference.casefold() for row in state["market_receipts"]):
                        fail("This receipt reference has already been recorded.", 409)
                    key = note(body.get("customer_key"), "a customer", 150)
                    customer = next((item for item in state["customers"] if item["customer_key"] == key), None)
                    if customer is None:
                        fail("Customer not found.", 404)
                    if amount > customer["balance"]:
                        fail("Repayment exceeds the customer's outstanding balance.", 409)
                    if body.get("method") not in ("cash", "bank"):
                        fail("Choose cash received or confirmed bank receipt.")
                    paid_on = business_date(body.get("paid_on"))
                    if paid_on > now()[:10]:
                        fail("A repayment cannot be recorded in the future.")
                    if not validate_fuel_payment(db, sid, state, key, paid_on, amount):
                        fail("This payment date would use fuel credit that was not yet available. Use the actual receipt date.", 409)
                    sql = "INSERT INTO repayments(station_id, customer_key, amount, method, paid_on, reference, note, user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    params = (sid, key, amount, body["method"], paid_on, reference, message, user["id"], now())
                else:
                    source = note(body.get("source"), "a payment source", 80)
                    method_name = body.get("method")
                    target = next((item for item in state["settlements"] if item["source"] == source and item["method"] == method_name), None)
                    if target is None:
                        fail("Payment source not found.", 404)
                    fees = number(body.get("fees", "0"), 2, "settlement fees")
                    if method_name == "cash" and fees:
                        fail("Cash deposits cannot include settlement fees.")
                    if amount + fees > target["remaining"]:
                        fail("Amount plus fees exceeds the unreconciled balance.", 409)
                    bank_date = business_date(body.get("bank_date"))
                    if bank_date > now()[:10]:
                        fail("A bank receipt cannot be recorded in the future.")
                    if bank_date < target["available_on"]:
                        fail("A bank receipt cannot predate the underlying shift or cash receipt.")
                    sql = "INSERT INTO bank_records(station_id, source, method, amount, fees, bank_date, reference, note, user_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    params = (sid, source, method_name, amount, fees, bank_date, reference, message, user["id"], now())
                try:
                    db.execute(sql, params)
                except sqlite3.IntegrityError:
                    fail("This reference has already been recorded. Refresh before trying again.", 409)
        return {"ok": True}
    match = re.fullmatch(r"/shifts/([0-9]{1,18})/(corrections|revise)", route)
    if method == "POST" and match:
        shift_id = int(match[1])
        if match[2] == "revise":
            return submit_shift(db, user, shift_id, body, revision=True)
        reason = required_note(body.get("reason"), "the correction or clarification needed", 500)
        with transaction(db, immediate=True):
            report(db, sid, shift_id)
            if db.execute("""SELECT 1 FROM corrections c JOIN users u ON u.id = c.requested_by
                          WHERE c.station_id = ? AND c.shift_id = ? AND u.role = 'owner'
                            AND c.resolved_at IS NULL""", (sid, shift_id)).fetchone():
                fail("An open correction request already exists for this shift.", 409)
            db.execute("INSERT INTO corrections(station_id, shift_id, requested_by, requested_at, reason) VALUES (?, ?, ?, ?, ?)", (sid, shift_id, user["id"], now(), reason))
        return {"ok": True}
    match = re.fullmatch(r"/corrections/([0-9]{1,18})/resolve", route)
    if method == "POST" and match:
        resolution = required_note(body.get("resolution"), "the resolution and any adjustment made", 1000)
        with transaction(db, immediate=True):
            row = db.execute("SELECT * FROM corrections WHERE id = ? AND station_id = ?", (int(match[1]), sid)).fetchone()
            if not row:
                fail("Correction request not found.", 404)
            if row["resolved_at"]:
                fail("This correction request is already closed.", 409)
            db.execute("UPDATE corrections SET resolved_at = ?, resolved_by = ?, resolution = ? WHERE id = ?", (now(), user["id"], resolution, row["id"]))
        return {"ok": True}
    return None


class Request:
    def __init__(self, environ, database, hosted, demo, public_url="https://petroleum-management.onrender.com", automation_env=None, assets=None, throttle=None, allowed_hosts=(), render_proxy=False, mfa=None):
        self.environ = environ
        self.database = database
        self.hosted = hosted
        self.demo = demo
        self.public_url = public_url
        self.automation_env = automation_env or {}
        self.assets = assets
        self.throttle = throttle
        self.allowed_hosts = allowed_hosts
        self.render_proxy = render_proxy
        self.mfa = mfa

    def payload(self, limit=JSON_BODY_LIMIT):
        if self.environ.get("CONTENT_TYPE", "").partition(";")[0].strip().lower() != "application/json":
            fail("Send a JSON request.", 415)
        try:
            size = int(self.environ.get("CONTENT_LENGTH") or "0")
            if not 0 < size <= limit:
                fail("Invalid request size.", 413)
            raw = self.environ["wsgi.input"].read(size)
            if len(raw) != size:
                fail("Incomplete request body.")
            return mapping(json.loads(raw, parse_float=Decimal, parse_constant=reject_json_constant,
                                      object_pairs_hook=reject_duplicate_keys), "request data")
        except (ValueError, UnicodeError, InvalidOperation, RecursionError):
            fail("Invalid JSON request.")

    def check_browser_origin(self):
        if self.environ.get("HTTP_SEC_FETCH_SITE") in ("cross-site", "same-site"):
            fail("Invalid request origin.", 403)
        origin = self.environ.get("HTTP_ORIGIN")
        scheme = "https" if self.hosted else self.environ["wsgi.url_scheme"]
        if origin and origin != f'{scheme}://{self.environ.get("HTTP_HOST")}':
            fail("Invalid request origin.", 403)
    def limit(self, group, key, maximum, seconds):
        if not self.throttle.take((group, key), maximum, seconds):
            fail("Too many requests. Try again later.", 429)

    def address(self):
        return client_address(self.environ, render_proxy=self.render_proxy)

    def token(self, role):
        jar = SimpleCookie()
        try:
            jar.load(self.environ.get("HTTP_COOKIE", ""))
        except CookieError:
            return ""
        cookie = jar.get(f"pm_{role}")
        return hashlib.sha256(cookie.value.encode()).hexdigest() if cookie and re.fullmatch(r"[A-Za-z0-9_-]{43}", cookie.value) else ""

    def session_cookie(self, role, token, age):
        secure = "; Secure" if self.hosted else ""
        return f"pm_{role}={token}; Path=/api/{role}; HttpOnly; SameSite=Strict; Max-Age={age}{secure}"

    def authenticated(self, db, role):
        user = db.execute("""SELECT u.id, u.role, u.name, u.station_id, s.name AS station, s.code AS station_code
                             FROM sessions t JOIN users u ON u.id = t.user_id
                             JOIN stations s ON s.id = u.station_id
                             WHERE t.token_hash = ? AND t.expiry > ?
                             AND NOT EXISTS (SELECT 1 FROM manager_controls mc WHERE mc.user_id = u.id AND mc.disabled = 1)""", (self.token(role), int(time.time()))).fetchone()
        if not user:
            fail("Sign in to continue.", 401)
        if user["role"] != role:
            fail("This account cannot access this app.", 403)
        return dict(user)

    def mfa_password(self, db, user, password):
        self.limit("mfa-password", user["id"], 10, 300)
        if not isinstance(password, str) or len(password) > 200 or not valid_unicode(password):
            fail("Enter your current password.")
        account = db.execute("SELECT salt, password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not account or not secrets.compare_digest(password_hash(password, account["salt"]), account["password_hash"]):
            fail("The current password is incorrect.", 422)
        self.throttle.clear(("mfa-password", user["id"]))
        return account["salt"]

    def api(self, method, path):
        match = re.fullmatch(r"/api/(manager|owner)(/.*)", path)
        if not match:
            fail("Page not found.", 404)
        role, route = match.groups()
        self.check_browser_origin()
        login = method == "POST" and route == "/login"
        if not login and not self.token(role):
            fail("Sign in to continue.", 401)
        data = None
        if method == "POST":
            closing_shift = ((role == "manager" and re.fullmatch(r"/shifts/[0-9]{1,18}/(submit|draft|tills)", route))
                             or (role == "owner" and re.fullmatch(r"/shifts/[0-9]{1,18}/(revise|submit)", route)))
            limit = 6 * 1024 * 1024 if route == "/automation/documents" else SHIFT_BODY_LIMIT if closing_shift or route.startswith("/automation/imports") else JSON_BODY_LIMIT
            if role == "manager" and route == "/bills":
                limit = BILL_BODY_LIMIT
            data = self.payload(limit)
        with closing(open_db(self.database)) as db:
            if login:
                identifier = note(data.get("identifier", data.get("email", "")), "a mobile number or email", 254).lower()
                login_id = indian_mobile(identifier) or identifier
                password = data.get("password", "")
                if not isinstance(password, str) or len(password) > 200 or not valid_unicode(password):
                    fail("Enter a password of up to 200 characters.")
                self.limit("login-source", self.address(), 30, 60)
                account_key = hashlib.sha256(login_id.encode()).hexdigest()
                self.limit("login-account", account_key, 10, 300)
                user = db.execute("""SELECT u.*, COALESCE(mc.disabled, 0) AS disabled
                                     FROM users u LEFT JOIN manager_controls mc ON mc.user_id = u.id
                                     WHERE login_id = ?""", (login_id,)).fetchone()
                digest = password_hash(password, user["salt"] if user else "0" * 32)
                matches = secrets.compare_digest(digest, user["password_hash"] if user else "0" * 64)
                if not user or user["disabled"] or not matches:
                    fail("Sign-in details are incorrect.", 401)
                if user["role"] != role:
                    fail("This account cannot sign in to this app.", 403)
                token = secrets.token_urlsafe(32)
                expiry = 12 * 60 * 60
                with transaction(db, immediate=True):
                    factor = self.mfa.factor(db, user["id"])
                    if factor:
                        self.mfa.require_cipher()
                        if not data.get("code"):
                            return {"mfa_required": True}, None
                        self.limit("mfa-code", user["id"], 10, 300)
                        recovered = self.mfa.consume(db, user["id"], factor, data["code"])
                        if recovered:
                            db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
                            audit_account(db, user["station_id"], user["id"], user["id"], "mfa_recovery")
                    db.execute("DELETE FROM sessions WHERE expiry <= ?", (int(time.time()),))
                    issued = db.execute("""INSERT INTO sessions(token_hash, user_id, expiry)
                        SELECT ?, id, ? FROM users WHERE id = ? AND salt = ? AND login_id = ?
                        AND NOT EXISTS (SELECT 1 FROM manager_controls WHERE user_id = users.id AND disabled = 1)
                        RETURNING token_hash""",
                        (hashlib.sha256(token.encode()).hexdigest(), int(time.time()) + expiry,
                         user["id"], user["salt"], login_id)).fetchone()
                    if not issued:
                        fail("Sign-in details changed. Please sign in again.", 401)
                    previous = self.token(role)
                    if previous:
                        db.execute("DELETE FROM sessions WHERE token_hash = ? AND user_id = ?", (previous, user["id"]))
                    db.execute("""DELETE FROM sessions WHERE user_id = ? AND token_hash IN
                                  (SELECT token_hash FROM sessions WHERE user_id = ?
                                   ORDER BY expiry DESC, CASE WHEN token_hash = ? THEN 0 ELSE 1 END, token_hash
                                   LIMIT -1 OFFSET ?)""",
                               (user["id"], user["id"], issued["token_hash"], MAX_SESSIONS_PER_USER))
                self.throttle.clear(("login-account", account_key))
                return {"ok": True}, self.session_cookie(role, token, expiry)
            user = self.authenticated(db, role)
            sid = user["station_id"]
            if method == "POST" and route == "/logout":
                with transaction(db, immediate=True):
                    db.execute("DELETE FROM sessions WHERE token_hash = ?", (self.token(role),))
                return {"ok": True}, self.session_cookie(role, "", 0)
            if route == "/mfa" or route.startswith("/mfa/"):
                if method == "POST" and route != "/mfa/setup":
                    self.limit("mfa-code", user["id"], 10, 300)
                result = self.mfa.manage(db, user, route, method, data, self.token(role),
                                         lambda password: self.mfa_password(db, user, password),
                                         lambda action: audit_account(db, sid, user["id"], user["id"], action))
                if method == "POST" and route in ("/mfa/enable", "/mfa/disable"):
                    return result, self.session_cookie(role, "", 0)
                return result, None
            if method == "GET" and route == "/session":
                result = user
            elif role == "manager" and route == "/shift":
                if method == "GET":
                    query = parse_qs(self.environ.get("QUERY_STRING", ""), keep_blank_values=True)
                    personal = query.get("mode") == ["personal"]
                    result = manager_state(db, sid, manager_id=user["id"] if personal else None) | {"session": user}
                    if personal and "history_date" in query and not result["active"]:
                        slot = query.get("shift_slot", [""])[0]
                        prepare_history_entry(db, user, result["setup"], query["history_date"][0],
                                              int(slot) if slot in ("1", "2", "3") else None)
                    if result["active"]:
                        selection = db.execute("SELECT nozzle_ids FROM manager_shift_nozzles WHERE shift_id = ? AND manager_id = ?",
                                               (result["active"]["id"], user["id"])).fetchone()
                        if selection:
                            result["active"]["my_nozzle_ids"] = json.loads(selection["nozzle_ids"])
                        if result["active"].get("per_till"):
                            till = db.execute("""SELECT t.data_json, f.manager_id IS NOT NULL AS finished
                                FROM shift_tills t LEFT JOIN manager_shift_finishes f
                                  ON f.shift_id = t.shift_id AND f.manager_id = t.manager_id AND f.till_version = t.version
                                WHERE t.shift_id = ? AND t.manager_id = ?""", (result["active"]["id"], user["id"])).fetchone()
                            if till:
                                result["active"]["my_till_opening_cash"] = json.loads(till["data_json"])["opening_cash"]
                                result["active"]["my_work_finished"] = bool(till["finished"])
                else:
                    result = start_shift(db, user, data)
            elif role == "manager" and method == "POST" and route == "/shift/opening-readings":
                result = save_manager_openings(db, user, data)
            elif role == "owner" and method == "GET" and route in ("/dashboard", "/daily-report"):
                day = parse_qs(self.environ.get("QUERY_STRING", "")).get("date", [now()[:10]])[0]
                try:
                    selected = date.fromisoformat(day).isoformat()
                except ValueError:
                    fail("Choose a valid business date.")
                view = owner_state if route == "/dashboard" else daily_owner_report
                result = view(db, sid, selected) | {"session": user}
            elif role == "owner" and route == "/managers":
                result = list_managers(db, sid) if method == "GET" else create_manager(db, user, data)
            elif role == "owner" and route == "/settings":
                if method == "GET":
                    fuels, nozzles, machines, latest, owner_openings, active, meter_closings = read_snapshot(db, [
                        *config_queries(sid),
                        (MACHINES_QUERY, (sid,)),
                        (LATEST_SHIFT_QUERY, (sid,)), (NOZZLE_OPENINGS_QUERY, (sid,)), (UNRECONCILED_SHIFTS_QUERY, (sid,)),
                        (METER_CLOSINGS_QUERY, (sid, sid)),
                    ])
                    setup = unpack_config(fuels, nozzles)
                    setup["machines"] = [dict(row) for row in machines]
                    closings = {row["nozzle_id"]: row["reading"] for row in meter_closings}
                    presets = {row["id"]: row["reading"] for row in owner_openings}
                    running = {n["id"]: n["opening"] for row in active for n in open_shift_public(row)["nozzles"]}
                    for nozzle in setup["nozzles"]:
                        ident = nozzle["id"]
                        nozzle.update(opening=running.get(ident, closings.get(ident, presets.get(ident))),
                                      opening_locked=(running[ident] is not None if ident in running else ident in closings),
                                      opening_label=("current opening" if ident in running else
                                                     "last closing" if ident in closings else "first opening"))
                    result = {"setup": setup, "can_edit_opening_stock": not latest, "shift_open": bool(active)}
                else:
                    result = save_config(db, sid, data)
            else:
                result = self.shift_route(db, user, role, method, route, data)
            return result, None

    def automation_helpers(self):
        return dict(now=now, fail=fail, number=number, note=note, business_state=business_state, daily_report=daily_owner_report, business_queries=business_queries, env=self.automation_env, database=self.database)

    def shift_route(self, db, user, role, method, route, data):
        if route == "/bills" or route.startswith("/bills/"):
            if method == "POST" and route == "/bills":
                self.limit("send-bills", user["id"], 30, 60)
            bills = station_bills_route(db, user, method, route, data,
                                       parse_qs(self.environ.get("QUERY_STRING", "")),
                                       now=now, fail=fail, required_note=required_note)
            if bills is not None:
                return bills
        items = station_items_route(db, user, method, route, data, now=now, fail=fail,
                                    required_note=required_note, business_date=business_date)
        if items is not None:
            return items
        if route == "/automation" or route.startswith("/automation/"):
            try:
                return Automation(db, user, **self.automation_helpers()).route(method, route, data, parse_qs(self.environ.get("QUERY_STRING", "")))
            except sqlite3.IntegrityError:
                fail("This salary, bill or bank reference already exists. Review the original record.", 409)
        if role == "manager":
            if route == "/daily-opening-stock" and method in ("GET", "POST"):
                day = (parse_qs(self.environ.get("QUERY_STRING", "")).get("date", [now()[:10]])[0]
                       if method == "GET" else data.get("date"))
                return manager_daily_stock(db, user, business_date(day), data if method == "POST" else None)
            if method == "GET" and route == "/past-shifts":
                query = parse_qs(self.environ.get("QUERY_STRING", ""), keep_blank_values=True)
                day = business_date(query.get("date", [now()[:10]])[0])
                if query.get("status") == ["1"]:
                    return manager_shift_history(db, user, day, include_setup=query.get("setup") == ["1"])
                # Older installed clients treat every returned record as editable.
                return manager_past_shifts(db, user, day)
            past = re.fullmatch(r"/past-shifts/([0-9]{1,18})", route)
            if past and method in ("GET", "POST"):
                return manager_past_shift(db, user, method, int(past[1]), data)
            status = re.fullmatch(r"/shifts/([0-9]{1,18})/status", route)
            if status and method == "GET":
                shift = db.execute("""SELECT s.submitted_at, f.manager_id IS NOT NULL AS finished,
                        EXISTS(SELECT 1 FROM shift_cancellations c WHERE c.shift_id = s.id) AS cancelled
                    FROM shifts s LEFT JOIN shift_tills t ON t.shift_id = s.id AND t.manager_id = ?
                    LEFT JOIN manager_shift_finishes f ON f.shift_id = s.id AND f.manager_id = t.manager_id
                        AND f.till_version = t.version
                    WHERE s.id = ? AND s.station_id = ?
                      AND (json_extract(s.opening_json, '$.independent') IS NULL
                           OR json_extract(s.opening_json, '$.manager_id') = ?)""",
                                   (user["id"], int(status[1]), user["station_id"], user["id"])).fetchone()
                if shift is None:
                    fail("Shift not found.", 404)
                return {"submitted": shift["submitted_at"] is not None, "finished": bool(shift["finished"]),
                        "cancelled": bool(shift["cancelled"])}
            cancel = re.fullmatch(r"/shifts/([0-9]{1,18})/cancel", route)
            if cancel and method == "POST":
                return cancel_personal_shift(db, user, int(cancel[1]), data)
            finish = re.fullmatch(r"/shifts/([0-9]{1,18})/finish-work", route)
            if finish and method == "POST":
                return manager_finish_shift(db, user, int(finish[1]), data)
            joining = re.fullmatch(r"/shifts/([0-9]{1,18})/join", route)
            if joining and method == "POST":
                return join_shift(db, user, int(joining[1]), data)
            selection = re.fullmatch(r"/shifts/([0-9]{1,18})/my-nozzles", route)
            if selection and method == "POST":
                return save_manager_shift_nozzles(db, user, int(selection[1]), data)
            openings = re.fullmatch(r"/shifts/([0-9]{1,18})/opening-readings", route)
            if openings:
                return active_opening_readings(db, user, method, int(openings[1]), data)
            tills = re.fullmatch(r"/shifts/([0-9]{1,18})/tills", route)
            if tills:
                return till_route(db, user, method, int(tills[1]), data, fail=fail, number=number,
                                  note=note, mapping=mapping, entries_parser=shift_entries, now=now)
            draft = draft_route(db, user, method, route, data, fail=fail, note=note, now=now)
            if draft is not None:
                return draft
        if role == "owner":
            closing = re.fullmatch(r"/shifts/([0-9]{1,18})/close-from-draft", route)
            if closing and method == "POST":
                return submit_shift(db, user, int(closing[1]), data, from_draft=True)
            meters = re.fullmatch(r"/shifts/([0-9]{1,18})/meters", route)
            if meters:
                return shift_meter_readings(db, user, method, int(meters[1]), data)
            if method == "GET" and route == "/account-audit":
                rows, = read_snapshot(db, [("""
                    SELECT a.action, a.created_at, actor.name AS actor, target.name AS target
                    FROM account_audit a JOIN users actor ON actor.id = a.actor_id
                    JOIN users target ON target.id = a.target_id
                    WHERE a.station_id = ? ORDER BY a.id DESC LIMIT 100
                """, (user["station_id"],))])
                return list(map(dict, rows))
            if method == "GET" and route == "/business/operations":
                return operations_state(db, user["station_id"])
            if method == "GET" and route == "/business/exceptions":
                state = business_state(db, user["station_id"])
                return {key: state[key] for key in ("active", "active_shifts", "exceptions")}
            if method == "GET" and route == "/business/banking":
                state = business_state(db, user["station_id"])
                return {key: state[key] for key in ("settlements", "bank_records", "today")}
            if method == "GET" and route == "/business/ledger":
                sid = user["station_id"]
                today = now()[:10]
                raw_date = parse_qs(self.environ.get("QUERY_STRING", ""), keep_blank_values=True).get("as_of", [today])[0]
                cutoff = business_date(raw_date, "the statement date")
                if cutoff > today:
                    fail("Choose a statement date up to today.")
                ledger = Ledger(db, user, now, fail, number, note)
                incoming_queries = business_queries(sid)
                outgoing_queries = ledger.state_queries()
                snapshot = read_snapshot(db, [*incoming_queries, *outgoing_queries, *financial_queries(sid)[1:], contact_query(sid)])
                split = len(incoming_queries)
                end = split + len(outgoing_queries)
                incoming = business_state(db, sid, results=snapshot[:split])
                outgoing = ledger.state(rows=snapshot[split:end])
                shifts = [row for row in snapshot[0] if row["submitted_at"]]
                keys = ("active", "customers", "repayments", "market_receivables", "market_receipts", "unallocated_credit", "unallocated_shifts", "today")
                return {key: incoming[key] for key in keys} | {
                    "contacts": list(map(dict, snapshot[-1])),
                    "bills": outgoing["bills"],
                    "bill_payments": [entry for entry in outgoing["entries"] if entry["kind"] == "bill"],
                    "staff": outgoing["staff"],
                    "salaries": outgoing["salaries"],
                    "staff_entries": [entry for entry in outgoing["entries"] if entry["kind"] != "bill"],
                    "financial": ledger_report(incoming, outgoing, [shifts, *snapshot[end:-1]], cutoff),
                }
            if method == "POST" and route in ("/ledger/journals", "/ledger/journals/reverse"):
                return journal_route(db, user, route, data, now=now, fail=fail, business_date=business_date,
                                     number=number, required_note=required_note)
            if method == "GET" and route == "/business/money":
                sid = user["station_id"]
                *rows, pending = read_snapshot(db, [*business_queries(sid), pending_credit_query(sid)])
                state = business_state(db, sid, results=rows)
                keys = ("active", "active_shifts", "customers", "unallocated_credit", "unallocated_shifts", "settlements", "bank_records", "repayments",
                        "market_receivables", "market_receipts", "today")
                return {key: state[key] for key in keys} | {"pending_credits": list(map(dict, pending))}
            contacts = contacts_route(db, user["station_id"], method, route, data, fail=fail, required_note=required_note)
            if contacts is not None:
                return contacts
            control = owner_control_route(db, user, method, route, data)
            if control is not None:
                return control
        if role == "manager" and route == "/corrections" and method == "GET":
            return correction_list(db, user["station_id"], requester_role="owner")
        response = re.fullmatch(r"/corrections/([0-9]{1,18})/respond", route)
        if role == "manager" and method == "POST" and response:
            return respond_correction(db, user, int(response[1]), data)

        match = re.fullmatch(r"/shifts/([0-9]{1,18})(/submit|/review)?", route)
        if match:
            shift_id, action = int(match[1]), match[2]
            if role in ("manager", "owner") and method == "POST" and action == "/submit":
                return submit_shift(db, user, shift_id, data)
            if role == "owner" and method == "GET" and action is None:
                return report(db, user["station_id"], shift_id)
            if role == "owner" and method == "POST" and action == "/review":
                return review_shift(db, user, shift_id, data)
        fail("Page not found.", 404)

    def install_branding(self, body, role):
        title, color = INSTALL_APPS[role]
        return (body.replace(b"__INSTALL_TITLE__", title.encode())
                .replace(b"__INSTALL_COLOR__", color.encode())
                .replace(b"__INSTALL_ICON__", f"/icons/{role}-192.png".encode()))

    def dispatch(self):
        method = self.environ["REQUEST_METHOD"]
        path = self.environ["PATH_INFO"]
        json_type = "application/json; charset=utf-8"
        try:
            if path != "/healthz" and self.allowed_hosts and self.environ.get("HTTP_HOST", "").lower() not in self.allowed_hosts:
                fail("Invalid request host.", 400)
            feed = re.fullmatch(r"/api/feeds/([a-f0-9]{32})", path)
            if feed and method == "POST":
                self.check_browser_origin()
                authorization = self.environ.get("HTTP_AUTHORIZATION", "")
                if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", authorization):
                    fail("Invalid connection credentials.", 401)
                self.limit("feed-source", self.address(), 120, 60)
                with closing(open_db(self.database)) as db:
                    result = accept_feed(db, feed[1], authorization, lambda: self.payload(SHIFT_BODY_LIMIT),
                                         lambda: self.limit("feed", feed[1], 60, 60), **self.automation_helpers())
                return 200, json.dumps(result).encode(), json_type, None
            if path.startswith("/api/") and method in ("GET", "POST"):
                result, cookie = self.api(method, path)
                if isinstance(result, BillFile):
                    return 200, result.content, result.mime, None
                return 200, json.dumps(result).encode(), json_type, cookie
            if method not in ("GET", "HEAD") or (method == "HEAD" and path.startswith("/api/")):
                fail("Page not found.", 404)
            if path == "/healthz":
                return 200, b'{"ok":true}', json_type, None
            if path == "/offline.html":
                requested_role = parse_qs(self.environ.get("QUERY_STRING", "")).get("app", ["owner"])[0]
                role = requested_role if requested_role in INSTALL_APPS else "owner"
                language = b'<script src="/manager-language.js" defer></script>' if role == "manager" else b""
                body = self.install_branding(self.assets[path][0], role).replace(b"__OFFLINE_LANGUAGE__", language)
                return 200, body, "text/html; charset=utf-8", None
            if path in STATIC_FILES:
                body = self.assets[path][0]
                content_type = STATIC_FILES[path]
                if content_type.startswith("text/"):
                    content_type += "; charset=utf-8"
                return 200, body, content_type, None
            if path in ("/", "/manager", "/owner"):
                body = self.install_branding(self.assets["index"][0], "manager" if path == "/manager" else "owner")
                titles = {
                    "/": ("Tuljai Realtors & Petroleum", "Petrol and Diesel station management for Tuljai Realtors & Petroleum."),
                    "/owner": ("Tuljai Petroleum | Owner App", "View daily fuel sales, payments, stock and shift reports."),
                    "/manager": ("Tuljai Petroleum | Station Manager App", "Manage shift readings, fuel deliveries, collections and cash reconciliation."),
                }
                title, description = titles[path]
                preview = self.public_url + "/tuljai-logo.jpg?v=" + self.assets["/tuljai-logo.jpg"][1]
                metadata = {
                    "__PAGE_TITLE__": title, "__PAGE_DESCRIPTION__": description,
                    "__PAGE_URL__": self.public_url + path, "__PREVIEW_IMAGE__": preview,
                }
                for placeholder, value in metadata.items():
                    body = body.replace(placeholder.encode(), escape(value, quote=True).encode())
                if path == "/manager":
                    body = body.replace(b'"/owner.webmanifest"', b'"/manager.webmanifest"')
                if not self.demo:
                    body = body.replace(b'<meta name="demo-mode" content="true">', b'')
                for asset in STATIC_FILES:
                    version = self.assets[asset][1]
                    body = body.replace(f'"{asset}"'.encode(), f'"{asset}?v={version}"'.encode())
                return 200, body, "text/html; charset=utf-8", None
            fail("Page not found.", 404)
        except RequestError as error:
            return error.status, json.dumps({"error": str(error)}).encode(), json_type, None
        except sqlite3.OperationalError as error:
            logging.warning("Database request failed for %s %s: %s", method, path, error)
            return 503, b'{"error":"Database temporarily unavailable. Please try again."}', json_type, None
        except Exception:
            logging.exception("Request failed for %s %s", method, path)
            return 500, b'{"error":"The service could not complete this request. Please try again."}', json_type, None


def create_app(database=None, env=None):
    env = os.environ if env is None else env
    hosted = env.get("PETROLEUM_HOSTED") == "1" or env.get("RENDER") == "true"
    turso = TursoDatabase.from_env(env, required=hosted)
    demo = turso is None
    database = turso or Path(database or env.get("PETROLEUM_DB") or ROOT / "data" / "petroleum.sqlite3")
    initialize(database, demo, env)
    public_url = env.get("PUBLIC_APP_URL") or env.get("RENDER_EXTERNAL_URL") or "https://petroleum-management.onrender.com"
    public_url = public_url.rstrip("/")
    parsed = urlsplit(public_url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment or parsed.path):
        raise RuntimeError("PUBLIC_APP_URL must be the public app origin, such as https://your-app.onrender.com.")

    configured_origins = (env.get("PUBLIC_APP_URL"), env.get("RENDER_EXTERNAL_URL"))
    allowed_hosts = {urlsplit(origin).netloc.lower() for origin in configured_origins if origin} if hosted else set()
    if hosted and parsed.scheme != "https":
        raise RuntimeError("Hosted deployments require an HTTPS public app URL.")
    throttle = Throttle()
    mfa = MFA(mfa_cipher(env.get("MFA_ENCRYPTION_KEY")), fail)
    automation_env = {key: env[key] for key in ("OPENAI_API_KEY", "AUTOMATION_OCR_MODEL") if env.get(key)}
    automation_env["whatsapp"] = {env.get("WHATSAPP_STATION_ID"): list(whatsapp.settings(env)[0])}
    assets = {}
    for key, filename in [(key, key.lstrip("/")) for key in STATIC_FILES] + [("index", "index.html")]:
        data = (ROOT / "static" / filename).read_bytes()
        compressed = gzip.compress(data, compresslevel=5, mtime=0) if len(data) >= 1024 and (key == "index" or STATIC_FILES[key].startswith("text/")) else None
        assets[key] = (data, asset_version(data), compressed)

    def application(environ, start_response):
        request = Request(environ, database, hosted, demo, public_url, automation_env, assets,
                          throttle=throttle, allowed_hosts=allowed_hosts, render_proxy=env.get("RENDER") == "true", mfa=mfa)
        status, body, content_type, cookie = request.dispatch()
        path = environ["PATH_INFO"]
        cache_control = "no-store"
        if (status == 200 and path in STATIC_FILES and path != "/sw.js"
                and environ.get("QUERY_STRING", "") == "v=" + assets[path][1]):
            cache_control = "public, max-age=31536000, immutable"
        encoding = None
        compressible = status == 200 and environ["REQUEST_METHOD"] in ("GET", "HEAD") and (content_type.startswith("text/") or content_type.startswith("application/json"))
        if compressible and len(body) >= 1024:
            requested = {}
            for entry in environ.get("HTTP_ACCEPT_ENCODING", "").lower().split(","):
                name, _, params = entry.strip().partition(";")
                try:
                    requested[name] = float(params.strip().removeprefix("q=")) if params else 1
                except ValueError:
                    requested[name] = 0
            if requested.get("gzip", requested.get("*", 0)) > 0:
                compressed = assets.get(path, (None, None, None))[2] or gzip.compress(body, compresslevel=3, mtime=0)
                if len(compressed) < len(body):
                    body, encoding = compressed, "gzip"
        headers = [
            ("Content-Type", content_type),
            ("Content-Length", str(len(body))),
            ("Cache-Control", cache_control),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
            ("Referrer-Policy", "same-origin"),
            ("X-Frame-Options", "DENY"),
            ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"),
            ("Cross-Origin-Resource-Policy", "same-origin"),
        ]
        if status == 200 and content_type in BILL_EXTENSIONS and path.startswith("/api/"):
            bill = BILL_FILE_ROUTE.fullmatch("/" + path.split("/", 3)[-1])
            if bill:
                headers.append(("Content-Disposition", f'inline; filename="bill-{bill[1]}.{BILL_EXTENSIONS[content_type]}"'))
        if hosted:
            headers.append(("Strict-Transport-Security", "max-age=31536000"))
        if status == 429:
            headers.append(("Retry-After", "300" if path.endswith("/login") else "60"))
        if compressible:
            headers.append(("Vary", "Accept-Encoding"))
        if encoding:
            headers.append(("Content-Encoding", encoding))
        if cookie:
            headers.append(("Set-Cookie", cookie))
        start_response(f"{status} {HTTPStatus(status).phrase}", headers)
        return [b"" if environ["REQUEST_METHOD"] == "HEAD" else body]

    return application


class LocalServer(ThreadingMixIn, WSGIServer):
    # Browsers open a burst of connections for scripts, styles and font subsets.
    request_queue_size = 128
    daemon_threads = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("setup-owner", "reset-owner"),
                        help="Create or reset the owner directly in Turso.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    if args.command:
        env = os.environ.copy()
        try:
            if not env.get("TURSO_DATABASE_URL"):
                env["TURSO_DATABASE_URL"] = input("Turso database URL: ")
            if not env.get("TURSO_AUTH_TOKEN"):
                env["TURSO_AUTH_TOKEN"] = getpass("Turso database token: ")
            database = TursoDatabase.from_env(env, required=True)
            phone = input("Owner mobile number: ")
            password = getpass("Owner password: ")
            if password != getpass("Confirm owner password: "):
                raise RuntimeError("The passwords do not match.")
            if args.command == "reset-owner":
                reset_owner(database, phone, password)
            else:
                setup_owner(database, env, phone, password)
        except (RuntimeError, sqlite3.Error) as error:
            parser.exit(1, f"{error}\n")
        except (EOFError, KeyboardInterrupt):
            parser.exit(1, "Owner setup cancelled.\n")
        message = "Owner sign-in reset" if args.command == "reset-owner" else "Owner account created"
        print(f"{message}. Sign in at /owner.")
        return
    with make_server("127.0.0.1", args.port, create_app(args.db), server_class=LocalServer) as server:
        print(f"Petroleum Management listening at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

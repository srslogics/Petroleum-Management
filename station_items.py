"""Owner-managed station items and reminders shared with station managers."""

import re
from datetime import date, timedelta

from database import transaction


ITEM_SCHEMA = """
CREATE TABLE IF NOT EXISTS station_items (
    id INTEGER PRIMARY KEY,
    station_id INTEGER NOT NULL REFERENCES stations(id),
    name TEXT NOT NULL,
    expires_on TEXT NOT NULL DEFAULT '',
    maintenance_due_on TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    archived_at TEXT,
    CHECK(expires_on <> '' OR maintenance_due_on <> '')
);
CREATE INDEX IF NOT EXISTS active_items_by_station ON station_items(station_id, name COLLATE NOCASE, id)
    WHERE archived_at IS NULL;
"""

REMINDER_DAYS = 7
DATE_FIELDS = ("expires_on", "maintenance_due_on")
ITEM_COLUMNS = "id, name, expires_on, maintenance_due_on, version"


def item_status(due_on, today, through):
    if not due_on or due_on > through:
        return None
    if due_on < today:
        return "overdue"
    return "today" if due_on == today else "upcoming"


def item_alerts(db, sid, today, through):
    rows = db.execute("""SELECT id, name, expires_on, maintenance_due_on FROM station_items
        WHERE station_id = ? AND archived_at IS NULL
        AND ((expires_on <> '' AND expires_on <= ?) OR (maintenance_due_on <> '' AND maintenance_due_on <= ?))""",
        (sid, through, through))
    alerts = []
    for row in rows:
        for field in DATE_FIELDS:
            due_on = row[field]
            if status := item_status(due_on, today, through):
                alerts.append({"item_id": row["id"], "name": row["name"], "kind": field,
                               "due_on": due_on, "status": status})
    return sorted(alerts, key=lambda alert: (alert["due_on"], alert["name"].casefold(), alert["item_id"]))


def station_items_route(db, user, method, route, body, *, now, fail, required_note, business_date):
    sid = user["station_id"]
    if route != "/notifications" and route != "/items" and not route.startswith("/items/"):
        return None
    stamp = now()
    today = stamp[:10]
    through = (date.fromisoformat(today) + timedelta(days=REMINDER_DAYS)).isoformat()
    if route == "/notifications" and method == "GET":
        return {"alerts": item_alerts(db, sid, today, through)}
    if route == "/notifications":
        return None
    if user["role"] != "owner":
        fail("Only the owner can manage station items.", 403)
    if route == "/items" and method == "GET":
        rows = db.execute(f"""SELECT {ITEM_COLUMNS} FROM station_items
            WHERE station_id = ? AND archived_at IS NULL ORDER BY name COLLATE NOCASE, id""", (sid,))
        return {"items": list(map(dict, rows)), "today": today, "remind_through": through,
                "reminder_days": REMINDER_DAYS}

    match = re.fullmatch(r"/items/([0-9]{1,18})(/archive)?", route)
    if method != "POST" or (route != "/items" and not match):
        return None
    if match and match[2]:
        return change_item(db, sid, int(match[1]), body.get("version"), fail, archived_at=stamp)

    name = required_note(body.get("name"), "an item name", 120)
    expiry = body.get("expires_on", "")
    maintenance = body.get("maintenance_due_on", "")
    expiry = business_date(expiry, "the expiry date") if expiry != "" else ""
    maintenance = business_date(maintenance, "the maintenance due date") if maintenance != "" else ""
    if not expiry and not maintenance:
        fail("Enter an expiry date, a maintenance due date, or both.")
    if match:
        return change_item(db, sid, int(match[1]), body.get("version"), fail, details=(name, expiry, maintenance))
    with transaction(db, immediate=True):
        item = db.execute(f"""INSERT INTO station_items(station_id, name, expires_on, maintenance_due_on)
            VALUES (?, ?, ?, ?) RETURNING {ITEM_COLUMNS}""", (sid, name, expiry, maintenance)).fetchone()
    return {"item": dict(item)}


def change_item(db, sid, item_id, version, fail, *, details=None, archived_at=None):
    if type(version) is not int or not 1 <= version < 10**18:
        fail("Reopen the item before saving changes.")
    with transaction(db, immediate=True):
        current = db.execute("""SELECT version FROM station_items
            WHERE station_id = ? AND id = ? AND archived_at IS NULL""", (sid, item_id)).fetchone()
        if not current:
            fail("This item is no longer in the active list.", 404)
        if current["version"] != version:
            fail("This item has changed. Close this form and reopen Station items.", 409)
        if archived_at:
            db.execute("UPDATE station_items SET archived_at = ? WHERE station_id = ? AND id = ?",
                       (archived_at, sid, item_id))
            return {"archived_id": item_id}
        item = db.execute(f"""UPDATE station_items
            SET name = ?, expires_on = ?, maintenance_due_on = ?, version = version + 1
            WHERE station_id = ? AND id = ? RETURNING {ITEM_COLUMNS}""", (*details, sid, item_id)).fetchone()
    return {"item": dict(item)}

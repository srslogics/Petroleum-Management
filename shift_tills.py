"""Independent cash drawers within a station shift."""

import hashlib
import json

from database import transaction

TILL_SCHEMA = """
CREATE TABLE IF NOT EXISTS shift_tills (
    shift_id INTEGER NOT NULL REFERENCES shifts(id),
    manager_id INTEGER NOT NULL REFERENCES users(id),
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    data_json TEXT NOT NULL,
    PRIMARY KEY(shift_id, manager_id)
);
"""


def add_till(db, shift_id, manager_id, opening, timestamp):
    data = {"opening_cash": opening, "cash": 0, "expenses": 0, "counted": None,
            "expense_note": "", "entries": {"payments": [], "expenses": []}}
    db.execute("""INSERT INTO shift_tills (shift_id, manager_id, opened_at, data_json)
                  VALUES (?, ?, ?, ?) ON CONFLICT(shift_id, manager_id) DO NOTHING""",
               (shift_id, manager_id, timestamp, json.dumps(data)))


TILL_DATA_FIELDS = ("opening_cash", "cash", "expenses", "counted", "expense_note", "entries")


def save_till(db, shift_id, manager_id, data, *, closed_at=None):
    values = {key: data[key] for key in TILL_DATA_FIELDS}
    if data.get("cash_from_count"):
        values["cash_from_count"] = True
    db.execute("""UPDATE shift_tills SET data_json = ?, closed_at = ?, version = version + 1
                  WHERE shift_id = ? AND manager_id = ?""", (json.dumps(values), closed_at, shift_id, manager_id))


def with_cash_difference(till):
    if till.get("cash_from_count"):
        return dict(till, expected=None, cash_difference=None)
    expected = till["opening_cash"] + till["cash"] - till["expenses"]
    counted = till["counted"]
    return {**till, "expected": expected, "cash_difference": counted - expected if counted is not None else None}


def load_tills(db, shift_id):
    rows = db.execute("""SELECT t.*, u.name AS manager FROM shift_tills t JOIN users u ON u.id = t.manager_id
                        WHERE t.shift_id = ? ORDER BY t.manager_id""", (shift_id,))
    return [with_cash_difference(json.loads(row["data_json"]) | {
        key: row[key] for key in ("manager_id", "manager", "opened_at", "closed_at", "version")
    }) for row in rows]


def till_revision(tills):
    versions = [(till["manager_id"], till["version"]) for till in tills]
    return hashlib.sha256(json.dumps(versions).encode()).hexdigest()


def till_state(tills, manager_id):
    totals = {key: sum(till[key] for till in tills) for key in ("opening_cash", "cash", "expenses")}
    for key in ("counted", "expected", "cash_difference"):
        totals[key] = None if any(till[key] is None for till in tills) else sum(till[key] for till in tills)
    open_managers = [till["manager"] for till in tills if till["closed_at"] is None]
    return {
        "mine": next((till for till in tills if till["manager_id"] == manager_id), None),
        "open_count": len(open_managers),
        "open_managers": open_managers,
        "count": len(tills),
        "totals": totals,
        "revision": till_revision(tills),
    }


def till_route(db, user, method, shift_id, body, *, fail, number, note, mapping, entries_parser, now):
    manager_id = user["id"]
    with transaction(db, immediate=method == "POST"):
        shift = db.execute("SELECT opening_json, submitted_at FROM uncancelled_shifts WHERE id = ? AND station_id = ?",
                           (shift_id, user["station_id"])).fetchone()
        if not shift:
            fail("Shift not found.", 404)
        if shift["submitted_at"]:
            fail("This shift has already been submitted.", 409)
        opening = json.loads(shift["opening_json"])
        if opening.get("independent") and opening["manager_id"] != manager_id:
            fail("Shift not found.", 404)
        if method == "POST" and db.execute("""SELECT 1 FROM manager_shift_finishes f
                WHERE f.shift_id = ? AND f.manager_id = ?
                  AND (? OR EXISTS (SELECT 1 FROM manager_meter_handoffs h WHERE h.shift_id = f.shift_id))""",
                (shift_id, manager_id, bool(opening.get("independent")))).fetchone():
            fail("This shift has been handed over for reconciliation.", 409)
        if not opening.get("per_till"):
            fail("This shift uses a single cash count. Individual tills start with the next shift.", 409)
        tills = load_tills(db, shift_id)
        if method == "GET":
            return till_state(tills, manager_id)
        action = body.get("action")
        mine = next((till for till in tills if till["manager_id"] == manager_id), None)
        if action == "open":
            opening = number(body.get("opening_cash"), 2, "opening cash")
            if mine and mine["opening_cash"] != opening:
                fail("You already have a till for this shift. Open My till to see it.", 409)
            add_till(db, shift_id, manager_id, opening, now())
        elif action in ("save", "close", "reopen"):
            if not mine or type(body.get("version")) is not int or body["version"] != mine["version"]:
                fail("Your till has changed. Reopen My till to load the latest figures.", 409)
            if action == "reopen":
                db.execute("""UPDATE shift_tills SET closed_at = NULL, version = version + 1
                              WHERE shift_id = ? AND manager_id = ?""", (shift_id, manager_id))
            else:
                if mine["closed_at"]:
                    fail("Reopen your till before editing it.", 409)
                mapping(body.get("entries", {}), "till entries", ("payments", "expenses"))
                entries = entries_parser(body)
                del entries["deliveries"]
                if any(entry["method"] != "cash" or entry["party"] for entry in entries["payments"]):
                    fail("Use cash batches for this till. Enter UPI and card in the shared shift.")
                counted = number(body.get("counted"), 2, "closing cash count", optional=action == "save")
                use_count = body.get("cash_from_count") is True or mine.get("cash_from_count", False)
                data = {
                    "opening_cash": number(body.get("opening_cash"), 2, "opening cash"),
                    "cash": sum(row["amount"] for row in entries["payments"]) if entries["payments"] else
                            number(body.get("cash"), 2, "cash collected", optional=True) or 0,
                    "expenses": sum(row["amount"] for row in entries["expenses"]) if entries["expenses"] else
                                number(body.get("expenses"), 2, "till expenses", optional=True) or 0,
                    "counted": counted,
                    "expense_note": note(body.get("expense_note", ""), "an expense note", 250),
                    "entries": entries,
                }
                if use_count:
                    data.update(cash=mine["cash"] if counted is None else counted, cash_from_count=True)
                    entries["payments"] = mine["entries"]["payments"]
                save_till(db, shift_id, manager_id, data, closed_at=now() if action == "close" else None)
        else:
            fail("Choose whether to open, save, close or reopen your till.")
        return till_state(load_tills(db, shift_id), manager_id)


def report_tills(db, shift_id, body, original, fail, number, mapping):
    """Return the closed cash figures while the caller holds the shift write lock."""
    if original is None:
        tills = load_tills(db, shift_id)
        if not tills or any(till["closed_at"] is None for till in tills):
            fail("Close every open till before submitting the shift.", 409)
        if body.get("till_revision") != till_revision(tills):
            fail("Till figures changed. Review the shift again before submitting.", 409)
        return tills
    tills = original.get("tills", [])
    corrections = mapping(body.get("till_corrections", {}), "till corrections",
                          (str(till["manager_id"]) for till in tills))
    result = []
    for till in tills:
        changes = mapping(corrections.get(str(till["manager_id"]), {}), "till correction",
                          ("opening_cash", "counted"))
        values = {key: number(changes[key], 2, key.replace("_", " ")) for key in changes}
        if till.get("cash_from_count") and "counted" in values:
            values["cash"] = values["counted"]
        result.append(with_cash_difference(till | values))
    return result

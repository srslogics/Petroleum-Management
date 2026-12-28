"""Incomplete manager entries, saved independently of locked shift reports."""
import json
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation
import re
from database import transaction

DRAFT_SCHEMA = """
CREATE TABLE IF NOT EXISTS manager_shift_drafts (
 shift_id INTEGER PRIMARY KEY REFERENCES shifts(id), station_id INTEGER NOT NULL REFERENCES stations(id),
 version INTEGER NOT NULL, data_json TEXT NOT NULL, saved_by INTEGER NOT NULL REFERENCES users(id), saved_at TEXT NOT NULL
);
"""


def draft_query(sid, shift_id=None):
    sql = """SELECT d.*, u.name AS actor FROM manager_shift_drafts d
             JOIN users u ON u.id = d.saved_by JOIN uncancelled_shifts s ON s.id = d.shift_id
             WHERE d.station_id = ? AND s.submitted_at IS NULL"""
    return (sql + " AND d.shift_id = ?", (sid, shift_id)) if shift_id is not None else (sql, (sid,))


def unpack_draft(saved):
    if saved:
        return dict(version=saved['version'], data=json.loads(saved['data_json']), saved_at=saved['saved_at'], actor=saved['actor'])
    return dict(version=0, data=None, saved_at=None, actor=None)


def draft_route(db, user, method, route, body, *, fail, note, now, in_transaction=False):
    match = re.fullmatch(r'/shifts/([0-9]{1,18})/draft', route)
    if not match:
        return None
    shift_id, sid = int(match[1]), user['station_id']
    with nullcontext() if in_transaction else transaction(db, immediate=method == 'POST'):
        shift = db.execute('SELECT * FROM uncancelled_shifts WHERE id = ? AND station_id = ?', (shift_id, sid)).fetchone()
        if not shift:
            fail('Shift not found.', 404)
        if shift['submitted_at']:
            fail('This shift is already submitted. Its draft cannot be changed.', 409)
        opening = json.loads(shift['opening_json'])
        if opening.get("independent") and opening["manager_id"] != user["id"]:
            fail("Shift not found.", 404)
        if method == "POST" and db.execute("""SELECT 1 FROM manager_shift_finishes f
                WHERE f.shift_id = ? AND f.manager_id = ?
                  AND (? OR EXISTS (SELECT 1 FROM manager_meter_handoffs h WHERE h.shift_id = f.shift_id))""",
                (shift_id, user["id"], bool(opening.get("independent")))).fetchone():
            fail("This shift has been handed over for reconciliation.", 409)
        saved = db.execute(*draft_query(sid, shift_id)).fetchone()
        if method == 'GET':
            return unpack_draft(saved)
        if method != 'POST':
            fail('Page not found.', 404)
        version = body.get('version')
        if type(version) is not int or version < 0:
            fail('Reload the saved draft before saving.')
        if version != (saved['version'] if saved else 0):
            fail('This draft was updated elsewhere. Load the saved draft before editing again.', 409)
        data = body.get('data')
        if not isinstance(data, dict) or set(data) != {'values', 'entries'}:
            fail('Enter valid draft entries.')
        values, entries = data['values'], data['entries']
        per_till = opening.get('per_till')
        names = {'upi', 'card', 'hp_pay', 'dt_plus', 'shift_note', 'delivery_Petrol', 'delivery_Diesel', 'physical_Petrol', 'physical_Diesel'}
        cash_names = {'cash', 'expenses', 'counted', 'expense_note'}
        cash_names.update('cash_count_' + str(value) for value in (500, 200, 100, 50, 20, 10, 5, 2, 1, 'other'))
        personal = opening.get("independent")
        if personal:
            names.update(cash_names - {"cash"})
        if not per_till:
            names.update(cash_names)
        if per_till and isinstance(values, dict) and (cash_names - names).intersection(values):
            fail('Use My till to record cash collections, cash counts and till expenses.')
        names.update('closing_' + str(n['id']) for n in opening['nozzles'])
        names.update(('testing_Petrol', 'testing_Diesel'))
        names.update('testing_' + str(n['id']) for n in opening['nozzles'])
        if not isinstance(values, dict) or set(values) - names:
            fail('Unrecognised draft field.')
        clean_values = {key: note(value, key, 1000 if key == 'shift_note' else 250 if key == 'expense_note' else 40) for key, value in values.items()}
        for meter in db.execute("SELECT nozzle_id, reading FROM manager_meter_handoffs WHERE shift_id = ?", (shift_id,)):
            key = f"closing_{meter['nozzle_id']}"
            try:
                matches = Decimal(clean_values.get(key, "")) == Decimal(meter["reading"]).scaleb(-3)
            except InvalidOperation:
                matches = False
            if not matches:
                fail("A finished nozzle reading is locked for the next shift.", 409)
        for nozzle in opening['nozzles']:
            if nozzle['opening'] is None and clean_values.get('closing_' + str(nozzle['id'])):
                fail(f"Add the opening reading for {nozzle['code']} first.")
        categories = ["payments", "deliveries", "expenses"]
        if personal and isinstance(entries, dict) and "credits" in entries:
            categories.append("credits")
        if not isinstance(entries, dict) or set(entries) - set(categories):
            fail('Enter valid draft entries.')
        clean_entries = {}
        for category in categories:
            rows = entries.get(category, [])
            if not isinstance(rows, list) or len(rows) > 100:
                fail('Enter up to 100 entries in each section.')
            if per_till and not personal and category == 'expenses' and rows:
                fail('Use My till to record till expenses.')
            allowed = {'method','amount','reference','note'} if category == 'payments' else {'fuel','quantity','party','reference','note'} if category == 'deliveries' else {'amount','party','reference','note'}
            clean_entries[category] = []
            for row in rows:
                if not isinstance(row, dict) or set(row) - allowed:
                    fail('Unrecognised draft entry field.')
                cleaned = {key: note(value, key, 150) for key, value in row.items()}
                if category == 'payments' and cleaned.get('method') not in ('cash','upi','card'):
                    fail('Managers record cash, UPI and card only. Credit is recorded by the owner.')
                if per_till and category == 'payments' and cleaned.get('method') == 'cash':
                    fail('Use My till to record cash collections.')
                if category == 'deliveries' and cleaned.get('fuel') not in ('Petrol','Diesel'):
                    fail('Choose Petrol or Diesel.')
                clean_entries[category].append(cleaned)
        return save_draft(db, user, shift_id, version, dict(values=clean_values, entries=clean_entries), now)


def save_draft(db, user, shift_id, version, data, now):
    saved_at = now()
    db.execute('''INSERT INTO manager_shift_drafts VALUES (?, ?, ?, ?, ?, ?)
                  ON CONFLICT(shift_id) DO UPDATE SET version=excluded.version, data_json=excluded.data_json,
                  saved_by=excluded.saved_by, saved_at=excluded.saved_at''',
               (shift_id, user['station_id'], version+1, json.dumps(data), user['id'], saved_at))
    return dict(version=version+1, saved_at=saved_at, actor=user['name'])

"""Optional station-scoped template delivery from the background worker only."""
from datetime import datetime, timedelta
import json
import re
from urllib.request import Request, urlopen

from database import transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS handoff_times (
    shift_id INTEGER NOT NULL, manager_id INTEGER NOT NULL, till_version INTEGER NOT NULL,
    finished_at TEXT NOT NULL, PRIMARY KEY(shift_id,manager_id)
);
CREATE INDEX IF NOT EXISTS handoff_recent ON handoff_times(finished_at);
CREATE TABLE IF NOT EXISTS whatsapp_dispatches (
    station_id INTEGER NOT NULL, event_key TEXT NOT NULL, attempted_at TEXT NOT NULL,
    state TEXT NOT NULL, PRIMARY KEY(station_id,event_key)
);
"""


def phone(value):
    return isinstance(value, str) and re.fullmatch(r'\+[1-9][0-9]{7,14}', value)


def settings(env):
    if (env.get('WHATSAPP_ENABLED') != '1' or not env.get('WHATSAPP_TOKEN')
            or not re.fullmatch(r'[0-9]+', env.get('WHATSAPP_PHONE_ID', ''))
            or not re.fullmatch(r'v[0-9]+\.[0-9]+', env.get('WHATSAPP_GRAPH_VERSION', ''))
            or not re.fullmatch(r'[a-z]{2,3}(_[A-Z]{2})?', env.get('WHATSAPP_LANGUAGE', ''))):
        return {}, {}
    try:
        allowed = json.loads(env.get('WHATSAPP_CUSTOMERS', '{}'))
    except ValueError:
        allowed = {}
    customers = {k.strip().casefold(): v for k, v in allowed.items() if phone(v)} if isinstance(allowed, dict) else {}
    templates = {}
    for key in ('handoff', 'daily', 'overdue'):
        name = env.get('WHATSAPP_' + key.upper() + '_TEMPLATE', '')
        if re.fullmatch('[a-z0-9_]+', name) and (customers if key == 'overdue' else phone(env.get('WHATSAPP_OWNER_PHONE'))):
            templates[key] = name
    return templates, customers


def send(env, recipient, template, fields):
    params = [dict(type='text', text=' '.join(str(value).split())) for value in fields]
    body = dict(messaging_product='whatsapp', to=recipient[1:], type='template',
                template=dict(name=template, language=dict(code=env['WHATSAPP_LANGUAGE']),
                              components=[dict(type='body', parameters=params)]))
    url = f"https://graph.facebook.com/{env['WHATSAPP_GRAPH_VERSION']}/{env['WHATSAPP_PHONE_ID']}/messages"
    request = Request(url, data=json.dumps(body).encode(), headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + env['WHATSAPP_TOKEN']})
    with urlopen(request, timeout=10) as response:
        return bool(json.load(response)['messages'][0]['id'])


def dispatch(db, sid, env, timestamp, daily_report, business_state):
    if env.get('WHATSAPP_STATION_ID') != str(sid):
        return
    templates, customers = settings(env)
    if not templates:
        return
    current = datetime.fromisoformat(timestamp)
    station = db.execute('SELECT name FROM stations WHERE id=?', (sid,)).fetchone()['name']
    owner = env.get('WHATSAPP_OWNER_PHONE')

    def deliver(kind, key, recipient, *fields):
        # Claim before contacting Meta. A lost response must not cause a duplicate.
        event = kind + ':' + key
        with transaction(db, immediate=True):
            claim = db.execute("""INSERT INTO whatsapp_dispatches VALUES (?,?,?,'pending')
                                  ON CONFLICT DO NOTHING RETURNING event_key""", (sid, event, timestamp)).fetchall()
        if not claim:
            return
        try:
            accepted = send(env, recipient, templates[kind], fields)
        except Exception:
            accepted = False
        with transaction(db, immediate=True):
            db.execute('UPDATE whatsapp_dispatches SET state=? WHERE station_id=? AND event_key=?',
                       ('accepted' if accepted else 'unconfirmed', sid, event))

    if 'handoff' in templates:
        recent = (current - timedelta(minutes=30)).isoformat()
        rows = db.execute("""SELECT s.id,s.business_date,json_extract(s.opening_json,'$.shift_slot') AS slot,
                         h.manager_id,u.name FROM handoff_times h JOIN uncancelled_shifts s ON s.id=h.shift_id
                         JOIN users u ON u.id=h.manager_id
                         JOIN manager_shift_finishes f USING(shift_id,manager_id,till_version)
                         JOIN shift_tills t USING(shift_id,manager_id)
                         WHERE s.station_id=? AND t.version=h.till_version AND h.finished_at BETWEEN ? AND ?""",
                          (sid, recent, timestamp)).fetchall()
        for row in rows:
            deliver('handoff', f"{row['id']}:{row['manager_id']}", owner, station,
                    row['business_date'], row['slot'] or '—', row['name'])

    if 'daily' in templates and current.hour >= 8:
        day = (current.date() - timedelta(days=1)).isoformat()
        pending = db.execute("""SELECT 1 FROM uncancelled_shifts WHERE station_id=? AND business_date=?
                               AND submitted_at IS NULL LIMIT 1""", (sid, day)).fetchone()
        if not pending and not db.execute('SELECT 1 FROM whatsapp_dispatches WHERE station_id=? AND event_key=?',
                                         (sid, 'daily:' + day)).fetchone():
            report = daily_report(db, sid, day)
            if report['shifts'] and not report['pending']:
                deliver('daily', day, owner, station, day, f"₹{report['sales']/100:.2f}",
                        *(f"{report['fuels'][fuel]['litres']/1000:.3f} L" for fuel in ('Petrol', 'Diesel')))

    if 'overdue' in templates and 9 <= current.hour < 18:
        for item in business_state(db, sid)['customers']:
            key = item['customer_key']
            if not item['overdue'] or key not in customers:
                continue
            contact = db.execute('SELECT id,phone FROM station_contacts WHERE station_id=? AND name_key=?',
                                 (sid, key)).fetchone()
            if contact and contact['phone'] == customers[key]:
                deliver('overdue', f"{contact['id']}:{item['due_date']}", contact['phone'],
                        item['name'], station, f"₹{item['balance']/100:.2f}", item['due_date'])

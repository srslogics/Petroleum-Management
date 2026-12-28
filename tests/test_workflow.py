"""Exercise the WSGI application and SQLite without binding a TCP port."""
import base64
import io
import gzip
import json
import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

from app import create_app, reset_owner, setup_owner, shift_slot
from database import TursoDatabase, encode_arg, open_db


class Browser:
    def __init__(self, application, host="local.test", origin="http://local.test"):
        self.application = validator(application)
        self.host = host
        self.origin = origin
        self.cookies = {}
        self.set_cookies = {}
        self.response_headers = {}

    def request(self, path, data=None, cookie=None, origin=None, headers=None):
        method = "GET" if data is None else "POST"
        payload = b"" if data is None else json.dumps(data).encode()
        role = path.split("/")[2] if path.startswith("/api/") else ""
        cookie = self.cookies.get(role, "") if cookie is None else cookie
        url = urlsplit(path)
        environ = {}
        setup_testing_defaults(environ)
        environ.update({
            "REQUEST_METHOD": method, "PATH_INFO": url.path, "QUERY_STRING": url.query,
            "HTTP_HOST": self.host, "HTTP_ORIGIN": self.origin if origin is None else origin,
            "HTTP_COOKIE": cookie, "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(payload)), "wsgi.input": io.BytesIO(payload),
        })
        environ.update(headers or {})
        response = {}

        def start_response(status, headers):
            response.update(status=int(status.split()[0]), headers=dict(headers))

        chunks = self.application(environ, start_response)
        try:
            body = b"".join(chunks)
        finally:
            chunks.close()
        headers = response["headers"]
        self.response_headers[path] = headers
        if "Set-Cookie" in headers:
            self.set_cookies[role] = headers["Set-Cookie"]
            self.cookies[role] = headers["Set-Cookie"].split(";", 1)[0]
        if headers["Content-Type"].startswith("application/json"):
            body = json.loads(body)
        return response["status"], body


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = Path(temp.name) / "test.sqlite3"
        self.browser = Browser(create_app(self.database, env={}))
        time = patch("app.now", return_value="2026-11-22T10:00:00+05:30")
        self.addCleanup(time.stop)
        self.now = time.start()

    def expect(self, status, path, data=None, **kwargs):
        actual, body = self.browser.request(path, data, **kwargs)
        self.assertEqual(actual, status, body)
        return body

    def test_scheduled_shift_boundaries_in_station_time(self):
        for clock, expected in (("07:59:59", 3), ("08:00:00", 1), ("13:59:59", 1),
                                ("14:00:00", 2), ("19:59:59", 2), ("20:00:00", 3), ("00:00:00", 3)):
            with self.subTest(clock=clock):
                self.assertEqual(shift_slot(f"2026-11-22T{clock}+05:30"), expected)

    def login(self):
        manager = {"email": "manager@demo.local", "password": "ManagerDemo123!"}
        owner = {"email": "owner@demo.local", "password": "OwnerDemo123!"}
        self.expect(403, "/api/owner/login", manager)
        self.expect(200, "/api/manager/login", manager)
        self.expect(200, "/api/owner/login", owner)

    def test_only_versioned_public_assets_are_cached(self):
        html = self.expect(200, "/owner").decode()
        self.assertEqual(self.browser.response_headers["/owner"]["Cache-Control"], "no-store")
        for asset in ("/styles.css", "/workspace.css", "/money.css", "/money.js", "/outgoings.css", "/outgoings.js", "/manager-workflow.js", "/manager-workflow.css", "/automation.js", "/automation.css", "/typography.css", "/fonts/inter-latin.woff2", "/app.js", "/daily-report.js", "/tuljai-logo.jpg"):
            versioned = re.search(re.escape(asset) + r"\?v=[a-f0-9]{16}", html)[0]
            self.assertEqual(self.expect(200, versioned), self.expect(200, asset))
            self.assertIn("immutable", self.browser.response_headers[versioned]["Cache-Control"])
            self.assertEqual(self.browser.response_headers[asset]["Cache-Control"], "no-store")
        self.expect(401, "/api/owner/dashboard")
        self.assertEqual(self.browser.response_headers["/api/owner/dashboard"]["Cache-Control"], "no-store")

    def test_compressed_assets_preserve_version_and_identity_requests(self):
        page = self.expect(200, "/owner").decode()
        asset = re.search(r"/automation.js\?v=[a-f0-9]{16}", page)[0]
        identity = self.expect(200, asset)
        for header in ("gzip;q=0, *;q=1", "identity"):
            self.assertEqual(self.expect(200, asset, headers={"HTTP_ACCEPT_ENCODING": header}), identity)
            self.assertNotIn("Content-Encoding", self.browser.response_headers[asset])
        compressed = self.expect(200, asset, headers={"HTTP_ACCEPT_ENCODING": "gzip"})
        headers = self.browser.response_headers[asset]
        self.assertEqual(gzip.decompress(compressed), identity)
        self.assertEqual(headers["Content-Encoding"], "gzip")
        self.assertEqual(headers["Vary"], "Accept-Encoding")
        self.assertIn("immutable", headers["Cache-Control"])
        self.assertLess(len(compressed), len(identity) // 2)

    def test_pwa_role_manifests_and_offline_assets(self):
        app_icons = {}
        for role in ("owner", "manager"):
            manifest = self.expect(200, f"/{role}.webmanifest")
            # Browser fixture returns non-application/json bodies as bytes.
            manifest = json.loads(manifest)
            self.assertEqual((manifest["id"], manifest["start_url"], manifest["scope"], manifest["display"]),
                             ("/" + role, "/" + role, "/" + role, "standalone"))
            page = self.expect(200, "/" + role).decode()
            self.assertIn(f'/{role}.webmanifest?v=', page)
            self.assertIn(f'rel="apple-touch-icon" href="/icons/{role}-192.png?v=', page)
            offline = self.expect(200, f"/offline.html?app={role}").decode()
            self.assertIn(manifest["short_name"], offline)
            self.assertIn(f'/icons/{role}-192.png', offline)
            app_icons[role] = {icon["src"] for icon in manifest["icons"]}
            for icon in manifest["icons"]:
                self.assertTrue(self.expect(200, icon["src"]).startswith(b"\x89PNG"))
        self.assertFalse(app_icons["owner"] & app_icons["manager"])
        self.expect(200, "/offline.html")
        self.expect(200, "/offline.css")
        self.expect(200, "/typography.css")
        for font in ("/fonts/inter-latin.woff2", "/fonts/inter-latin-ext.woff2"):
            self.assertTrue(self.expect(200, font).startswith(b"wOF2"))
            self.assertEqual(self.browser.response_headers[font]["Content-Type"], "font/woff2")
        self.expect(200, "/pwa.js")
        self.expect(200, "/sw.js")
        self.assertEqual(self.browser.response_headers["/sw.js"]["Cache-Control"], "no-store")

    def test_social_previews_are_present_before_sign_in(self):
        from html.parser import HTMLParser

        class Metadata(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags = {}
            def handle_starttag(self, tag, attributes):
                attrs = dict(attributes)
                if tag == "meta":
                    self.tags[attrs.get("property", attrs.get("name"))] = attrs.get("content")

        for path in ("/", "/owner", "/manager"):
            page = self.expect(200, path).decode()
            parser = Metadata()
            parser.feed(page)
            self.assertEqual(parser.tags["og:url"], "https://petroleum-management.onrender.com" + path)
            self.assertTrue(parser.tags["og:title"].startswith("Tuljai"))
            self.assertEqual(parser.tags["twitter:card"], "summary_large_image")
            image = parser.tags["og:image"]
            self.assertEqual(image, parser.tags["twitter:image"])
            self.assertTrue(self.expect(200, image).startswith(b"\xff\xd8"))
            self.assertNotIn("__PAGE_", page)
            self.assertNotIn("password_hash", page)

    def test_manager_entries_are_saved_and_visible_to_owner(self):
        self.login()
        active = self.expect(200, "/api/manager/shift", {"openings": {"1": 100, "2": 200}})
        entries = {
            "payments": [
                {"method": "upi", "amount": "100", "reference": "UTR-TEST"},
                {"method": "upi", "amount": "50"},
                {"method": "card", "amount": "25"},
            ],
            "deliveries": [{"fuel": "Petrol", "quantity": "200", "party": "Demo supplier", "reference": "CH-01"}],
            "expenses": [{"amount": "10", "party": "Cleaner", "note": "Cleaning"}],
        }
        closing = {"closings": {"1": 110, "2": 210}, "collections": {"cash": "1000", "upi": "999"},
                   "expenses": "999", "counted": "990", "entries": entries, "shift_note": "Check nozzle hose"}
        invalid = dict(closing, entries={**entries, "payments": [{"method": "credit", "amount": "25"}]})
        self.expect(400, f"/api/manager/shifts/{active['id']}/submit", invalid)
        self.expect(200, f"/api/manager/shifts/{active['id']}/submit", closing)
        report = self.expect(200, f"/api/owner/shifts/{active['id']}")
        self.assertEqual(report["collections"]["upi"], 15000)
        self.assertEqual(report["collections"]["card"], 2500)
        self.assertEqual(report["expenses"], 1000)
        self.assertEqual(report["expected"], 99000)
        self.assertEqual(report["fuels"]["Petrol"]["delivery"], 200000)
        self.assertEqual(report["entries"]["payments"][0]["reference"], "UTR-TEST")
        daily = self.expect(200, "/api/owner/daily-report?date=2026-11-22")
        self.assertEqual(daily["shifts"][0]["shift_note"], "Check nozzle hose")
        self.assertEqual(daily["shifts"][0]["entries"], report["entries"])
        self.expect(409, f"/api/manager/shifts/{active['id']}/submit", closing)

    def test_full_detail_capacity_reaches_owner_and_daily_reports(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"openings": {"1": 100, "2": 200}})
        route = f"/api/manager/shifts/{shift['id']}/submit"
        text = {"party": "अ" * 150, "reference": "R" * 150, "note": "न" * 150}
        entries = {
            "payments": [dict(text, party="", method="upi", amount="1.25") for _ in range(100)],
            "expenses": [dict(text, amount="0.25") for _ in range(100)],
            "deliveries": [dict(text, fuel="Diesel", quantity="0.125") for _ in range(100)],
        }
        body = {"closings": {"1": 101, "2": 202}, "collections": {"cash": 50}, "counted": 25, "entries": entries}
        self.assertGreater(len(json.dumps(body)), 65536)
        self.expect(400, route, body | {"entries": entries | {"payments": entries["payments"] + entries["payments"][:1]}})
        self.expect(413, route, body | {"shift_note": "x" * (2 * 1024 * 1024)})
        self.expect(413, "/api/owner/settings", {"note": "x" * 65536})
        self.expect(200, route, body)
        report = self.expect(200, f"/api/owner/shifts/{shift['id']}")
        daily = self.expect(200, "/api/owner/daily-report")
        self.assertEqual(daily["shifts"][0]["entries"], report["entries"])
        self.assertEqual([len(rows) for rows in report["entries"].values()], [100, 100, 100])
        self.assertEqual(report["entries"]["expenses"][-1]["note"], text["note"])
        self.assertEqual((daily["payments"]["upi"], daily["till"]["expenses"]), (12500, 2500))
        self.assertEqual((daily["fuels"]["Diesel"]["delivery"], daily["till"]["cash_difference"]), (12500, 0))

    def test_invalid_closing_data_preserves_open_shift(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"openings": {"1": 100, "2": 200}})
        route = f"/api/manager/shifts/{shift['id']}/submit"
        body = {"closings": {"1": 101, "2": 202}, "collections": {}, "counted": 0}
        for change in ({"collections": {"upi_amount": 300}}, {"physical": {"Petorl": 500}},
                       {"deliveries": {"Petrol ": 200}}, {"entries": {"expense": []}},
                       {"closings": {"1": 101, "2": 202, "3": 15}},
                       {"counted": "0.1000000000000000000000000000001"}):
            with self.subTest(change=change):
                self.expect(400, route, body | change)
        self.assertEqual(self.expect(200, "/api/manager/shift")["active"]["id"], shift["id"])
        self.assertEqual(self.expect(200, "/api/owner/daily-report")["shifts"], [])
        self.expect(200, route, body)

    def test_shift_opened_before_midnight_and_concurrent_review(self):
        self.login()
        self.now.return_value = "2026-11-22T23:59:00+05:30"
        openings = {"openings": {"1": 0, "2": 0}}
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.browser.request("/api/manager/shift", openings), range(2)))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        shift_id = next(data["id"] for status, data in results if status == 200)
        self.now.return_value = "2026-11-23T00:15:00+05:30"
        self.expect(200, f"/api/manager/shifts/{shift_id}/submit",
                    {"closings": {"1": 1, "2": 2}, "collections": {}, "counted": 0})
        self.assertEqual(self.expect(200, "/api/owner/daily-report?date=2026-11-22")["litres"], 3000)
        self.assertEqual(self.expect(200, "/api/owner/daily-report")["shifts"], [])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda label: self.browser.request(
                f"/api/owner/shifts/{shift_id}/review", {"note": label}), ("First check", "Second check")))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        saved = next(data["review"] for status, data in results if status == 200)
        self.assertEqual(self.expect(200, f"/api/owner/shifts/{shift_id}")["review"], saved)

    def test_manager_session_and_logout_leave_owner_signed_in(self):
        self.login()
        self.assertEqual(self.expect(200, "/api/manager/session")["role"], "manager")
        previous = self.browser.cookies["manager"]
        self.expect(200, "/api/manager/logout", {})
        self.expect(401, "/api/manager/shift", cookie=previous)
        self.assertEqual(self.expect(200, "/api/owner/session")["role"], "owner")
        with closing(open_db(self.database)) as db, db:
            db.execute("UPDATE sessions SET expiry = 0")
        self.expect(401, "/api/owner/settings")

    def test_two_consecutive_shifts(self):
        self.assertIn(b"Tuljai Petroleum", self.expect(200, "/manager"))
        self.assertIn(b"Tuljai Petroleum", self.expect(200, "/owner"))
        self.expect(200, "/app.js")
        self.expect(200, "/styles.css")
        self.expect(200, "/daily-report.js")
        self.expect(401, "/api/manager/shift")
        self.login()
        initial = self.expect(200, "/api/manager/shift")
        self.assertEqual([n["opening"] for n in initial["setup"]["nozzles"]], [None, None])
        self.expect(400, "/api/manager/shift", {"openings": {}})
        first = self.expect(200, "/api/manager/shift", {"openings": {"1": "1000", "2": "2000"}})
        self.expect(409, "/api/manager/shift", {"openings": {"1": "1000", "2": "2000"}})
        self.expect(404, "/api/owner/shifts/1")
        self.expect(200, "/api/owner/settings", {"rates": {"Petrol": "105", "Diesel": "93"}})
        closing = {
            "closings": {"1": "1100.125", "2": "2050"},
            "deliveries": {"Petrol": "500", "Diesel": "250"},
            "physical": {"Petrol": "8399"},
            "collections": {"cash": "9000", "upi": "5000", "card": "1078.06"},
            "expenses": "250", "counted": "8740",
            "expense_note": "Station cleaning",
        }
        self.expect(400, f"/api/manager/shifts/{first['id']}/submit",
                    closing | {"closings": {"1": "999", "2": "2050"}})
        # Two concurrent attempts against one open shift must create one report.
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(
                lambda _: self.browser.request(f"/api/manager/shifts/{first['id']}/submit", closing),
                range(2),
            ))
        self.assertEqual(sorted(status for status, _ in attempts), [200, 409])
        submitted = self.expect(200, f"/api/owner/shifts/{first['id']}")
        self.assertEqual(submitted["fuels"]["Petrol"]["rate"], 10450)
        self.assertEqual(submitted["fuels"]["Petrol"]["sales"], 1046306)
        self.assertEqual(submitted["fuels"]["Diesel"]["sales"], 461500)
        self.assertEqual(submitted["submitter"], "Asha Patil")
        self.assertEqual(submitted["expected"], 875000)
        self.assertEqual(submitted["cash_difference"], -1000)
        self.assertEqual(submitted["collection_difference"], 0)
        self.assertEqual(submitted["expense_note"], "Station cleaning")
        self.expect(409, "/api/owner/settings", {"opening_stock": {"Petrol": 0, "Diesel": 0}})
        self.expect(404, f"/api/manager/shifts/{first['id']}/review", {"note": "Invalid role"})
        reviewed = self.expect(200, f"/api/owner/shifts/{first['id']}/review", {"note": "Cash short by ₹10"})
        self.assertEqual(reviewed["review"]["reviewer"], "Rohan Deshmukh")
        self.assertEqual(reviewed["review"]["review_note"], "Cash short by ₹10")
        self.expect(409, f"/api/owner/shifts/{first['id']}/review", {"note": "Duplicate review"})
        self.expect(200, "/api/owner/settings", {"nozzle": {"code": "P-02", "fuel": "Petrol"}})
        self.expect(400, "/api/owner/settings", {"nozzle": {"code": "K-01", "fuel": "Kerosene"}})
        self.now.return_value = "2026-11-22T18:00:00+05:30"
        second = self.expect(200, "/api/manager/shift", {"openings": {"1": "10", "3": "30"}})
        self.assertEqual([n["opening"] for n in second["nozzles"]], [1100125, 2050000, 30000])
        self.assertEqual([n["carried"] for n in second["nozzles"]], [True, True, False])
        self.expect(200, f"/api/manager/shifts/{second['id']}/submit", {
            "closings": {"1": "1120.125", "2": "2075", "3": "35"},
            "collections": {"cash": "1000", "upi": "3950"},
            "counted": "1000", "physical": {"Diesel": "10170"},
        })
        dashboard = self.expect(200, "/api/owner/dashboard?date=2026-11-22")
        self.assertEqual(dashboard["daily"], {
            "Petrol": {"litres": 125125, "sales": 1308806},
            "Diesel": {"litres": 75000, "sales": 694000},
        })
        petrol, diesel = (dashboard["stock"][fuel] for fuel in ("Petrol", "Diesel"))
        self.assertEqual((petrol["calculated"], diesel["calculated"]), (8374875, 10175000))
        self.assertEqual((petrol["physical"]["litres"], diesel["physical"]["litres"]), (8399000, 10170000))
        self.assertEqual([shift["id"] for shift in dashboard["shifts"]], [second["id"], first["id"]])
        self.assertIsNotNone(dashboard["shifts"][1]["reviewed_at"])
        self.assertEqual(self.expect(200, "/api/owner/dashboard?date=2026-11-21")["shifts"], [])

    def test_owner_sets_first_nozzle_readings_and_contributes_closing_readings(self):
        self.login()
        settings = "/api/owner/settings"
        shift_path = "/api/manager/shift"
        self.expect(404, "/api/manager/settings", {"nozzle_openings": {"1": 1}})
        self.expect(400, settings, {"nozzle_openings": {"1": 100, "999": 220}})
        self.expect(400, settings, {"nozzle_openings": {"1": 100, "2": "200.0019"}})
        self.assertIsNone(self.expect(200, shift_path)["setup"]["nozzles"][0]["opening"])
        self.expect(200, settings, {"nozzle_openings": {"1": "100.125", "2": 0}})
        self.expect(200, settings, {"nozzle_openings": {"2": ""}})
        ready = self.expect(200, shift_path)["setup"]["nozzles"]
        self.assertEqual((ready[0]["opening"], ready[0]["opening_source"], ready[1]["opening"]),
                         (100125, "owner", None))
        first = self.expect(200, shift_path, {"openings": {"2": "200"}})
        self.assertEqual([n["opening"] for n in first["nozzles"]], [100125, 200000])
        self.expect(409, settings, {"nozzle_openings": {"2": 201}})
        self.assertEqual(self.expect(200, settings)["setup"]["nozzles"][1]["opening"], 200000)
        owner = f"/api/owner/shifts/{first['id']}/meters"
        manager = f"/api/manager/shifts/{first['id']}"
        self.expect(404, manager + "/meters")
        self.expect(200, manager + "/draft", {"version": 0, "data": {
            "values": {"cash": "3000", "closing_2": "220"},
            "entries": {"expenses": [{"amount": "6", "note": "Cleaning"}]},
        }})
        self.expect(409, owner, {"version": 0, "closings": {"1": "121"}})
        self.expect(400, owner, {"version": 1, "closings": {"1": "99"}})
        self.expect(400, owner, {"version": 1, "closings": {"3": "121"}})
        self.expect(200, owner, {"version": 1, "closings": {"1": "121.125"}})
        meters = self.expect(200, owner)
        self.assertEqual([n["closing"] for n in meters["nozzles"]], ["121.125", "220"])
        draft = self.expect(200, manager + "/draft")
        self.assertEqual(draft["data"]["values"], {"closing_1": "121.125", "closing_2": "220", "cash": "3000"})
        self.assertEqual(draft["data"]["entries"]["expenses"][0]["note"], "Cleaning")
        closing = {"draft_version": 1, "closings": {"1": "121.125", "2": 220}, "collections": {}, "counted": 0}
        self.expect(409, manager + "/submit", closing)
        self.assertEqual(self.expect(200, "/api/owner/daily-report")["shifts"], [])
        self.expect(200, manager + "/submit", closing | {"draft_version": 2})
        self.expect(409, owner, {"version": 2, "closings": {"1": "122"}})
        self.expect(409, settings, {"nozzle_openings": {"1": "1"}})
        self.expect(200, settings, {"nozzle": {"code": "P-02", "fuel": "Petrol"}})
        self.expect(200, settings, {"nozzle_openings": {"3": 0}})
        second = self.expect(200, shift_path, {"openings": {}})
        self.assertEqual([n["opening"] for n in second["nozzles"]], [121125, 220000, 0])

    def test_owner_can_enter_missing_and_new_nozzle_readings_during_a_shift(self):
        self.login()
        settings = "/api/owner/settings"
        shift_path = "/api/manager/shift"
        shift = self.expect(200, shift_path, {"openings": {"1": 100}, "opening_cash": 0, "allow_pending_openings": True})
        self.expect(200, settings, {"nozzle": {"code": "M2-P01", "fuel": "Petrol"}})
        nozzles = self.expect(200, settings)["setup"]["nozzles"]
        self.assertEqual([n["opening_locked"] for n in nozzles], [True, False, False])
        self.expect(200, settings, {"nozzle_openings": {"2": "200.125", "3": "300"}})
        self.expect(409, settings, {"nozzle_openings": {"2": "201"}})
        active = self.expect(200, shift_path)["active"]["nozzles"]
        self.assertEqual([n["opening"] for n in active], [100000, 200125])
        self.assertEqual(active[1]["opening_source"], "owner")
        manager = f"/api/manager/shifts/{shift['id']}"
        till = self.expect(200, manager + "/tills")
        closed = self.expect(200, manager + "/tills", {
            "action": "close", "version": till["mine"]["version"], "opening_cash": 0, "counted": 0,
        })
        self.expect(200, manager + "/submit", {
            "closings": {"1": 101, "2": 202}, "collections": {}, "till_revision": closed["revision"],
        })
        following = self.expect(200, shift_path)["setup"]["nozzles"]
        self.assertEqual([n["opening"] for n in following], [101000, 202000, 300000])

    def test_managers_prepare_opening_readings_together(self):
        self.login()
        credentials = {"identifier": "9000000003", "password": "AnotherManagerPass!"}
        self.expect(200, "/api/owner/managers", {"name": "Ravi Kumar", "phone": credentials["identifier"],
                                               "password": credentials["password"]})
        other = Browser(self.browser.application)
        self.assertEqual(other.request("/api/manager/login", credentials)[0], 200)
        route = "/api/manager/shift/opening-readings"

        def readings(nozzle, value, previous=None, after_shift=None):
            return {"after_shift": after_shift, "opening_changes": {nozzle: {"reading": value, "previous": previous}}}

        with ThreadPoolExecutor(max_workers=2) as executor:
            petrol = executor.submit(self.browser.request, route, readings("1", "100.125"))
            diesel = executor.submit(other.request, route, readings("2", "200"))
            self.assertEqual(petrol.result()[0], 200)
            self.assertEqual(diesel.result()[0], 200)

        start = "/api/manager/shift"
        shared = self.expect(200, start)
        self.assertIsNone(shared["active"])
        self.assertEqual([(n["opening"], n["opening_saved_by"]) for n in shared["setup"]["nozzles"]],
                         [(100125, "Asha Patil"), (200000, "Ravi Kumar")])
        self.assertEqual(other.request(route, readings("1", 120))[0], 409)
        self.expect(400, route, readings("3", 0))
        self.expect(404, "/api/owner/shift/opening-readings", readings("1", 100))

        first = self.expect(200, start, {"after_shift": None, "opening_changes": {}, "opening_cash": 0})
        self.assertEqual([(n["opening"], n["carried"]) for n in first["nozzles"]], [(100125, False), (200000, False)])
        self.expect(409, route, readings("2", 250, 200000))
        tills = f"/api/manager/shifts/{first['id']}/tills"
        info = self.expect(200, tills)
        closed = self.expect(200, tills, {"action": "close", "version": info["mine"]["version"],
                                        "opening_cash": 0, "counted": 0})
        self.expect(200, f"/api/manager/shifts/{first['id']}/submit",
                    {"closings": {"1": 110, "2": 210}, "collections": {}, "till_revision": closed["revision"]})
        self.expect(409, route, readings("1", 300))
        self.expect(409, route, readings("1", 300, 110000, first["id"]))
        following = self.expect(200, start)["setup"]["nozzles"]
        self.assertEqual([n["opening"] for n in following], [110000, 210000])
        self.assertNotIn("opening_saved_by", following[0])

    def test_managers_can_start_till_with_nozzles_pending(self):
        self.login()
        start = "/api/manager/shift"
        shift = self.expect(200, start, {
            "after_shift": None, "opening_changes": {"1": {"previous": None, "reading": 100}},
            "opening_cash": 50, "allow_pending_openings": True,
        })
        self.assertEqual([n["opening"] for n in shift["nozzles"]], [100000, None])
        root = f"/api/manager/shifts/{shift['id']}"
        till = self.expect(200, root + "/tills")
        self.assertEqual(till["mine"]["opening_cash"], 5000)

        meters = f"/api/owner/shifts/{shift['id']}/meters"
        self.expect(409, meters, {"version": 0, "closings": {"2": 202}})
        self.expect(400, root + "/draft", {"version": 0, "data": {"values": {"closing_2": "202"}, "entries": {}}})
        self.expect(200, root + "/draft", {"version": 0, "data": {"values": {"closing_1": "105"}, "entries": {}}})
        closed = self.expect(200, root + "/tills", {"action": "close", "version": till["mine"]["version"],
                                                   "opening_cash": 50, "counted": 50})
        closing = {"closings": {"1": 105, "2": 202}, "collections": {},
                   "draft_version": 1, "till_revision": closed["revision"]}
        error = self.expect(409, root + "/submit", closing)
        self.assertIn("D-01", error["error"])
        self.expect(409, root + "/opening-readings", {"readings": {"1": 101}})
        actual = self.expect(200, root + "/opening-readings", {"readings": {"2": 200}})
        self.expect(200, root + "/opening-readings", {"readings": {"2": 200}})
        self.assertEqual([(n["opening"], n["opening_saved_by"]) for n in actual["nozzles"]],
                         [(100000, "Asha Patil"), (200000, "Asha Patil")])
        report = self.expect(200, root + "/submit", closing)
        self.assertEqual([n["litres"] for n in report["nozzles"]], [5000, 2000])
        self.expect(409, root + "/opening-readings", {"readings": {"2": 201}})

    def test_owner_completes_missing_meters_and_closes_from_the_saved_draft(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {
            "openings": {"1": 100}, "opening_cash": 50, "allow_pending_openings": True,
        })
        root = f"/api/manager/shifts/{shift['id']}"
        owner = f"/api/owner/shifts/{shift['id']}"
        self.expect(200, root + "/draft", {"version": 0, "data": {
            "values": {"closing_1": "105", "hp_pay": "25"}, "entries": {},
        }})
        before = self.expect(200, owner + "/meters")
        closing = {"draft_version": before["version"], "till_revision": before["till_revision"]}
        self.expect(404, root + "/close-from-draft", closing)
        self.expect(409, owner + "/close-from-draft", closing)
        self.expect(200, owner + "/meters", {
            "version": before["version"], "openings": {"2": "200"}, "closings": {"2": "202"},
        })
        self.expect(409, owner + "/close-from-draft", closing)
        after = self.expect(200, owner + "/meters")
        self.assertEqual(after["nozzles"][1]["opening_source"], "owner")
        self.expect(409, owner + "/close-from-draft", closing | {"draft_version": after["version"]})
        till = self.expect(200, root + "/tills")
        self.expect(200, root + "/tills", {"action": "close", "version": till["mine"]["version"],
                                          "opening_cash": 50, "counted": 50})
        self.expect(409, owner + "/close-from-draft", closing | {"draft_version": after["version"]})
        final = self.expect(200, owner + "/meters")
        report = self.expect(200, owner + "/close-from-draft", {
            "draft_version": final["version"], "till_revision": final["till_revision"],
        })
        self.assertEqual([n["litres"] for n in report["nozzles"]], [5000, 2000])
        self.assertEqual((report["fleet_payments"]["hp_pay"], report["cash_difference"]), (2500, 0))

    def test_shift_setup_saves_selected_nozzles_and_opening_cash_atomically(self):
        self.login()
        start = "/api/manager/shift"
        values = {"nozzle_ids": [1], "opening_cash": 50, "allow_pending_openings": True}
        self.expect(400, start, values)
        self.assertIsNone(self.expect(200, start)["active"])
        first = self.expect(200, start, values | {"openings": {"1": 100}})
        self.assertEqual(first["my_nozzle_ids"], [1])
        self.assertIsNone(first["nozzles"][1]["opening"])

        credentials = {"identifier": "9000000003", "password": "AnotherManagerPass!"}
        self.expect(200, "/api/owner/managers", {"name": "Ravi Kumar", "phone": credentials["identifier"],
                                                "password": credentials["password"]})
        other = Browser(self.browser.application)
        self.assertEqual(other.request("/api/manager/login", credentials)[0], 200)
        join = f"/api/manager/shifts/{first['id']}/join"
        opening = {"nozzle_ids": [2], "readings": {"2": 200}}
        self.assertEqual(other.request(join, opening | {"opening_cash": -1})[0], 400)
        active = other.request(start)[1]["active"]
        self.assertIsNone(active["nozzles"][1]["opening"])
        self.assertNotIn("my_nozzle_ids", active)
        self.assertNotIn("my_till_opening_cash", active)
        status, joined = other.request(join, opening | {"opening_cash": 60})
        self.assertEqual(status, 200)
        self.assertEqual(joined["my_nozzle_ids"], [2])
        self.assertEqual(joined["nozzles"][1]["opening_saved_by"], "Ravi Kumar")
        self.assertEqual(other.request(start)[1]["active"]["my_till_opening_cash"], 6000)
        self.assertEqual(self.expect(200, start)["active"]["my_nozzle_ids"], [1])

    def test_cancel_unused_personal_shift_preserves_history_and_releases_nozzles(self):
        self.login()
        root = "/api/manager/shift"
        before = self.expect(200, "/api/owner/daily-report")
        setup = self.expect(200, root + "?mode=personal")["setup"]
        opening = {"independent": True, "nozzle_ids": [1], "shift_slot": 2,
                   "openings": {"1": 100}, "opening_cash": 500}
        shift = self.expect(200, root, opening)
        path = f"/api/manager/shifts/{shift['id']}"
        cancel = {"reason": "Wrong shift", "draft_version": 0}
        self.expect(400, path + "/cancel", cancel | {"reason": " "})
        credentials = {"identifier": "9000000003", "password": "AnotherManagerPass!"}
        self.expect(200, "/api/owner/managers", {"name": "Ravi Kumar", "phone": credentials["identifier"],
                                                "password": credentials["password"]})
        other = Browser(self.browser.application)
        self.assertEqual(other.request("/api/manager/login", credentials)[0], 200)
        self.assertEqual(other.request(path + "/cancel", cancel)[0], 404)
        self.expect(200, path + "/draft", {"version": 0, "data": {
            "values": {"closing_1": "100", "counted": "0"}, "entries": {}}})
        self.expect(409, path + "/cancel", cancel)
        cancel["draft_version"] = 1
        self.expect(200, path + "/cancel", cancel)
        self.expect(200, path + "/cancel", cancel | {"reason": "Retry"})
        self.assertTrue(self.expect(200, path + "/status")["cancelled"])
        self.expect(404, path + "/draft")
        self.expect(404, path + "/tills")
        self.expect(404, path + "/finish-work", {"action": "finish"})
        self.expect(404, f"/api/owner/shifts/{shift['id']}/close-from-draft", {})
        state = self.expect(200, root + "?mode=personal")
        self.assertIsNone(state["active"])
        self.assertEqual(setup, state["setup"])
        self.assertEqual(before, self.expect(200, "/api/owner/daily-report"))
        ops = self.expect(200, "/api/owner/business/operations")
        self.assertEqual(ops["pending_shifts"], [])
        record, = ops["cancelled_shifts"]
        self.assertEqual((record["id"], record["reason"], record["shift_slot"]), (shift["id"], "Wrong shift", 2))
        self.assertNotEqual(self.expect(200, root, opening)["id"], shift["id"])

    def test_cancel_mistaken_draft_requires_confirmation_and_preserves_audit(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"independent": True, "nozzle_ids": [1],
                            "openings": {"1": 100}})
        path = f"/api/manager/shifts/{shift['id']}"
        data = {"values": {"closing_1": "120", "counted": "200"},
                "entries": {"credits": [{"party": "Mistake", "amount": "123"}]}}
        self.expect(200, path + "/draft", {"version": 0, "data": data})
        cancel = {"reason": "Wrong shift", "draft_version": 1, "check_draft": True}
        self.assertEqual(self.expect(200, path + "/cancel", cancel),
                         {"cancelled": False, "needs_confirmation": True})
        self.expect(200, path + "/draft", {"version": 1, "data": data})
        cancel["confirm_mistake"] = True
        self.expect(409, path + "/cancel", cancel)
        self.expect(200, path + "/cancel", cancel | {"draft_version": 2})
        self.assertIsNone(self.expect(200, "/api/manager/shift?mode=personal")["active"])
        record, = self.expect(200, "/api/owner/business/operations")["cancelled_shifts"]
        self.assertIn(["Cash counted", "200"], record["draft_entries"])
        self.assertEqual(self.expect(200, "/api/owner/business/money")["pending_credits"], [])

    def test_cancellation_rejects_sales_payments_and_owner_credit(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"independent": True, "nozzle_ids": [1],
                            "openings": {"1": 100}, "opening_cash": 0})
        path = f"/api/manager/shifts/{shift['id']}"
        for version, values in enumerate([{"closing_1": "100.001"}, {"upi": "1"}, {"counted": "20"},
                                          {"testing_Petrol": "1"}, {"expenses": "1"}, {}]):
            if not values:
                self.expect(200, "/api/owner/shift-credit", {"action": "record", "shift_id": shift["id"],
                            "party": "Credit customer", "reference": "CREDIT-1", "amount": 15})
            self.expect(200, path + "/draft", {"version": version, "data": {"values": values, "entries": {}}})
            self.expect(409, path + "/cancel", {"reason": "Opened twice", "draft_version": version + 1})
        self.assertEqual(self.expect(200, "/api/manager/shift?mode=personal")["active"]["id"], shift["id"])

        self.expect(409, path + "/cancel", {"reason": "Wrong shift", "draft_version": 6, "confirm_mistake": True})

    @patch("whatsapp.urlopen")
    def test_scheduled_whatsapp(self, provider):
        import whatsapp
        from app import business_state, daily_owner_report
        provider.return_value.__enter__.return_value.read.return_value = b'{"messages":[{"id":"ok"}]}'
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"independent": True, "nozzle_ids": [1],
                            "openings": {"1": 100}, "opening_cash": 25})
        root = f"/api/manager/shifts/{shift['id']}"
        till = self.expect(200, root + "/tills")["mine"]
        self.expect(200, root + "/draft", {"version": 0, "data": {
            "values": {"closing_1": "105", "counted": "0", "upi": "450"}, "entries": {}}})
        self.expect(200, root + "/finish-work", {"action": "finish", "draft_version": 1, "till_version": till["version"]})
        env = dict(WHATSAPP_STATION_ID="1", WHATSAPP_TOKEN="test", WHATSAPP_GRAPH_VERSION="v23.0",
                   WHATSAPP_LANGUAGE="en", WHATSAPP_PHONE_ID="123", WHATSAPP_OWNER_PHONE="+919000000001",
                   WHATSAPP_HANDOFF_TEMPLATE="handoff", WHATSAPP_DAILY_TEMPLATE="daily",
                   WHATSAPP_OVERDUE_TEMPLATE="overdue", WHATSAPP_CUSTOMERS='{"Fleet":"+919000000002"}')
        with closing(open_db(self.database)) as db:
            db.isolation_level = None
            def run():
                whatsapp.dispatch(db, 1, env, self.now(), daily_owner_report, business_state)
            run()
            provider.assert_not_called()
            env["WHATSAPP_ENABLED"] = "1"
            run()
            run()
            provider.assert_called_once()
            self.assertEqual(json.loads(provider.call_args.args[0].data)["template"]["name"], "handoff")
            db.execute("INSERT INTO station_contacts(station_id,name,name_key,phone) VALUES(1,'Fleet','fleet','+919000000003')")
            def state(*args):
                return {"customers": [dict(customer_key="fleet", name="Fleet", balance=12000,
                                           due_date="2026-11-20", overdue=True)]}
            whatsapp.dispatch(db, 1, env, self.now(), daily_owner_report, state)
            provider.assert_called_once()
            db.execute("UPDATE station_contacts SET phone='+919000000002' WHERE name_key='fleet'")
            provider.side_effect = TimeoutError()
            for _ in range(2):
                whatsapp.dispatch(db, 1, env, self.now(), daily_owner_report, state)
            self.assertEqual(provider.call_count, 2)
            self.assertEqual(json.loads(provider.call_args.args[0].data)["to"], "919000000002")
            provider.side_effect = None
            self.now.return_value = "2026-11-23T10:00:00+05:30"
            run()
            self.assertEqual(provider.call_count, 2)  # Await station reconciliation.
            owner = root.replace("/manager/", "/owner/")
            meters = self.expect(200, owner + "/meters")
            result = self.expect(200, owner + "/close-from-draft", {
                "draft_version": meters["version"], "till_revision": meters["till_revision"]})
            run()
            run()
            self.assertEqual(provider.call_count, 3)
            template = json.loads(provider.call_args.args[0].data)["template"]
            self.assertEqual([p["text"] for p in template["components"][0]["parameters"]][-3:],
                             [f"₹{result['sales']/100:.2f}", "5.000 L", "0.000 L"])

    def test_personal_credit_is_handed_to_owner_once_and_kept_out_of_cash(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"independent": True, "nozzle_ids": [1],
                            "openings": {"1": 100}})
        root = f"/api/manager/shifts/{shift['id']}"
        owner = root.replace("/manager/", "/owner/")
        till = self.expect(200, root + "/tills")["mine"]
        self.assertEqual(till["opening_cash"], 0)
        finish = {"action": "finish", "draft_version": 1, "till_version": till["version"]}
        sales = [{"party": "Fleet A", "amount": "100.50"}, {"party": "", "amount": "25"}]
        data = {"values": {"closing_1": "105", "counted": "50", "upi": "200"},
                "entries": {"credits": sales}}
        self.expect(200, root + "/draft", {"version": 0, "data": data})
        self.expect(400, root + "/finish-work", finish)
        money = "/api/owner/business/money"
        self.assertEqual(self.expect(200, money)["pending_credits"], [])
        sales[1]["party"] = "Fleet B"
        self.expect(200, root + "/draft", {"version": 1, "data": data})
        for _ in range(2):
            self.expect(200, root + "/finish-work", finish | {"draft_version": 2})
        self.assertEqual(len(self.expect(200, money)["pending_credits"]), 2)
        meters = self.expect(200, owner + "/meters")
        report = self.expect(200, owner + "/close-from-draft", {
            "draft_version": meters["version"], "till_revision": meters["till_revision"]})
        self.assertEqual(report["collections"]["cash"], 5000)
        self.assertEqual(report["collections"]["credit"], 12550)
        daily = self.expect(200, "/api/owner/daily-report")
        self.assertEqual((daily["receipts"], daily["payments"]["credit"]), (25000, 12550))
        self.assertEqual(sorted(c["balance"] for c in self.expect(200, money)["customers"]), [2500, 10050])

    def test_personal_shift_submits_till_and_readings_together(self):
        self.login()
        shift = self.expect(200, "/api/manager/shift", {"independent": True, "nozzle_ids": [1],
                            "openings": {"1": 100}, "opening_cash": 25})
        root = f"/api/manager/shifts/{shift['id']}"
        owner = root.replace("/manager/", "/owner/")
        till = self.expect(200, root + "/tills")["mine"]
        finish = {"action": "finish", "draft_version": 1, "till_version": till["version"]}
        data = {"values": {"closing_1": "99", "testing_Petrol": "1", "counted": "0", "upi": "450"},
                "entries": {"expenses": [{"amount": "12", "note": "Station supplies"}]}}
        self.expect(200, root + "/draft", {"version": 0, "data": data})
        self.expect(400, root + "/finish-work", finish)
        self.assertEqual(self.expect(200, root + "/tills")["mine"], till)
        data["values"]["closing_1"] = "105"
        self.expect(200, root + "/draft", {"version": 1, "data": data})
        self.expect(409, root + "/finish-work", finish)
        finish["draft_version"] = 2
        self.expect(409, root + "/finish-work", finish | {"till_version": -1})
        self.assertTrue(self.expect(200, root + "/finish-work", finish)["closed"])
        self.assertTrue(self.expect(200, root + "/finish-work", finish)["closed"])
        self.expect(409, root + "/cancel", {"reason": "Too late", "draft_version": 2})
        self.assertIsNone(self.expect(200, "/api/manager/shift?mode=personal")["active"])
        meters = self.expect(200, owner + "/meters")
        report = self.expect(200, owner + "/close-from-draft", {
            "draft_version": meters["version"], "till_revision": meters["till_revision"]})
        self.assertEqual((report["opening_cash"], report["counted"], report["expenses"]), (2500, 0, 1200))
        self.assertEqual(len(report["entries"]["expenses"]), 1)
        self.assertIsNone(report["cash_difference"])
        self.assertIsNone(self.expect(200, "/api/owner/daily-report")["till"]["expected"])
        self.assertEqual(report["collections"]["upi"], 45000)
        self.assertEqual(self.expect(200, "/api/owner/daily-report")["litres"], 4000)

    def test_managers_start_the_next_shift_before_other_managers_or_owner_finish(self):
        self.login()
        root = "/api/manager/shift"
        first = self.expect(200, root, {"independent": True, "nozzle_ids": [1],
                                        "openings": {"1": 100}, "opening_cash": 25})
        credentials = {"identifier": "9000000003", "password": "AnotherManagerPass!"}
        self.expect(200, "/api/owner/managers", {"name": "Ravi Kumar", "phone": credentials["identifier"],
                                                "password": credentials["password"]})
        other = Browser(self.browser.application)
        self.assertEqual(other.request("/api/manager/login", credentials)[0], 200)
        other_values = {"independent": True, "opening_cash": 10, "nozzle_ids": [1], "openings": {"1": 100}}
        self.assertEqual(other.request(root, other_values)[0], 409)
        status, second = other.request(root, other_values | {"nozzle_ids": [2], "openings": {"2": 200}})
        self.assertEqual(status, 200, second)
        settings = self.expect(200, "/api/owner/settings")["setup"]["nozzles"]
        self.assertEqual([(n["opening"], n["opening_locked"]) for n in settings], [(100000, True), (200000, True)])
        self.expect(409, "/api/owner/settings", {"nozzle_openings": {"2": "202"}})
        first_path = f"/api/manager/shifts/{first['id']}"
        self.assertEqual(other.request(first_path + "/draft")[0], 404)
        self.expect(409, root, {"independent": True, "nozzle_ids": [1], "opening_cash": 25})
        self.expect(200, first_path + "/draft", {"version": 0, "data": {
            "values": {"closing_1": "105", "testing_1": "1.125", "testing_Diesel": "0", "upi": "20"}, "entries": {},
        }})
        till = self.expect(200, first_path + "/tills")
        self.expect(200, first_path + "/tills", {"action": "close", "version": till["mine"]["version"],
                                                "opening_cash": 25, "counted": 25})
        self.assertTrue(self.expect(200, first_path + "/finish-work", {"action": "finish", "draft_version": 1})["closed"])
        self.assertIsNone(self.expect(200, root + "?mode=personal")["active"])
        self.assertEqual(other.request(root + "?mode=personal")[1]["active"]["id"], second["id"])
        past = f"/api/manager/past-shifts/{first['id']}"
        self.assertEqual(self.expect(200, past)["fields"]["closing_1"]["value"], 105000)
        self.assertEqual(other.request(past)[0], 404)
        self.expect(200, past, {"field": "shift_note", "before": "", "value": "Meter book checked",
                                "reason": "Forgot to add the note before handing over"})
        next_shift = {"independent": True, "opening_cash": 0, "nozzle_ids": [1], "shift_slot": 2}
        self.expect(409, root, next_shift | {"opening_changes": {"1": {"previous": 100000, "reading": "104.125"}}})
        following = self.expect(200, root, next_shift | {
            "opening_changes": {"1": {"previous": 105000, "reading": "104.125"}},
        })
        self.assertEqual([(n["id"], n["opening"], n["carried"]) for n in following["nozzles"]], [(1, 104125, False)])
        owner_path = f"/api/owner/shifts/{first['id']}"
        pending = self.expect(200, "/api/owner/business/operations")["pending_shifts"]
        self.assertEqual([shift["id"] for shift in pending], [first["id"], second["id"], following["id"]])
        self.assertTrue(pending[0]["till_status"][0]["finished"])
        active = self.expect(200, "/api/owner/dashboard")["business"]["active_shifts"]
        self.assertEqual([item["handed_over"] for item in active], [True, False, False])
        self.assertEqual([item["id"] for item in self.expect(200, "/api/owner/daily-report")["pending"]], [first["id"]])
        self.expect(200, "/api/owner/shift-credit", {"action": "record", "shift_id": first["id"],
                    "party": "Credit customer", "reference": "FIRST-SHIFT", "amount": 15})
        meters = self.expect(200, owner_path + "/meters")
        report = self.expect(200, owner_path + "/close-from-draft", {
            "draft_version": meters["version"], "till_revision": meters["till_revision"],
        })
        self.assertEqual(report["nozzles"][0]["litres"], 5000)
        self.assertEqual(report["nozzles"][0]["closing"], 105000)
        self.assertEqual(report["nozzles"][0]["testing_fuel"], 1125)
        daily = self.expect(200, "/api/owner/daily-report")
        self.assertEqual(daily["testing_fuel"], 1125)
        self.assertEqual(daily["fuels"]["Petrol"]["testing_fuel"], 1125)
        self.assertEqual(daily["fuels"]["Diesel"]["testing_fuel"], 0)
        self.assertEqual(daily["shifts"][0]["fuels"]["Diesel"]["testing_fuel"], 0)
        self.assertEqual(report["collections"]["upi"], 2000)
        self.assertEqual(report["collections"]["credit"], 1500)
        self.assertEqual(self.expect(200, root + "?mode=personal")["active"]["id"], following["id"])

    def test_previous_shared_shift_handoff_survives_upgrade(self):
        self.login()
        root = "/api/manager/shift"
        shift = self.expect(200, root, {"opening_cash": 0, "allow_pending_openings": True,
                                        "nozzle_ids": [1], "openings": {"1": 100}})
        path = f"/api/manager/shifts/{shift['id']}"
        self.expect(200, path + "/draft", {"version": 0, "data": {
            "values": {"closing_1": "105"}, "entries": {},
        }})
        till = self.expect(200, path + "/tills")
        self.expect(200, path + "/tills", {"action": "close", "version": till["mine"]["version"],
                                          "opening_cash": 0, "counted": 0})
        self.assertFalse(self.expect(200, path + "/finish-work", {"action": "finish", "draft_version": 1})["closed"])
        self.browser.application = validator(create_app(self.database, env={}))
        self.assertIsNone(self.expect(200, root + "?mode=personal")["active"])
        next_shift = {"independent": True, "opening_cash": 0, "nozzle_ids": [1]}
        self.expect(400, root, next_shift)
        self.expect(400, root, next_shift | {"opening_changes": {"1": {"previous": 105000, "reading": ""}}})
        following = self.expect(200, root, next_shift | {
            "opening_changes": {"1": {"previous": 105000, "reading": "105"}},
        })
        nozzle = following["nozzles"][0]
        self.assertEqual((nozzle["opening"], nozzle["opening_source"], nozzle["carried"]), (105000, "manager", False))

    def test_finish_work_closes_a_complete_station_shift(self):
        self.login()
        root = "/api/manager/shift"
        shift = self.expect(200, root, {
            "openings": {"1": 100, "2": 200}, "opening_cash": 50, "nozzle_ids": [1, 2],
        })
        path = f"/api/manager/shifts/{shift['id']}"
        self.expect(200, path + "/draft", {"version": 0, "data": {
            "values": {"closing_1": "101", "closing_2": "202"}, "entries": {},
        }})
        finish = {"action": "finish", "draft_version": 1}
        self.expect(409, path + "/finish-work", finish)
        till = self.expect(200, path + "/tills")
        self.expect(200, path + "/tills", {"action": "close", "version": till["mine"]["version"],
                                          "opening_cash": 50, "counted": 50})
        self.expect(409, path + "/finish-work", finish | {"draft_version": 0})
        self.assertTrue(self.expect(200, path + "/finish-work", finish)["closed"])
        self.assertTrue(self.expect(200, path + "/finish-work", finish)["closed"])
        self.assertIsNone(self.expect(200, root)["active"])
        report = self.expect(200, "/api/owner/daily-report")
        self.assertEqual([row["id"] for row in report["shifts"]], [shift["id"]])
        following = self.expect(200, root, {"opening_cash": 0, "nozzle_ids": [1, 2]})
        self.assertEqual([row["opening"] for row in following["nozzles"]], [101000, 202000])

    def test_independent_tills_lock_and_reconcile_one_station_shift(self):
        self.login()
        credentials = {"identifier": "9000000003", "password": "AnotherManagerPass!"}
        self.expect(200, "/api/owner/managers", {"name": "Ravi Kumar", "phone": credentials["identifier"],
                                                "password": credentials["password"]})
        other = Browser(self.browser.application)
        self.assertEqual(other.request("/api/manager/login", credentials)[0], 200)
        shift = self.expect(200, "/api/manager/shift", {"openings": {"1": 100, "2": 200}, "opening_cash": 100})
        self.assertTrue(shift["per_till"])
        root = f"/api/manager/shifts/{shift['id']}"
        tills = root + "/tills"
        opening_a = self.expect(200, tills)
        code, opening_b = other.request(tills, {"action": "open", "opening_cash": 200})
        self.assertEqual(code, 200, opening_b)
        self.assertEqual(opening_b["open_count"], 2)
        self.assertEqual(opening_b["mine"]["manager"], "Ravi Kumar")
        self.assertNotIn("tills", opening_b)

        closing = {"closings": {"1": 110, "2": 210}, "collections": {"upi": 100}, "till_revision": opening_b["revision"]}
        self.expect(409, root + "/submit", closing)
        self.expect(400, root + "/draft", {"version": 0, "data": {"values": {"cash": "2"}, "entries": {}}})
        a = {"action": "close", "version": opening_a["mine"]["version"], "opening_cash": 100, "cash": 500,
             "counted": 545, "entries": {"expenses": [{"amount": 50, "note": "Cleaning", "reference": "EXP-1"}]}}
        b = {"action": "close", "version": opening_b["mine"]["version"], "opening_cash": 200,
             "cash": 250, "expenses": 10, "counted": 445}
        with ThreadPoolExecutor(max_workers=2) as executor:
            closing_a = executor.submit(self.browser.request, tills, a)
            closing_b = executor.submit(other.request, tills, b)
            self.assertEqual(closing_a.result()[0], 200)
            self.assertEqual(closing_b.result()[0], 200)
        self.expect(409, tills, a)
        self.expect(409, root + "/submit", closing)
        state = self.expect(200, tills)
        self.assertEqual(state["open_count"], 0)
        self.assertEqual(state["totals"]["counted"], 99000)
        self.assertEqual(state["totals"]["cash_difference"], 0)
        self.expect(200, root + "/submit", closing | {"till_revision": state["revision"]})
        self.expect(409, tills, {"action": "open", "opening_cash": 100})

        daily = self.expect(200, "/api/owner/daily-report")
        self.assertEqual(daily["till"], {"opening_cash": 30000, "expenses": 6000, "expected": 99000,
                         "counted": 99000, "cash_difference": 0, "shortage": 500, "overage": 500})
        drawers = daily["shifts"][0]["tills"]
        self.assertEqual([(t["manager"], t["cash_difference"]) for t in drawers],
                         [("Asha Patil", -500), ("Ravi Kumar", 500)])
        business = self.expect(200, "/api/owner/business")
        self.assertEqual([s["expected"] for s in business["settlements"] if s["method"] == "cash"], [69000])
        self.assertEqual(len([e for e in business["exceptions"] if e["kind"] == "Till cash difference"]), 2)

        path = f"/api/owner/shifts/{shift['id']}"
        report = self.expect(200, path)
        corrected = self.expect(200, path + "/revise", {
            "closings": closing["closings"], "collections": closing["collections"], "expected_version": report["version"],
            "correction_reason": "Recounted till", "till_corrections": {str(drawers[0]["manager_id"]): {"counted": 550}},
        })
        self.assertEqual(corrected["cash_difference"], 500)
        self.assertEqual(corrected["tills"][0]["entries"]["expenses"][0]["reference"], "EXP-1")
        self.assertEqual(len(corrected["revisions"]), 1)

    def test_nozzle_rename_preserves_meter_history_and_applies_to_next_shift(self):
        self.login()
        settings = "/api/owner/settings"
        self.expect(404, "/api/manager/settings", {"rename_nozzle": {"id": 1, "code": "Pump 1"}})
        self.expect(400, settings, {"rename_nozzle": {"id": 1, "code": "  "}})
        self.expect(409, settings, {"rename_nozzle": {"id": 1, "code": "d-01"}})
        self.expect(404, settings, {"rename_nozzle": {"id": 999, "code": "Pump 1"}})
        self.expect(404, "/api/manager/settings", {"machine": {"name": "M3"}})
        self.expect(200, settings, {"machine": {"name": " M3 "}})
        self.expect(409, settings, {"machine": {"name": "m3"}})
        self.expect(200, settings, {"machine": {"name": "M4"}})
        machines = {m["name"]: m["id"] for m in self.expect(200, settings)["setup"]["machines"]}
        self.expect(400, settings, {"nozzle": {"code": "Reject me", "fuel": "Petrol", "machine_id": 999}})
        self.expect(200, settings, {"nozzle_openings": {"1": "100.125"}})
        self.expect(200, settings, {"rename_nozzle": {"id": 1, "code": " Petrol 1 ", "machine_id": machines["M3"]}})
        first = self.expect(200, "/api/manager/shift", {"openings": {"2": 200}})
        self.assertEqual((first["nozzles"][0]["id"], first["nozzles"][0]["code"], first["nozzles"][0]["opening"]),
                         (1, "Petrol 1", 100125))
        self.assertEqual(first["nozzles"][0]["machine_name"], "M3")
        self.expect(200, settings, {"rename_nozzle": {"id": 1, "code": "Main Petrol", "machine_id": machines["M4"]}})
        active = self.expect(200, "/api/manager/shift")["active"]["nozzles"][0]
        self.assertEqual((active["code"], active["machine_name"]), ("Petrol 1", "M3"))
        self.expect(200, f"/api/manager/shifts/{first['id']}/submit",
                    {"closings": {"1": "110.125", "2": 210}, "collections": {}, "counted": 0})
        report = self.expect(200, f"/api/owner/shifts/{first['id']}")
        self.assertEqual((report["nozzles"][0]["code"], report["nozzles"][0]["litres"]), ("Petrol 1", 10000))
        next_shift = self.expect(200, "/api/manager/shift", {})
        self.assertEqual((next_shift["nozzles"][0]["id"], next_shift["nozzles"][0]["code"], next_shift["nozzles"][0]["opening"]),
                         (1, "Main Petrol", 110125))
        self.assertEqual(next_shift["nozzles"][0]["machine_name"], "M4")

    def test_removing_nozzles_keeps_open_shift_and_report_readings(self):
        self.login()
        settings = "/api/owner/settings"
        self.expect(200, settings, {"nozzle": {"code": "M2-P01", "fuel": "Petrol"}})
        shift = self.expect(200, "/api/manager/shift", {"openings": {"1": 288, "2": 355, "3": 400}})
        self.expect(404, "/api/manager/settings", {"remove_nozzle": 1})
        self.expect(404, settings, {"remove_nozzle": 999})
        for ident in (1, 2, 1):
            self.expect(200, settings, {"remove_nozzle": ident})
        active_codes = [n["code"] for n in self.expect(200, settings)["setup"]["nozzles"]]
        self.assertEqual(active_codes, ["M2-P01"])
        self.expect(200, f"/api/manager/shifts/{shift['id']}/submit",
                    {"closings": {"1": 290, "2": 360, "3": 405}, "collections": {}, "counted": 0})
        report = self.expect(200, f"/api/owner/shifts/{shift['id']}")
        self.assertEqual([(n["code"], n["litres"]) for n in report["nozzles"]],
                         [("P-01", 2000), ("D-01", 5000), ("M2-P01", 5000)])
        next_shift = self.expect(200, "/api/manager/shift", {})
        self.assertEqual([(n["code"], n["opening"]) for n in next_shift["nozzles"]], [("M2-P01", 405000)])

    def test_daily_report_payment_reconciliation_and_stock_carry_forward(self):
        self.login()
        first = self.expect(200, "/api/manager/shift", {"openings": {"1": "100", "2": "200"}})
        self.expect(200, f"/api/manager/shifts/{first['id']}/submit", {
            "closings": {"1": "110", "2": "210"}, "deliveries": {"Petrol": "100", "Diesel": "50"},
            "collections": {"cash": "1000", "upi": "400", "card": "568"},
            "expenses": "50", "counted": "940", "physical": {"Petrol": "8088"}, "expense_note": "Cleaning",
        })
        self.expect(200, f"/api/owner/shifts/{first['id']}/review", {"note": "Cash checked"})
        second = self.expect(200, "/api/manager/shift", {})
        self.expect(200, f"/api/manager/shifts/{second['id']}/submit", {
            "closings": {"1": "120", "2": "220"}, "collections": {"cash": "500", "upi": "1000", "card": "400"},
            "counted": "510",
        })
        self.now.return_value = "2026-11-23T09:00:00+05:30"
        outside = self.expect(200, "/api/manager/shift", {})
        self.expect(200, f"/api/manager/shifts/{outside['id']}/submit", {
            "closings": {"1": "125", "2": "220"}, "collections": {"cash": "522.50"}, "counted": "522.50",
        })
        response = self.expect(200, "/api/owner/daily-report?date=2026-11-22")
        self.assertEqual(response["payments"], {"cash": 150000, "upi": 140000, "card": 96800, "credit": 0})
        self.assertEqual((response["sales"], response["receipts"], response["accounted"], response["sales_difference"]),
                         (393600, 386800, 386800, -6800))
        self.assertEqual(response["till"], {"opening_cash": 0, "expenses": 5000, "expected": 145000, "counted": 145000,
                                           "cash_difference": 0, "shortage": 1000, "overage": 1000})
        self.assertEqual(response["nozzles"][0], {
            "code": "P-01", "fuel": "Petrol", "opening": 100000, "closing": 120000, "litres": 20000, "testing_fuel": 0,
        })
        petrol = response["fuels"]["Petrol"]
        self.assertEqual((petrol["opening_stock"], petrol["delivery"], petrol["closing_stock"]),
                         (8000000, 100000, 8080000))
        self.assertEqual(petrol["physical"], {
            "litres": 8088000, "shift_id": first["id"], "submitted_at": "2026-11-22T10:00:00+05:30",
            "book_at_reading": 8090000, "difference": -2000,
        })
        self.assertEqual([shift["id"] for shift in response["shifts"]], [first["id"], second["id"]])
        first_detail, second_detail = response["shifts"]
        self.assertEqual(first_detail["fuels"]["Petrol"]["delivery"], 100000)
        self.assertEqual(second_detail["litres"], 20000)
        self.assertEqual(first_detail["nozzles"][0]["closing"], second_detail["nozzles"][0]["opening"])
        self.assertEqual(second_detail["nozzles"][0]["closing"], 120000)
        self.assertEqual(response["shifts"][0]["review_note"], "Cash checked")
        self.assertEqual(response["shifts"][0]["expense_note"], "Cleaning")
        next_day = self.expect(200, "/api/owner/daily-report")
        self.assertEqual(next_day["fuels"]["Petrol"]["opening_stock"], 8080000)
        self.assertEqual(next_day["fuels"]["Petrol"]["closing_stock"], 8075000)
        self.assertIsNone(next_day["fuels"]["Petrol"]["physical"])
        self.assertEqual([shift["id"] for shift in next_day["shifts"]], [outside["id"]])
        empty = self.expect(200, "/api/owner/daily-report?date=2026-11-24")
        self.assertEqual(empty["shifts"], [])
        self.assertEqual(empty["fuels"]["Petrol"]["opening_stock"], 8075000)
        self.expect(400, "/api/owner/daily-report?date=2026-11-31")
        self.expect(404, "/api/manager/daily-report")

    def test_actual_daily_sales_use_each_fuels_testing_and_shift_rate(self):
        self.login()
        first = self.expect(200, "/api/manager/shift", {"openings": {"1": 100, "2": 200}})
        self.expect(200, f"/api/manager/shifts/{first['id']}/submit", {
            "closings": {"1": 110, "2": 210}, "testing_fuel": {"1": "1.125", "2": "1.5"},
            "collections": {"cash": 0, "upi": 2000}, "counted": 0,
        })
        self.expect(200, "/api/owner/settings", {"rates": {"Petrol": "110", "Diesel": "100"}})
        second = self.expect(200, "/api/manager/shift", {})
        self.expect(400, f"/api/manager/shifts/{second['id']}/submit", {
            "closings": {"1": 120, "2": 220}, "testing_fuel": {"Diesel": "11"},
            "collections": {"cash": 0}, "counted": 0,
        })
        self.expect(200, f"/api/manager/shifts/{second['id']}/submit", {
            "closings": {"1": 120, "2": 220}, "testing_fuel": {"Petrol": "2.125", "Diesel": "10"},
            "collections": {"cash": 0}, "counted": 0,
        })
        report = self.expect(200, "/api/owner/daily-report")
        self.assertEqual((report["litres"], report["sales"], report["sales_difference"]), (25250, 257824, -57824))
        petrol, diesel = (report["fuels"][fuel] for fuel in ("Petrol", "Diesel"))
        self.assertEqual((petrol["meter_litres"], petrol["litres"], petrol["sales"]), (20000, 16750, 179369))
        self.assertEqual((diesel["meter_litres"], diesel["litres"], diesel["sales"]), (20000, 8500, 78455))
        self.assertEqual(petrol["closing_stock"], petrol["opening_stock"] - 20000)
        self.assertEqual(report["nozzles"][0]["litres"], 20000)
        first_detail, second_detail = report["shifts"]
        self.assertEqual((first_detail["sales"], first_detail["collection_difference"]), (171199, 28801))
        self.assertEqual((second_detail["sales"], second_detail["collection_difference"]), (86625, -86625))
        self.assertEqual(second_detail["fuels"]["Diesel"]["litres"], 0)
        dashboard = self.expect(200, "/api/owner/dashboard")
        self.assertEqual(dashboard["rates"]["Petrol"], [11000, 10450])
        self.assertEqual(sum(f["sales"] for f in dashboard["daily"].values()), report["sales"])

    def test_excess_testing_requires_correction_before_reconciling(self):
        self.login()
        self.expect(200, "/api/manager/shift", {"openings":{"1":100,"2":200}, "opening_cash":0})
        path = "/api/manager/shifts/1"
        self.expect(200, path + "/draft", {"version":0, "data":{
            "values":{"closing_1":"103", "closing_2":"200", "testing_Petrol":"4"}, "entries":{}}})
        till = self.expect(200, path + "/tills")["mine"]
        self.expect(200, path + "/tills", {"version":till["version"], "action":"close",
                    "opening_cash":0, "cash_from_count":True, "counted":0})
        owner = "/api/owner/shifts/1"
        meters = self.expect(200, owner + "/meters")
        body = {"draft_version":meters["version"], "till_revision":meters["till_revision"]}
        self.expect(400, owner + "/close-from-draft", body)
        self.expect(400, owner + "/close-from-draft", body | {"testing_corrections":{"Diesel":"0"}})
        result = self.expect(200, owner + "/close-from-draft", body | {"testing_corrections":{"Petrol":"1"}})
        self.assertEqual(result["fuels"]["Petrol"]["original_testing_fuel"], 4000)
        self.assertEqual(result["fuels"]["Petrol"]["sold_litres"], 2000)

    def test_owner_totals_agree_after_testing_and_fleet_payments(self):
        self.login()
        self.expect(200, "/api/owner/settings", {"rates": {"Petrol": 100, "Diesel": 90}})
        for i in (1, 2):
            self.expect(200, "/api/manager/shift", {"openings": {"1": 100, "2": 200}} if i == 1 else {})
            self.expect(200, f"/api/manager/shifts/{i}/submit", {
                "closings": {"1": 100 + i*10, "2": 200 + i*10}, "counted": 0,
                "testing_fuel": {"Petrol": 2-i, "Diesel": 2-i},
                "collections": {"upi": 1710 if i == 1 else 1500},
                "fleet_payments": {} if i == 1 else {"hp_pay": 200, "dt_plus": 200}})
        daily = self.expect(200, "/api/owner/daily-report")
        self.assertEqual((daily["sales"], daily["litres"], daily["sales_difference"]), (361000, 38000, 0))
        dashboard = self.expect(200, "/api/owner/dashboard")
        self.assertEqual(sum(s["sales"] for s in dashboard["shifts"]), 361000)
        issues = self.expect(200, "/api/owner/business/exceptions")["exceptions"]
        self.assertFalse(any(i["kind"] == "Collection difference" for i in issues))
        auto = self.expect(200, "/api/owner/automation/summary?date=2026-11-22")
        self.assertEqual(sum(auto["payments"].values()), 361000)
        bank = self.expect(200, "/api/owner/business/banking")
        self.assertEqual(sum(s["remaining"] for s in bank["settlements"]), 361000)
        self.expect(200, "/api/owner/bank-records", {"source":"shift:2", "method":"hp_pay",
                    "amount":199, "fees":1, "bank_date":"2026-11-22", "reference":"HP settlement"})
        ledger = self.expect(200, "/api/owner/business/ledger")["financial"]
        balances = {r["code"]:r["debit"]-r["credit"] for r in ledger["trial"]}
        self.assertEqual([balances[c] for c in ("4000", "9000", "1040", "1050")], [-361000, 0, 0, 20000])

    def test_original_email_accounts_survive_schema_update(self):
        with closing(open_db(self.database)) as db:
            db.execute("ALTER TABLE users RENAME COLUMN login_id TO email")
        self.browser = Browser(create_app(self.database, env={}))
        self.login()

    def test_uploaded_bills_are_private_to_the_uploader_and_station_owner(self):
        self.login()
        raw = b"%PDF-1.7\n%%EOF"
        data = {"filename": "Supplier bill.pdf", "file": base64.b64encode(raw).decode()}
        self.expect(400, "/api/manager/bills", data | {"file": base64.b64encode(b"<html>").decode()})
        self.expect(403, "/api/owner/bills", data)
        uploaded = self.expect(200, "/api/manager/bills", data)
        self.assertFalse(uploaded["already_sent"])
        self.assertTrue(self.expect(200, "/api/manager/bills", data)["already_sent"])
        bill = uploaded["bill"]
        self.assertEqual(self.expect(200, "/api/owner/bills")["bills"], [bill])
        self.assertEqual(self.expect(200, "/api/manager/bills")["bills"], [bill])
        file_path = f"/api/owner/bills/{bill['id']}/file"
        self.assertEqual(self.expect(200, file_path), raw)
        self.assertEqual(self.browser.response_headers[file_path]["Content-Type"], "application/pdf")
        self.assertEqual(self.browser.response_headers[file_path]["Cache-Control"], "no-store")
        self.expect(401, file_path, cookie="")
        self.expect(403, file_path, origin="https://elsewhere.test")

        password = "OtherManager-2026!"
        self.expect(200, "/api/owner/managers", {"name": "Another manager", "phone": "9000000002", "password": password})
        other = Browser(self.browser.application)
        self.assertEqual(other.request("/api/manager/login", {"identifier": "9000000002", "password": password})[0], 200)
        self.assertEqual(other.request("/api/manager/bills")[1]["bills"], [])
        self.assertEqual(other.request(file_path.replace("/owner/", "/manager/"))[0], 404)

        with closing(open_db(self.database)) as db, db:
            db.execute("INSERT INTO stations VALUES (2, 'Other Station', 'OTHER')")
            db.execute("UPDATE users SET station_id = 2 WHERE role = 'owner'")
        self.assertEqual(self.expect(200, "/api/owner/bills")["bills"], [])
        self.expect(404, file_path)

    def test_station_and_role_access(self):
        self.login()
        self.expect(403, "/api/owner/dashboard",
                    cookie=self.browser.cookies["manager"].replace("pm_manager=", "pm_owner="))
        shift = self.expect(200, "/api/manager/shift", {"openings": {"1": 0, "2": 0}})
        self.expect(200, f"/api/manager/shifts/{shift['id']}/submit",
                    {"closings": {"1": 0, "2": 0}, "collections": {}, "counted": 0})
        with closing(open_db(self.database)) as db, db:
            db.execute("INSERT INTO stations VALUES (2, 'Other Fictional Station', 'OTHER')")
            db.execute("INSERT INTO fuels SELECT 2, fuel, rate, opening_stock FROM fuels WHERE station_id = 1")
            db.execute("UPDATE users SET station_id = 2 WHERE role = 'owner'")
        self.expect(404, "/api/owner/settings", {"rename_nozzle": {"id": 1, "code": "Other station"}})
        self.expect(404, f"/api/owner/shifts/{shift['id']}")
        self.expect(404, f"/api/owner/shifts/{shift['id']}/review", {"note": "Invalid station"})
        self.assertEqual(self.expect(200, "/api/owner/dashboard")["shifts"], [])
        self.assertEqual(self.expect(200, "/api/owner/daily-report")["shifts"], [])
        self.expect(200, "/api/owner/logout", {})
        self.expect(401, "/api/owner/dashboard")


class HostedTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "petroleum.sqlite3"
        self.env = {
            "RENDER": "true",
            "TURSO_DATABASE_URL": "libsql://pump-example.turso.io",
            "TURSO_AUTH_TOKEN": "test-only-token",
        }

        self.pipeline_count = 0
        database_path = self.database
        test = self

        class PipelineServer:
            def __init__(self, host, timeout):
                test.assertEqual(host, "pump-example.turso.io")
                self.sock = None
                self.timeout = timeout
                self.db = sqlite3.connect(database_path, isolation_level=None)
                self.baton = None
                test.addCleanup(self.db.close)

            def request(self, method, path, body, headers):
                test.pipeline_count += 1
                test.assertEqual((method, path), ("POST", "/v2/pipeline"))
                test.assertEqual(headers["Authorization"], "Bearer test-only-token")
                request = json.loads(body)
                test.assertEqual(request["baton"], self.baton)
                results = []
                for operation in request["requests"]:
                    if operation["type"] == "close":
                        self.db.close()
                        self.baton = None
                        results.append({"type": "ok", "response": {"type": "close"}})
                        break
                    statement = operation["stmt"]
                    params = [
                        int(arg["value"]) if arg["type"] == "integer" else arg.get("value")
                        for arg in statement["args"]
                    ]
                    try:
                        cursor = self.db.execute(statement["sql"], params)
                        rows = cursor.fetchall()
                    except sqlite3.Error as error:
                        results.append({"type": "error", "error": {"code": error.sqlite_errorname}})
                        continue
                    results.append({"type": "ok", "response": {"type": "execute", "result": {
                        "cols": [{"name": column[0]} for column in cursor.description or ()],
                        "rows": [[encode_arg(value) for value in row] for row in rows],
                    }}})
                else:
                    self.baton = "next:" + (self.baton or "")
                self.payload = {"baton": self.baton, "base_url": None, "results": results}

            def getresponse(self):
                response = io.BytesIO(json.dumps(self.payload).encode())
                response.status = 200
                return response

            def close(self):
                self.db.close()

        transport = patch("database.HTTPSConnection", PipelineServer)
        self.addCleanup(transport.stop)
        transport.start()

    def test_hosted_mfa_enrollment_and_recovery_survive_restart(self):
        from cryptography.fernet import Fernet
        from mfa import totp
        env = self.env | {"MFA_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        database = TursoDatabase.from_env(env, required=True)
        setup_owner(database, env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=env), "pump.onrender.com", "https://pump.onrender.com")
        credentials = {"identifier": "9000000001", "password": "OwnerFixture-2026!"}
        login = "/api/owner/login"
        self.assertEqual(browser.request(login, credentials)[0], 200)
        from time import time
        current = int(time())
        with patch("mfa.time", return_value=current):
            status, setup = browser.request("/api/owner/mfa/setup", {"password": credentials["password"]})
            self.assertEqual(status, 200, setup)
            code = totp(setup["setup_key"], current // 30)
            status, enabled = browser.request("/api/owner/mfa/enable", {"code": code})
            self.assertEqual(status, 200, enabled)
        restarted = Browser(create_app(env=env), "pump.onrender.com", "https://pump.onrender.com")
        self.assertEqual(restarted.request(login, credentials), (200, {"mfa_required": True}))
        self.assertEqual(restarted.request("/api/owner/session")[0], 401)
        recovery = credentials | {"code": enabled["recovery_codes"][0]}
        self.assertEqual(restarted.request(login, recovery)[0], 200)
        self.assertEqual(restarted.request(login, recovery)[0], 422)

    def test_hosted_origin_allowlist_and_security_headers(self):
        env = self.env | {"RENDER_EXTERNAL_URL": "https://pump.onrender.com",
                          "PUBLIC_APP_URL": "https://station.example.com"}
        app = create_app(env=env)
        invalid = Browser(app, "other.example.com", "https://other.example.com")
        self.assertEqual(invalid.request("/owner")[0], 400)
        self.assertEqual(invalid.request("/healthz")[0], 200)
        for host in ("pump.onrender.com", "station.example.com"):
            browser = Browser(app, host, "https://" + host)
            self.assertEqual(browser.request("/owner")[0], 200)
            self.assertEqual(browser.response_headers["/owner"]["Strict-Transport-Security"], "max-age=31536000")

    def test_authenticated_screen_reads_use_two_database_requests(self):
        env = self.env
        database = TursoDatabase.from_env(env, required=True)
        setup_owner(database, env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=env), "pump.onrender.com", "https://pump.onrender.com")
        self.assertEqual(browser.request("/api/owner/login", {"identifier": "9000000001", "password": "OwnerFixture-2026!"})[0], 200)
        for path in ("/api/owner/dashboard", "/api/owner/daily-report", "/api/owner/settings", "/api/owner/business/operations", "/api/owner/payroll", "/api/owner/payables"):
            before = self.pipeline_count
            status, data = browser.request(path)
            self.assertEqual((status, self.pipeline_count - before), (200, 2), path)
            if path in ("/api/owner/dashboard", "/api/owner/daily-report"):
                self.assertEqual(data["session"]["role"], "owner")
                self.assertNotIn("password_hash", data["session"])
        self.assertEqual(browser.request("/api/owner/managers", {
            "name": "Test Manager", "phone": "9000000002", "password": "ManagerFixture-2026!",
        })[0], 200)
        self.assertEqual(browser.request("/api/manager/login", {"identifier": "9000000002", "password": "ManagerFixture-2026!"})[0], 200)
        before = self.pipeline_count
        status, data = browser.request("/api/manager/shift")
        self.assertEqual((status, self.pipeline_count - before), (200, 2))
        self.assertEqual(data["session"]["role"], "manager")

    def test_database_timeout_returns_json_and_keeps_health_responding(self):
        browser = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        with patch("database.HTTPSConnection.request", side_effect=TimeoutError), self.assertLogs(level="WARNING"):
            self.assertEqual(browser.request("/api/owner/session")[0], 401)
            self.assertEqual(browser.request("/api/owner/login", {"identifier": "probe", "password": "probe"}),
                             (503, {"error": "Database temporarily unavailable. Please try again."}))
            self.assertEqual(browser.request("/healthz"), (200, {"ok": True}))

    def test_configure_hosted_station_and_reopen_database(self):
        env = self.env
        owner = {"identifier": "9000000001", "password": "OwnerFixture-2026!"}
        manager = {"identifier": "9000000002", "password": "ManagerFixture-2026!"}
        browser = Browser(create_app(env=env), "pump.onrender.com", "https://pump.onrender.com")
        self.assertEqual(browser.request("/healthz"), (200, {"ok": True}))
        self.assertEqual(browser.request("/api/owner/login", owner)[0], 401)
        database = TursoDatabase.from_env(env, required=True)
        with self.assertRaisesRegex(RuntimeError, "15–200 characters"):
            setup_owner(database, env, owner["identifier"], "TestOw")
        setup_owner(database, env, "+91 90000 00001", owner["password"])
        with self.assertRaisesRegex(RuntimeError, "An owner already exists"):
            setup_owner(database, env, "9000000003", "Different-test-password")
        self.assertNotIn(b'demo-mode', browser.request("/manager")[1])
        self.assertEqual(browser.request("/api/owner/login", owner, origin="https://unrelated.test")[0], 403)
        self.assertEqual(browser.request("/api/owner/login", owner, origin="http://pump.onrender.com")[0], 403)
        self.assertEqual(browser.request("/api/owner/login", owner)[0], 200)
        self.assertIn("; Secure", browser.set_cookies["owner"])
        self.assertEqual(browser.request("/api/owner/managers"), (200, []))
        self.assertEqual(browser.request("/api/manager/login", manager)[0], 401)
        new_manager = {"name": "Test Manager", "phone": "+91-90000-00002", "password": manager["password"]}
        self.assertEqual(browser.request("/api/owner/managers", new_manager | {"password": "TestMg"})[0], 400)
        status, created = browser.request("/api/owner/managers", new_manager)
        self.assertEqual((status, created), (200, {"name": "Test Manager", "login_id": "+919000000002"}))
        self.assertEqual(browser.request("/api/owner/managers", new_manager | {"phone": manager["identifier"]})[0], 409)
        self.assertEqual(browser.request("/api/owner/managers", new_manager | {"phone": owner["identifier"]})[0], 409)
        self.assertEqual(browser.request("/api/manager/login", manager)[0], 200)
        self.assertEqual(browser.request("/api/manager/managers", new_manager)[0], 404)
        self.assertEqual(browser.request("/api/owner/managers", new_manager,
                                         cookie=browser.cookies["manager"].replace("pm_manager", "pm_owner"))[0], 403)
        openings = {"openings": {"1": "100", "2": "200"}}
        self.assertEqual(browser.request("/api/manager/shift", openings)[0], 409)
        self.assertEqual(browser.request("/api/owner/settings", {"rates": {"Petrol": "105", "Diesel": "90"}})[0], 200)
        self.assertEqual(browser.request("/api/owner/settings", {"nozzle": {"code": "P-01", "fuel": "Petrol"}})[0], 409)
        self.assertEqual(browser.request("/api/owner/settings", {"opening_stock": {"Petrol": "1000", "Diesel": "2000"}})[0], 200)
        status, shift = browser.request("/api/manager/shift", openings)
        self.assertEqual(status, 200)
        self.assertEqual(browser.request(f"/api/manager/shifts/{shift['id']}/submit", {
            "closings": {"1": "120", "2": "210"}, "collections": {"cash": "3000"}, "counted": "3000",
        })[0], 200)
        restarted = Browser(create_app(env=self.env),
                            "pump.onrender.com", "https://pump.onrender.com")
        restarted.cookies = browser.cookies.copy()
        self.assertEqual(restarted.request(f"/api/owner/shifts/{shift['id']}")[1]["sales"], 300000)
        status, daily = restarted.request("/api/owner/daily-report")
        self.assertEqual((status, daily["receipts"]), (200, 300000))
        self.assertEqual(restarted.request("/api/owner/logout", {})[0], 200)
        self.assertIn("; Secure", restarted.set_cookies["owner"])
        self.assertEqual(restarted.request("/api/owner/dashboard")[0], 401)

    def test_hosted_owner_business_controls_persist(self):
        database = TursoDatabase.from_env(self.env, required=True)
        setup_owner(database, self.env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        def request(path, data=None):
            status, body = browser.request(path, data)
            self.assertEqual(status, 200, body)
            return body
        request("/api/owner/login", {"identifier":"9000000001", "password":"OwnerFixture-2026!"})
        request("/api/owner/managers", {"name":"Hosted Manager", "phone":"9000000002", "password":"ManagerFixture-2026!"})
        request("/api/owner/settings", {"rates":{"Petrol":"100", "Diesel":"90"}})
        request("/api/owner/tanks", {"fuel":"Petrol", "capacity":"10000", "low_level":"1000"})
        request("/api/manager/login", {"identifier":"9000000002", "password":"ManagerFixture-2026!"})
        shift = request("/api/manager/shift", {"openings":{"1":0,"2":0}})
        request(f"/api/owner/shifts/{shift['id']}/submit", {
            "closings":{"1":1,"2":0}, "collections":{"upi":50}, "counted":0,
            "entries":{"payments":[{"method":"credit","amount":50,"party":"Hosted Fleet"}]},
        })
        request("/api/owner/repayments", {"customer_key":"hosted fleet", "amount":10, "method":"bank", "paid_on":shift["business_date"], "reference":"HOSTED-R"})
        request("/api/owner/bank-records", {"source":f"shift:{shift['id']}", "method":"upi", "amount":49, "fees":1, "bank_date":shift["business_date"], "reference":"HOSTED-B"})
        request(f"/api/owner/shifts/{shift['id']}/corrections", {"reason":"Confirm reference"})
        restarted = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        restarted.cookies = browser.cookies.copy()
        status, state = restarted.request("/api/owner/business")
        self.assertEqual(status, 200, state)
        self.assertEqual(state["customers"][0]["balance"], 4000)
        self.assertEqual(state["settlements"][0]["remaining"], 0)
        self.assertEqual(state["tanks"]["Petrol"]["capacity"], 10000000)
        self.assertEqual(state["corrections"][0]["reason"], "Confirm reference")
        status, account = restarted.request("/api/owner/business/ledger?as_of=" + shift["business_date"])
        self.assertEqual(status, 200, account)
        financial = account["financial"]
        self.assertEqual(financial["total_debit"], financial["total_credit"])
        trial = {line["code"]: line for line in financial["trial"]}
        self.assertEqual((trial["1100"]["debit"], trial["1010"]["debit"], trial["5300"]["debit"]), (4000, 5900, 100))

    def test_hosted_automation_batches_and_approvals(self):
        database = TursoDatabase.from_env(self.env, required=True)
        setup_owner(database, self.env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        def request(path, data=None):
            status, body = browser.request('/api/owner' + path, data)
            self.assertEqual(status, 200, body)
            return body
        request('/login', {'identifier':'9000000001','password':'OwnerFixture-2026!'})
        request('/payroll/staff', {'name':'Staff','code':'S1','monthly_salary':10000})
        request('/automation/rules', {'kind':'salary','name':'Monthly payroll','start_month':'2026-11','run_day':1,'due_day':28})
        draft=request('/automation')['drafts'][0]
        request('/automation/drafts', {'id':draft['id'],'action':'approve'})
        self.assertEqual(request('/payroll')['salaries'][0]['amount'],1000000)
        rows=[{'date':'2026-11-22','reference':'B-'+str(i),'amount':'1.00'} for i in range(600)]
        self.pipeline_count=0
        imported=request('/automation/imports', {'kind':'bank','rows':rows})
        self.assertEqual(imported['created'],600)
        self.assertLess(self.pipeline_count,12)
        self.assertEqual(request('/automation/imports', {'kind':'bank','rows':rows})['skipped'],600)
        restarted=Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        restarted.cookies=browser.cookies.copy()
        state=restarted.request('/api/owner/automation')[1]
        before = self.pipeline_count
        status, refreshed = restarted.request('/api/owner/automation')
        self.assertEqual(status, 200)
        self.assertLessEqual(self.pipeline_count - before, 3)
        self.assertEqual(refreshed['last_run'], state['last_run'])
        self.assertEqual(len(state['imports']),600)
        self.assertEqual(state['drafts'][0]['status'],'applied')

    def test_hosted_manager_drafts_persist_and_submit(self):
        database = TursoDatabase.from_env(self.env, required=True)
        setup_owner(database, self.env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        def request(path, data=None, expected=200):
            status, body = browser.request(path, data)
            self.assertEqual(status, expected, body)
            return body
        request('/api/owner/login', {'identifier':'9000000001','password':'OwnerFixture-2026!'})
        request('/api/owner/settings', {'rates':{'Petrol':100,'Diesel':90}})
        request('/api/owner/managers', {'name':'Manager','phone':'9000000002','password':'ManagerFixture-2026!'})
        request('/api/manager/login', {'identifier':'9000000002','password':'ManagerFixture-2026!'})
        request('/api/manager/shift', {'openings':{'1':0,'2':0}})
        data={'values':{'closing_1':'1','closing_2':'','cash':'100','counted':''},'entries':{}}
        request('/api/manager/shifts/1/draft', {'version':0,'data':data})
        restarted = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        restarted.cookies = browser.cookies.copy()
        saved = restarted.request('/api/manager/shifts/1/draft')[1]
        self.assertEqual(saved['data']['values'],data['values'])
        self.assertEqual(saved['version'],1)
        request('/api/manager/shifts/1/draft', {'version':0,'data':data},409)
        request('/api/manager/shifts/1/submit', {'closings':{'1':1,'2':0},'collections':{'cash':100},'counted':100,'draft_version':1})
        request('/api/manager/shifts/1/draft', expected=409)
        self.assertEqual(request('/api/owner/shifts/1')['collections']['cash'],10000)

    def test_hosted_bill_upload_survives_restart(self):
        database = TursoDatabase.from_env(self.env, required=True)
        setup_owner(database, self.env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        self.assertEqual(browser.request("/api/owner/login", {
            "identifier": "9000000001", "password": "OwnerFixture-2026!",
        })[0], 200)
        password = "ManagerFixture-2026!"
        self.assertEqual(browser.request("/api/owner/managers", {
            "name": "Manager", "phone": "9000000002", "password": password,
        })[0], 200)
        self.assertEqual(browser.request("/api/manager/login", {
            "identifier": "9000000002", "password": password,
        })[0], 200)
        content = b"%PDF-1.7\n%" + b"0" * 80_000 + b"\n%%EOF"
        status, result = browser.request("/api/manager/bills", {
            "filename": "Invoice.pdf", "file": base64.b64encode(content).decode(),
        })
        self.assertEqual(status, 200, result)
        restarted = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        restarted.cookies = browser.cookies.copy()
        self.assertEqual(restarted.request("/api/owner/bills")[1]["bills"], [result["bill"]])
        self.assertEqual(restarted.request(f"/api/owner/bills/{result['bill']['id']}/file"), (200, content))

    def test_hosted_outgoing_ledgers_persist(self):
        database = TursoDatabase.from_env(self.env, required=True)
        setup_owner(database, self.env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        def request(route, data=None, expected=200):
            status, body = browser.request('/api/owner' + route, data)
            self.assertEqual(status, expected, body)
            return body
        request('/login', {'identifier':'9000000001','password':'OwnerFixture-2026!'})
        request('/payroll/staff', {'name':'Staff','code':'S1','monthly_salary':10000})
        request('/outgoings/payments', {'kind':'advance','source_id':1,'amount':1000,'paid_on':'2026-11-22','method':'bank','reference':'A1'})
        request('/payroll/salaries', {'staff_id':1,'period':'2026-11','amount':10000,'advance_applied':1000,'due_date':'2026-11-30'})
        request('/payables/bills', {'kind':'other','payee':'Electricity','reference':'B1','amount':2000,'bill_date':'2026-11-01','due_date':'2026-11-30','note':'November'})
        request('/outgoings/payments', {'kind':'bill','source_id':1,'amount':500,'paid_on':'2026-11-22','method':'bank','reference':'P1'})
        request('/outgoings/payments', {'kind':'bill','source_id':1,'amount':500,'paid_on':'2026-11-22','method':'bank','reference':'p1'},409)
        restarted = Browser(create_app(env=self.env), "pump.onrender.com", "https://pump.onrender.com")
        restarted.cookies = browser.cookies.copy()
        self.assertEqual(restarted.request('/api/owner/payroll')[1]['salaries'][0]['balance'],900000)
        self.assertEqual(restarted.request('/api/owner/payables')[1]['bills'][0]['balance'],150000)
        request('/outgoings/entry/2/void', {'reason':'Wrong payment'})
        self.assertEqual(request('/payables')['bills'][0]['balance'],200000)

    def test_reset_owner_preserves_account_and_revokes_sessions(self):
        env = self.env
        database = TursoDatabase.from_env(env, required=True)
        setup_owner(database, env, "9000000001", "OwnerFixture-2026!")
        browser = Browser(create_app(env=env), "pump.onrender.com", "https://pump.onrender.com")
        old = {"identifier": "9000000001", "password": "OwnerFixture-2026!"}
        self.assertEqual(browser.request("/api/owner/login", old)[0], 200)
        original_id = browser.request("/api/owner/session")[1]["id"]
        self.assertEqual(browser.request("/api/owner/managers", {
            "name": "Test Manager", "phone": "9000000002", "password": "ManagerFixture-2026!",
        })[0], 200)
        with self.assertRaisesRegex(RuntimeError, "different account"):
            reset_owner(database, "9000000002", "OwnerFixture-Updated!")
        self.assertEqual(browser.request("/api/owner/session")[0], 200)
        reset_owner(database, "+91 90000 00003", "OwnerFixture-Updated!")
        self.assertEqual(browser.request("/api/owner/session")[0], 401)
        self.assertEqual(browser.request("/api/owner/login", old)[0], 401)
        self.assertEqual(browser.request("/api/owner/login", {"identifier": "9000000003", "password": "OwnerFixture-Updated!"})[0], 200)
        self.assertEqual(browser.request("/api/owner/session")[1]["id"], original_id)
        self.assertEqual(len(browser.request("/api/owner/managers")[1]), 1)

    def test_reject_missing_turso_config_and_demo_database(self):
        with self.assertRaisesRegex(RuntimeError, "Set both TURSO_DATABASE_URL and TURSO_AUTH_TOKEN"):
            create_app(env={"RENDER": "true", "PETROLEUM_DB": str(self.database)})
        with self.assertRaisesRegex(RuntimeError, "database URL from Turso"):
            create_app(env=self.env | {"TURSO_DATABASE_URL": "http://pump-example.turso.io"})
        create_app(self.database, env={})
        with self.assertRaisesRegex(RuntimeError, "contains demo accounts"):
            create_app(env=self.env)


if __name__ == "__main__":
    unittest.main()

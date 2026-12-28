"""Run: python test.py  (uses a temporary database, writes TEST-RESULTS.md)"""
import json, os, tempfile, threading, urllib.request, urllib.error
from datetime import datetime
from http.server import ThreadingHTTPServer
os.environ["DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
import server
from data import ACTIVITIES

srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
cookie, rows = "", []

def call(n, body=None):
    global cookie
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/{n}",
        data=None if body is None else json.dumps(body).encode(), headers={"Cookie": cookie})
    try: r = urllib.request.urlopen(req)
    except urllib.error.HTTPError as e: r = e
    if r.headers.get("Set-Cookie"): cookie = r.headers["Set-Cookie"].split(";")[0]
    return r.status, json.load(r)

def test(name, expected, actual):
    rows.append(f"| TC{len(rows)+1:02} | {name} | {expected} | {actual} | {'Pass' if expected == actual else 'FAIL'} |")

def login(u, p):
    global cookie
    cookie = ""
    return call("login", {"u": u, "p": p})[0]

def go(aid, right):
    q = next(a for a in ACTIVITIES if a["id"] == aid)["q"]
    a = call("submit", {"aid": aid, "picks": [o.split("|")[0 if i < right else 1] for i, (_, o) in enumerate(q)]})[1]["a"]
    return f"{a['score']}% {a['rec']['type'][-7:-1]}"

test("No login", 401, call("state")[0])
test("Wrong password", 401, login("aiman", "x"))
login("teacher", "teacher123")
test("Teacher login", "teacher", call("state")[1]["me"]["role"])
p = dict(name="Test Pupil", username="tester", password="1234", cls="A", id="P100")
test("Register pupil", 200, call("pupil", p)[0])
test("Duplicate username", 400, call("pupil", {**p, "id": "P101"})[0])
test("Short password", 400, call("pupil", {**p, "id": "P102", "username": "abc", "password": "1"})[0])
test("Update profile", 200, call("pupil", {**p, "name": "New Name", "password": "", "edit": True})[0])
login("tester", "1234")
test("Pupil cannot manage pupils", 403, call("pupil", p)[0])
test("Locked level rejected", 403, call("submit", {"aid": "W1", "picks": []})[0])
test("Missing answers", 400, call("submit", {"aid": "L1", "picks": []})[0])
test("2 of 5 correct", "40% Rule 1", go("L1", 2))
test("3 of 5 correct", "60% Rule 2", go("L1", 3))
test("4 of 5 (boundary)", "80% Rule 3", go("L1", 4))
for _ in range(3): last = go("S1", 3)
test("3 low attempts", "60% Rule 5", last)
test("History recorded", 6, len(call("state")[1]["attempts"]))
call("logout", {})
test("Logout ends session", 401, call("state")[0])
srv.shutdown()
out = f"# Automated test results ({datetime.now():%d/%m/%Y %H:%M})\n\n| ID | Test | Expected | Actual | Status |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n"
open(os.path.join(os.path.dirname(__file__) or ".", "TEST-RESULTS.md"), "w", encoding="utf-8").write(out)
print(out)

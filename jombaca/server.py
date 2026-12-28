"""Jom Baca in Python. Run: python server.py  then open http://localhost:3000"""
import hashlib, hmac, json, os, random, re, secrets, shutil, sqlite3, threading
from datetime import date, datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from data import CATS, ACTIVITIES

HERE = Path(__file__).parent
FILE = os.environ.get("DB", str(HERE / "jombaca.db"))
ORDER = list(CATS)
sessions, lock = {}, threading.Lock()
if os.path.exists(FILE):
    shutil.copyfile(FILE, FILE + ".backup")  # backup on every start
db = sqlite3.connect(FILE, check_same_thread=False, isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,passwordHash TEXT NOT NULL,role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS teachers(id TEXT PRIMARY KEY REFERENCES users,name TEXT);
CREATE TABLE IF NOT EXISTS pupils(id TEXT PRIMARY KEY REFERENCES users,teacher TEXT REFERENCES teachers,name TEXT,cls TEXT,note TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS activities(id TEXT PRIMARY KEY,cat TEXT,title TEXT,difficulty INTEGER);
CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY,aid TEXT REFERENCES activities,text TEXT,correct TEXT,choices TEXT);
CREATE TABLE IF NOT EXISTS attempts(id INTEGER PRIMARY KEY,pid TEXT REFERENCES pupils,aid TEXT REFERENCES activities,cat TEXT,score INTEGER,correct INTEGER,wrong INTEGER,attempt INTEGER,date TEXT,status TEXT,rec TEXT);
CREATE TABLE IF NOT EXISTS adaptive_rules(id INTEGER PRIMARY KEY CHECK(id=1),low INTEGER,mastery INTEGER,repeat INTEGER);
CREATE TABLE IF NOT EXISTS progress_reports(id INTEGER PRIMARY KEY,teacher TEXT,pid TEXT,generatedAt TEXT);""")

class Fail(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code

def run(sql, *a): return db.execute(sql, a)
def many(sql, *a): return [dict(r) for r in run(sql, *a)]
def one(sql, *a): return next(iter(many(sql, *a)), None)

def hash_pw(p, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 200_000).hex()

def rules(): return one("SELECT low,mastery,repeat FROM adaptive_rules")
def mine(pid): return [{**a, "rec": json.loads(a["rec"])} for a in many("SELECT * FROM attempts WHERE pid=? ORDER BY id", pid)]

def mastered(pid, cat):
    done = [a for a in mine(pid) if a["cat"] == cat]
    return bool(done) and done[-1]["score"] >= rules()["mastery"]

def gap_before(pid, cat):
    return next((c for c in ORDER[:ORDER.index(cat)] if not mastered(pid, c)), None)

def recommend(pid, cat, score):
    r = rules()
    low, mastery, repeat = r["low"], r["mastery"], r["repeat"]
    i, done = ORDER.index(cat), [a for a in mine(pid) if a["cat"] == cat]

    def make(kind, c, reason, aid=None):
        pool = [a["id"] for a in ACTIVITIES if a["cat"] == c]
        return dict(type=kind, cat=c, reason=reason, score=score, activity=aid or pool[len(done) % 2])

    gap = gap_before(pid, cat)
    last = [a["score"] for a in done[-(repeat - 1):]] + [score]
    if gap: return make("Prerequisite practice (Rule 4)", gap, f"{CATS[gap][0]} has not reached {mastery}% yet.")
    if i > 0 and len(last) >= repeat and all(s < mastery for s in last):
        return make("Back to prerequisite (Rule 5)", ORDER[i - 1], f"The last {repeat} attempts were below {mastery}%.")
    if score < low:
        return make("Repeat activity (Rule 1)", cat, f"Score is below {low}%. Practise with teacher guidance.", done[-1]["aid"] if done else None)
    if score < mastery: return make("Additional practice (Rule 2)", cat, f"Score is from {low}% to below {mastery}%.")
    if i == len(ORDER) - 1: return make("All levels mastered (Rule 3)", cat, "Keep reading to stay confident.")
    return make("Move to next level (Rule 3)", ORDER[i + 1], f"Score is {mastery}% or above and earlier skills are met.")

def record(pid, aid, correct, total, when=None):
    cat = one("SELECT cat FROM activities WHERE id=?", aid)["cat"]
    score = int(correct / total * 100 + .5)
    rec = recommend(pid, cat, score)
    n = one("SELECT COUNT(*) n FROM attempts WHERE pid=? AND aid=?", pid, aid)["n"] + 1
    run("INSERT INTO attempts(pid,aid,cat,score,correct,wrong,attempt,date,status,rec) VALUES(?,?,?,?,?,?,?,?,?,?)",
        pid, aid, cat, score, correct, total - correct, n, when or date.today().strftime("%d/%m/%Y"), "Completed", json.dumps(rec))
    return dict(pid=pid, aid=aid, cat=cat, score=score, correct=correct, wrong=total - correct, rec=rec)

def add_user(uid, name, pw, role): run("INSERT INTO users VALUES(?,?,?,?)", uid, name, hash_pw(pw), role)

def seed():
    for t in "progress_reports attempts questions activities pupils teachers users adaptive_rules".split():
        run("DELETE FROM " + t)
    run("INSERT INTO adaptive_rules VALUES(1,50,80,3)")
    for a in ACTIVITIES:
        run("INSERT INTO activities VALUES(?,?,?,?)", a["id"], a["cat"], a["title"], ORDER.index(a["cat"]) + 1)
        for q, o in a["q"]:
            run("INSERT INTO questions(aid,text,correct,choices) VALUES(?,?,?,?)", a["id"], q, o.split("|")[0], o)
    add_user("T1", "teacher", "teacher123", "teacher")
    run("INSERT INTO teachers VALUES('T1','Cikgu Aina')")
    demo = {"Aiman": "L1 5,S1 2", "Balqis": "L1 5,S1 4", "Chong": "L1 2,L2 1", "Devi": "L1 5,S1 5,W1 5", "Ehsan": "L1 3,L2 2"}
    for n, (name, done) in enumerate(demo.items(), 1):
        pid = f"P00{n}"
        add_user(pid, name.lower(), "1234", "pupil")
        run("INSERT INTO pupils(id,teacher,name,cls) VALUES(?,'T1',?,'Pemulihan 2')", pid, name)
        for k, item in enumerate(done.split(",")):
            aid, c = item.split()
            record(pid, aid, int(c), 5, f"{10 + k}/12/2026")

def need(u, role):
    if u["role"] != role: raise Fail(403, "Access denied")

def own(u, pid):
    if not one("SELECT 1 x FROM pupils WHERE id=? AND teacher=?", pid, u["id"]): raise Fail(403, "Access denied")

def state(u):
    teacher = u["role"] == "teacher"
    me = {**u, "name": one(f"SELECT name FROM {'teachers' if teacher else 'pupils'} WHERE id=?", u["id"])["name"]}
    users = many("SELECT p.*,u.username FROM pupils p JOIN users u USING(id) WHERE teacher=?", u["id"]) if teacher else []
    for p in users:
        p["skillLevel"] = CATS[next((c for c in ORDER if not mastered(p["id"], c)), "sentence")][0]
    ids = [p["id"] for p in users] if teacher else [u["id"]]
    attempts = sorted((a for i in ids for a in mine(i)), key=lambda a: a["id"])
    activities = many("SELECT * FROM activities")
    for a in activities:
        a["locked"] = not teacher and bool(gap_before(u["id"], a["cat"]))
        a["q"] = [[q["text"], "|".join(random.sample(q["choices"].split("|"), 4))]
                  for q in many("SELECT text,choices FROM questions WHERE aid=? ORDER BY id", a["id"])]
    return dict(me=me, users=users, attempts=attempts, rules=rules(), CATS=CATS, activities=activities)

def submit(u, b):
    need(u, "pupil")
    a = one("SELECT * FROM activities WHERE id=?", str(b.get("aid")))
    if not a: raise Fail(400, "Unknown activity")
    if gap_before(u["id"], a["cat"]): raise Fail(403, "Finish the earlier level first")
    qs = many("SELECT text,correct,choices FROM questions WHERE aid=? ORDER BY id", a["id"])
    picks = b.get("picks")
    if not isinstance(picks, list) or len(picks) != len(qs) or not all(p in q["choices"].split("|") for q, p in zip(qs, picks)):
        raise Fail(400, "Please answer every question")
    answers = [[q["text"], p, q["correct"]] for q, p in zip(qs, picks)]
    return dict(answers=answers, a=record(u["id"], a["id"], sum(x[1] == x[2] for x in answers), len(qs)))

def pupil(u, b):
    need(u, "teacher")
    name, user, pw, cls, pid = (str(b.get(k) or "").strip()[:60] for k in ("name", "username", "password", "cls", "id"))
    user, pid, edit = user.lower(), pid.upper(), bool(b.get("edit"))
    if not name or not cls or not re.fullmatch(r"[a-z0-9_.]{3,}", user) or not re.fullmatch(r"[A-Z0-9-]+", pid):
        raise Fail(400, "Check every field. Username needs 3+ letters or numbers")
    if (pw or not edit) and len(pw) < 4: raise Fail(400, "Password needs at least 4 characters")
    if edit: own(u, pid)
    elif one("SELECT 1 x FROM users WHERE id=?", pid): raise Fail(400, "Pupil ID already used")
    if one("SELECT 1 x FROM users WHERE username=? AND id<>?", user, pid): raise Fail(400, "Username already used")
    if edit:
        run("UPDATE users SET username=? WHERE id=?", user, pid)
        run("UPDATE pupils SET name=?,cls=? WHERE id=?", name, cls, pid)
        if pw: run("UPDATE users SET passwordHash=? WHERE id=?", hash_pw(pw), pid)
    else:
        add_user(pid, user, pw, "pupil")
        run("INSERT INTO pupils(id,teacher,name,cls) VALUES(?,?,?,?)", pid, u["id"], name, cls)

def note(u, b):
    need(u, "teacher"); own(u, b.get("id"))
    run("UPDATE pupils SET note=? WHERE id=?", str(b.get("note", ""))[:1000], b["id"])

def report(u, b):
    need(u, "teacher"); own(u, b.get("id"))
    run("INSERT INTO progress_reports(teacher,pid,generatedAt) VALUES(?,?,?)", u["id"], b["id"], datetime.now().isoformat())

def set_rules(u, b):
    need(u, "teacher")
    low, mastery, repeat = (b.get(k) for k in ("low", "mastery", "repeat"))
    if not all(type(x) is int for x in (low, mastery, repeat)) or not (1 <= low < mastery <= 100 and 2 <= repeat <= 10):
        raise Fail(400, "Repeat score must be below mastery, with 2 to 10 attempts")
    run("UPDATE adaptive_rules SET low=?,mastery=?,repeat=?", low, mastery, repeat)

def reset(u, b):
    need(u, "teacher"); seed()

API = dict(submit=submit, pupil=pupil, note=note, report=report, rules=set_rules, reset=reset)
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}

class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *a): pass

    def send(self, code, body, kind="application/json", cookie=None):
        self.send_response(code)
        self.send_header("Content-Type", kind + ";charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if cookie: self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        try:
            if self.path in FILES:
                f, kind = FILES[self.path]
                return self.send(200, (HERE / "public" / f).read_bytes(), kind)
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= 10000: raise Fail(413, "Input too large")
            try: b = json.loads(self.rfile.read(size) or b"{}")
            except ValueError: raise Fail(400, "Invalid data")
            if not isinstance(b, dict): raise Fail(400, "Invalid data")
            name = self.path.replace("/api/", "")
            c = SimpleCookie(self.headers.get("Cookie", "")).get("sid")
            token = c.value if c else None
            cookie, out = None, None
            with lock:
                u = sessions.get(token)
                if name == "login":
                    x = one("SELECT * FROM users WHERE username=?", str(b.get("u")).strip().lower())
                    if not x or not hmac.compare_digest(hash_pw(str(b.get("p")), x["passwordHash"].split(":")[0]), x["passwordHash"]):
                        raise Fail(401, "Wrong username or password. Please try again.")
                    sid = secrets.token_hex(24)
                    sessions[sid] = dict(id=x["id"], role=x["role"])
                    cookie = f"sid={sid};HttpOnly;SameSite=Strict;Path=/"
                elif not u: raise Fail(401, "Please log in")
                elif name == "logout": sessions.pop(token, None)
                elif name == "state": out = state(u)
                elif self.command != "POST" or name not in API: raise Fail(404, "Not found")
                else:
                    with db:
                        out = API[name](u, b)
            self.send(200, json.dumps(out or {}).encode(), cookie=cookie)
        except Fail as e:
            self.send(e.code, json.dumps({"error": str(e)}).encode())
        except Exception as e:
            print(repr(e))
            self.send(500, b'{"error":"Something went wrong. Please try again."}')

    do_GET = do_POST = handle_request

if not one("SELECT 1 x FROM users"): seed()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 3000))
    print(f"Open http://localhost:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

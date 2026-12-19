"""Lost and Found Application - KSIT campus portal (Community Project 25BCP308).
Run:  pip install flask  &&  python app.py   ->  http://127.0.0.1:5000
Admin demo login: admin@ksit.local / admin123   (change before real use)
"""
import os, sqlite3, datetime, re
from functools import wraps
from flask import (Flask, g, request, redirect, url_for, session, flash,
                   render_template, abort)
from jinja2 import DictLoader
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("LF_DB", os.path.join(BASE, "lostfound.db"))
UPLOADS = os.path.join(BASE, "uploads")
os.makedirs(UPLOADS, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("LF_SECRET", "change-this-secret")

# report status stages (Section 5.1.3 of the report)
S_PENDING = "Submitted / Pending Review"
S_PUBLISHED = "Approved / Published"
S_CLAIM = "Claim Submitted / Verification in Progress"
S_RETURNED = "Returned to Owner / Closed"
S_REJECTED = "Rejected"

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d: d.close()

SCHEMA = """
CREATE TABLE IF NOT EXISTS user(user_id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE,
  phone TEXT, password_hash TEXT, role TEXT DEFAULT 'user');
CREATE TABLE IF NOT EXISTS category(category_id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS location(location_id INTEGER PRIMARY KEY, campus_area TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS item_report(report_id INTEGER PRIMARY KEY, user_id INT, category_id INT,
  location_id INT, type TEXT, title TEXT, description TEXT, date_of_event TEXT, photo_path TEXT,
  status TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS claim(claim_id INTEGER PRIMARY KEY, report_id INT, claimant_id INT,
  private_details TEXT, decision TEXT, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS status_history(history_id INTEGER PRIMARY KEY, report_id INT,
  old_status TEXT, new_status TEXT, changed_by TEXT, reason TEXT, changed_at TEXT);
"""

def now(): return datetime.datetime.now().strftime("%d-%m-%Y %H:%M")

def log(report_id, old, new, by, reason=""):
    db().execute("INSERT INTO status_history(report_id,old_status,new_status,changed_by,reason,changed_at)"
                 " VALUES(?,?,?,?,?,?)", (report_id, old, new, by, reason, now()))

def init_db(seed=True):
    c = sqlite3.connect(DB); c.executescript(SCHEMA)
    if seed and not c.execute("SELECT 1 FROM category").fetchone():
        for n in ["Identity card", "Books / notes", "Bag", "Keys", "Electronics", "Wallet / money", "Clothing", "Other"]:
            c.execute("INSERT INTO category(name) VALUES(?)", (n,))
        for n in ["Classrooms", "Laboratories", "Library", "Corridors", "Canteen", "Sports ground", "Parking"]:
            c.execute("INSERT INTO location(campus_area) VALUES(?)", (n,))
        c.execute("INSERT INTO user(name,email,phone,password_hash,role) VALUES(?,?,?,?,?)",
                  ("Administrator", "admin@ksit.local", "", generate_password_hash("admin123"), "admin"))
    c.commit(); c.close()

# ---------------------------------------------------------------- helpers
def current_user():
    uid = session.get("uid")
    return db().execute("SELECT * FROM user WHERE user_id=?", (uid,)).fetchone() if uid else None

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not current_user():
            flash("Please log in first.", "err"); return redirect(url_for("login"))
        return f(*a, **k)
    return w

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        u = current_user()
        if not u: return redirect(url_for("login"))
        if u["role"] != "admin": abort(403)          # T10: access denied
        return f(*a, **k)
    return w

@app.context_processor
def inject():
    return dict(me=current_user())

def tokens(text):
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2}

def possible_matches(rep, limit=5):
    """Lead only: opposite-type published reports ranked by shared details."""
    other = "Found" if rep["type"] == "Lost" else "Lost"
    rows = db().execute("""SELECT r.*, c.name cat, l.campus_area area FROM item_report r
        JOIN category c USING(category_id) JOIN location l USING(location_id)
        WHERE r.type=? AND r.status=? AND r.report_id<>?""", (other, S_PUBLISHED, rep["report_id"])).fetchall()
    base = tokens(rep["title"] + " " + (rep["description"] or ""))
    out = []
    for r in rows:
        score = 0
        if r["category_id"] == rep["category_id"]: score += 40
        if r["location_id"] == rep["location_id"]: score += 25
        try:
            d1 = datetime.date.fromisoformat(r["date_of_event"]); d2 = datetime.date.fromisoformat(rep["date_of_event"])
            if abs((d1 - d2).days) <= 3: score += 15
        except Exception: pass
        shared = base & tokens(r["title"] + " " + (r["description"] or ""))
        score += min(len(shared) * 10, 20)
        if score >= 55: out.append((score, r))
    out.sort(key=lambda x: -x[0]); return out[:limit]

# ---------------------------------------------------------------- pages
@app.route("/")
def home():
    rows = db().execute("""SELECT r.*, c.name cat, l.campus_area area FROM item_report r
        JOIN category c USING(category_id) JOIN location l USING(location_id)
        WHERE r.status=? ORDER BY r.report_id DESC LIMIT 6""", (S_PUBLISHED,)).fetchall()
    return render_template("home.html", rows=rows)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        n, e, p, pw = (request.form.get(k, "").strip() for k in ("name", "email", "phone", "password"))
        if not (n and e and pw) or len(pw) < 6:
            flash("Name, e-mail and a password of at least 6 characters are required.", "err")
        elif db().execute("SELECT 1 FROM user WHERE email=?", (e,)).fetchone():
            flash("This e-mail is already registered.", "err")
        else:
            db().execute("INSERT INTO user(name,email,phone,password_hash) VALUES(?,?,?,?)",
                         (n, e, p, generate_password_hash(pw))); db().commit()
            u = db().execute("SELECT * FROM user WHERE email=?", (e,)).fetchone()
            session["uid"] = u["user_id"]; return redirect(url_for("dashboard"))   # T1
    return render_template("auth.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db().execute("SELECT * FROM user WHERE email=?", (request.form.get("email", "").strip(),)).fetchone()
        if u and check_password_hash(u["password_hash"], request.form.get("password", "")):
            session["uid"] = u["user_id"]
            return redirect(url_for("admin" if u["role"] == "admin" else "dashboard"))
        flash("Wrong e-mail or password.", "err")
    return render_template("auth.html")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    mine = db().execute("""SELECT r.*, c.name cat, l.campus_area area FROM item_report r
        JOIN category c USING(category_id) JOIN location l USING(location_id)
        WHERE r.user_id=? ORDER BY r.report_id DESC""", (u["user_id"],)).fetchall()
    return render_template("dashboard.html", mine=mine)

@app.route("/report/new", methods=["GET", "POST"])
@login_required
def new_report():
    cats = db().execute("SELECT * FROM category ORDER BY name").fetchall()
    locs = db().execute("SELECT * FROM location ORDER BY campus_area").fetchall()
    if request.method == "POST":
        f = request.form
        need = ["type", "title", "category_id", "location_id", "date_of_event", "description"]
        if any(not f.get(k, "").strip() for k in need) or f["type"] not in ("Lost", "Found"):
            flash("Please fill all required fields.", "err")             # T3
            return render_template("report_form.html", cats=cats, locs=locs, f=f), 400
        photo = ""
        file = request.files.get("photo")
        if file and file.filename:
            photo = secure_filename(file.filename); file.save(os.path.join(UPLOADS, photo))
        cur = db().execute("""INSERT INTO item_report(user_id,category_id,location_id,type,title,description,
            date_of_event,photo_path,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (session["uid"], f["category_id"], f["location_id"], f["type"], f["title"].strip(),
             f["description"].strip(), f["date_of_event"], photo, S_PENDING, now()))
        log(cur.lastrowid, "-", S_PENDING, current_user()["name"], "Report submitted")
        db().commit(); flash("Report submitted. It will be published after administrator review.", "ok")
        return redirect(url_for("dashboard"))                            # T2
    return render_template("report_form.html", cats=cats, locs=locs, f={})

@app.route("/search")
def search():
    q = request.args.get("q", "").strip(); cat = request.args.get("category", ""); loc = request.args.get("area", "")
    dfrom = request.args.get("date", ""); typ = request.args.get("type", "")
    sql = """SELECT r.*, c.name cat, l.campus_area area FROM item_report r
        JOIN category c USING(category_id) JOIN location l USING(location_id) WHERE r.status=?"""
    args = [S_PUBLISHED]
    if q: sql += " AND (r.title LIKE ? OR r.description LIKE ?)"; args += [f"%{q}%", f"%{q}%"]
    if cat: sql += " AND r.category_id=?"; args.append(cat)
    if loc: sql += " AND r.location_id=?"; args.append(loc)
    if dfrom: sql += " AND r.date_of_event>=?"; args.append(dfrom)
    if typ: sql += " AND r.type=?"; args.append(typ)
    rows = db().execute(sql + " ORDER BY r.date_of_event DESC", args).fetchall()
    cats = db().execute("SELECT * FROM category ORDER BY name").fetchall()
    locs = db().execute("SELECT * FROM location ORDER BY campus_area").fetchall()
    return render_template("search.html", rows=rows, cats=cats, locs=locs, a=request.args)

@app.route("/report/<int:rid>")
def view_report(rid):
    r = db().execute("""SELECT r.*, c.name cat, l.campus_area area, u.name owner FROM item_report r
        JOIN category c USING(category_id) JOIN location l USING(location_id) JOIN user u USING(user_id)
        WHERE r.report_id=?""", (rid,)).fetchone() or abort(404)
    u = current_user()
    allowed = r["status"] != S_PENDING or (u and (u["role"] == "admin" or u["user_id"] == r["user_id"]))
    if not allowed: abort(404)
    hist = db().execute("SELECT * FROM status_history WHERE report_id=? ORDER BY history_id", (rid,)).fetchall()
    matches = possible_matches(r) if (u and r["status"] in (S_PUBLISHED, S_CLAIM)) else []
    return render_template("report.html", r=r, hist=hist, matches=matches)

@app.route("/report/<int:rid>/claim", methods=["GET", "POST"])
@login_required
def claim(rid):
    r = db().execute("SELECT * FROM item_report WHERE report_id=?", (rid,)).fetchone() or abort(404)
    if r["status"] != S_PUBLISHED: abort(404)
    if request.method == "POST":
        d = request.form.get("private_details", "").strip()
        if not d:
            flash("Please give identifying details that are not in the public listing.", "err")
        else:
            db().execute("INSERT INTO claim(report_id,claimant_id,private_details,created_at) VALUES(?,?,?,?)",
                         (rid, session["uid"], d, now()))
            db().execute("UPDATE item_report SET status=? WHERE report_id=?", (S_CLAIM, rid))
            log(rid, S_PUBLISHED, S_CLAIM, current_user()["name"], "Claim raised")   # T7
            db().commit(); flash("Claim submitted. The administrator will verify it.", "ok")
            return redirect(url_for("view_report", rid=rid))
    return render_template("claim.html", r=r)

# ---------------------------------------------------------------- admin
@app.route("/admin")
@admin_required
def admin():
    pend = db().execute("""SELECT r.*, c.name cat, l.campus_area area, u.name owner FROM item_report r
        JOIN category c USING(category_id) JOIN location l USING(location_id) JOIN user u USING(user_id)
        WHERE r.status=? ORDER BY r.report_id""", (S_PENDING,)).fetchall()
    claims = db().execute("""SELECT cl.*, r.title, r.type, u.name claimant FROM claim cl
        JOIN item_report r USING(report_id) JOIN user u ON u.user_id=cl.claimant_id
        WHERE r.status=? AND cl.decision IS NULL""", (S_CLAIM,)).fetchall()
    stats = {s: db().execute("SELECT COUNT(*) FROM item_report WHERE status=?", (s,)).fetchone()[0]
             for s in (S_PENDING, S_PUBLISHED, S_CLAIM, S_RETURNED, S_REJECTED)}
    cats = db().execute("SELECT * FROM category ORDER BY name").fetchall()
    locs = db().execute("SELECT * FROM location ORDER BY campus_area").fetchall()
    return render_template("admin.html", pend=pend, claims=claims, stats=stats, cats=cats, locs=locs)

@app.route("/admin/report/<int:rid>/<action>", methods=["POST"])
@admin_required
def admin_report(rid, action):
    r = db().execute("SELECT * FROM item_report WHERE report_id=?", (rid,)).fetchone() or abort(404)
    me = current_user()["name"]; reason = request.form.get("reason", "").strip()
    if action == "approve" and r["status"] == S_PENDING:
        db().execute("UPDATE item_report SET status=? WHERE report_id=?", (S_PUBLISHED, rid))
        log(rid, r["status"], S_PUBLISHED, me, "Approved by administrator")          # T4
    elif action == "reject" and r["status"] == S_PENDING:
        db().execute("UPDATE item_report SET status=? WHERE report_id=?", (S_REJECTED, rid))
        log(rid, r["status"], S_REJECTED, me, reason or "Spam / duplicate")
    db().commit(); return redirect(url_for("admin"))

@app.route("/admin/claim/<int:cid>/<action>", methods=["POST"])
@admin_required
def admin_claim(cid, action):
    cl = db().execute("SELECT * FROM claim WHERE claim_id=?", (cid,)).fetchone() or abort(404)
    r = db().execute("SELECT * FROM item_report WHERE report_id=?", (cl["report_id"],)).fetchone()
    me = current_user()["name"]; reason = request.form.get("reason", "").strip()
    if action == "decline":
        reason = reason or "Details did not match the report"
        db().execute("UPDATE claim SET decision='Declined', reason=? WHERE claim_id=?", (reason, cid))
        db().execute("UPDATE item_report SET status=? WHERE report_id=?", (S_PUBLISHED, r["report_id"]))
        log(r["report_id"], r["status"], S_PUBLISHED, me, "Claim declined: " + reason)   # T8
    elif action == "approve":
        reason = reason or "Ownership verified; item handed over"
        db().execute("UPDATE claim SET decision='Approved', reason=? WHERE claim_id=?", (reason, cid))
        db().execute("UPDATE item_report SET status=? WHERE report_id=?", (S_RETURNED, r["report_id"]))
        log(r["report_id"], r["status"], S_RETURNED, me, "Handover recorded: " + reason)  # T9
    db().commit(); return redirect(url_for("admin"))

@app.route("/admin/lookup/<kind>", methods=["POST"])
@admin_required
def admin_lookup(kind):
    v = request.form.get("value", "").strip()
    if v and kind == "category": db().execute("INSERT OR IGNORE INTO category(name) VALUES(?)", (v,))
    if v and kind == "location": db().execute("INSERT OR IGNORE INTO location(campus_area) VALUES(?)", (v,))
    db().commit(); return redirect(url_for("admin"))

# ---------------------------------------------------------------- templates
BASE_T = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>KSIT Lost &amp; Found</title>
<style>
:root{--navy:#1F3762;--bg:#f4f6fa;--line:#d9dee8;--ok:#2e7d32;--err:#b71c1c}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Arial,sans-serif;background:var(--bg);color:#1c2430;font-size:15px}
header{background:var(--navy);color:#fff;padding:12px 28px;display:flex;align-items:center;gap:24px}
header h1{font-size:19px;margin:0;font-weight:600}header h1 small{display:block;font-size:11px;font-weight:400;opacity:.8}
nav{margin-left:auto;display:flex;gap:18px;align-items:center}nav a{color:#fff;text-decoration:none;font-size:14px}
nav a:hover{text-decoration:underline}main{max-width:1000px;margin:22px auto;padding:0 20px}
h2{color:var(--navy);margin:0 0 14px;font-size:22px}h3{margin:18px 0 8px;color:var(--navy)}
.card{background:#fff;border:1px solid var(--line);border-radius:8px;padding:18px 20px;margin-bottom:16px}
label{display:block;font-weight:600;margin:10px 0 4px;font-size:13px}
input,select,textarea{width:100%;padding:8px 10px;border:1px solid #b8c0cf;border-radius:5px;font:inherit;background:#fff}
textarea{min-height:70px}.row{display:flex;gap:16px}.row>*{flex:1}
.btn{display:inline-block;background:var(--navy);color:#fff;border:0;border-radius:5px;padding:9px 18px;font:inherit;font-weight:600;cursor:pointer;text-decoration:none}
.btn.sec{background:#fff;color:var(--navy);border:1px solid var(--navy)}.btn.red{background:var(--err)}.btn.grn{background:var(--ok)}
.btn.sm{padding:5px 11px;font-size:13px}
table{width:100%;border-collapse:collapse;background:#fff}th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-size:14px}
th{background:#eef1f7;color:var(--navy)}.tag{display:inline-block;padding:2px 9px;border-radius:10px;font-size:12px;font-weight:700}
.Lost{background:#fde4e4;color:#8a1111}.Found{background:#dff1df;color:#1e5e22}
.st{background:#e8eefb;color:var(--navy);padding:2px 8px;border-radius:4px;font-size:12px}
.flash{padding:10px 14px;border-radius:6px;margin-bottom:14px}.flash.ok{background:#e3f4e4;color:#1b5e20}.flash.err{background:#fdeaea;color:var(--err)}
.muted{color:#5c6779;font-size:13px}.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.stat{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px;text-align:center}.stat b{display:block;font-size:26px;color:var(--navy)}
.lead{background:#fff8e1;border:1px dashed #d8a800;border-radius:6px;padding:8px 12px;margin:6px 0}
.tl{border-left:3px solid var(--navy);margin-left:8px;padding-left:16px}.tl div{margin-bottom:14px;position:relative}
.tl div:before{content:"";position:absolute;left:-23px;top:4px;width:11px;height:11px;border-radius:50%;background:var(--navy)}
</style></head><body>
<header><h1>KSIT Lost &amp; Found<small>K. S. Institute of Technology, Bengaluru</small></h1>
<nav><a href="{{ url_for('home') }}">Home</a><a href="{{ url_for('search') }}">Search</a>
{% if me %}<a href="{{ url_for('new_report') }}">Report an item</a><a href="{{ url_for('dashboard') }}">My reports</a>
{% if me.role=='admin' %}<a href="{{ url_for('admin') }}">Admin</a>{% endif %}
<span>{{ me.name }}</span><a href="{{ url_for('logout') }}">Logout</a>
{% else %}<a href="{{ url_for('login') }}">Login / Register</a>{% endif %}</nav></header>
<main>{% for c,m in get_flashed_messages(with_categories=true) %}<div class="flash {{c}}">{{m}}</div>{% endfor %}
{% block body %}{% endblock %}</main></body></html>"""

ROW_MACRO = """{% macro items(rows) %}<table><tr><th>Type</th><th>Item</th><th>Category</th><th>Campus area</th><th>Date</th><th></th></tr>
{% for r in rows %}<tr><td><span class="tag {{r.type}}">{{r.type|upper}}</span></td><td><b>{{r.title}}</b></td>
<td>{{r.cat}}</td><td>{{r.area}}</td><td>{{r.date_of_event}}</td><td><a href="{{ url_for('view_report',rid=r.report_id) }}">View details</a></td></tr>
{% else %}<tr><td colspan="6" class="muted">No items found.</td></tr>{% endfor %}</table>{% endmacro %}"""

T = {
"base.html": BASE_T,
"home.html": """{% extends 'base.html' %}{% from 'm.html' import items %}{% block body %}
<div class="card"><h2>Lost something? Found something?</h2><p>One place for the KSIT community to report, search and safely recover belongings.</p>
<a class="btn" href="{{ url_for('new_report') }}">Report an item</a> <a class="btn sec" href="{{ url_for('search') }}">Search items</a></div>
<h3>Recently published</h3>{{ items(rows) }}{% endblock %}""",
"m.html": ROW_MACRO,
"auth.html": """{% extends 'base.html' %}{% block body %}<div class="row">
<div class="card"><h2>Login</h2><form method="post" action="{{ url_for('login') }}">
<label>E-mail</label><input name="email" type="email" value="karthik@ksit.edu.in"><label>Password</label><input name="password" type="password" value="secret123">
<p><button class="btn">Login</button></p></form></div>
<div class="card"><h2>New user? Register</h2><form method="post" action="{{ url_for('register') }}">
<label>Full name</label><input name="name"><div class="row"><div><label>E-mail</label><input name="email" type="email"></div>
<div><label>Phone</label><input name="phone"></div></div><label>Password (min. 6 characters)</label><input name="password" type="password">
<p><button class="btn grn">Create account</button></p><p class="muted">Your contact details are never shown on public pages.</p></form></div></div>{% endblock %}""",
"dashboard.html": """{% extends 'base.html' %}{% block body %}<h2>My reports</h2>
<p><a class="btn" href="{{ url_for('new_report') }}">+ New report</a></p>
<table><tr><th>Type</th><th>Item</th><th>Status</th><th>Reported on</th><th></th></tr>
{% for r in mine %}<tr><td><span class="tag {{r.type}}">{{r.type|upper}}</span></td><td>{{r.title}}</td><td><span class="st">{{r.status}}</span></td>
<td>{{r.created_at}}</td><td><a href="{{ url_for('view_report',rid=r.report_id) }}">Open</a></td></tr>
{% else %}<tr><td colspan="5" class="muted">You have not reported any item yet.</td></tr>{% endfor %}</table>{% endblock %}""",
"report_form.html": """{% extends 'base.html' %}{% block body %}<div class="card"><h2>Report a lost or found item</h2>
<form method="post" enctype="multipart/form-data"><div class="row"><div><label>Report type *</label>
<select name="type"><option {{'selected' if f.get('type')=='Lost'}}>Lost</option><option {{'selected' if f.get('type')=='Found'}}>Found</option></select></div>
<div><label>Item name *</label><input name="title" value="{{f.get('title','')}}" placeholder="e.g. Black backpack"></div></div>
<div class="row"><div><label>Category *</label><select name="category_id">{% for c in cats %}<option value="{{c.category_id}}" {{'selected' if f.get('category_id')==c.category_id|string}}>{{c.name}}</option>{% endfor %}</select></div>
<div><label>Approximate location *</label><select name="location_id">{% for l in locs %}<option value="{{l.location_id}}" {{'selected' if f.get('location_id')==l.location_id|string}}>{{l.campus_area}}</option>{% endfor %}</select></div>
<div><label>Date lost / found *</label><input type="date" name="date_of_event" value="{{f.get('date_of_event','')}}"></div></div>
<label>Description *</label><textarea name="description" placeholder="Colour, brand, marks, contents...">{{f.get('description','')}}</textarea>
<label>Photo (optional)</label><input type="file" name="photo" accept="image/*">
<p class="muted">Do not put private identifying marks in the description; keep those for the claim form.</p>
<p><button class="btn">Submit report</button></p></form></div>{% endblock %}""",
"search.html": """{% extends 'base.html' %}{% from 'm.html' import items %}{% block body %}<h2>Search lost and found items</h2>
<form class="card" method="get"><div class="row"><div><label>Keyword</label><input name="q" value="{{a.get('q','')}}" placeholder="bag, ID card, keys..."></div>
<div><label>Type</label><select name="type"><option value="">All</option><option {{'selected' if a.get('type')=='Lost'}}>Lost</option><option {{'selected' if a.get('type')=='Found'}}>Found</option></select></div>
<div><label>Category</label><select name="category"><option value="">All</option>{% for c in cats %}<option value="{{c.category_id}}" {{'selected' if a.get('category')==c.category_id|string}}>{{c.name}}</option>{% endfor %}</select></div>
<div><label>Campus area</label><select name="area"><option value="">All</option>{% for l in locs %}<option value="{{l.location_id}}" {{'selected' if a.get('area')==l.location_id|string}}>{{l.campus_area}}</option>{% endfor %}</select></div>
<div><label>From date</label><input type="date" name="date" value="{{a.get('date','')}}"></div></div>
<p><button class="btn">Search</button> <a class="btn sec" href="{{ url_for('search') }}">Reset</a></p></form>
<p class="muted">{{ rows|length }} published item(s) found.</p>{{ items(rows) }}{% endblock %}""",
"report.html": """{% extends 'base.html' %}{% block body %}<div class="card"><h2>{{r.title}} <span class="tag {{r.type}}">{{r.type|upper}}</span></h2>
<table><tr><th width="30%">Category</th><td>{{r.cat}}</td></tr><tr><th>Campus area</th><td>{{r.area}}</td></tr>
<tr><th>Date</th><td>{{r.date_of_event}}</td></tr><tr><th>Description</th><td>{{r.description}}</td></tr>
<tr><th>Status</th><td><span class="st">{{r.status}}</span></td></tr></table>
<p class="muted">Contact details of the reporter are not shown publicly.</p>
{% if r.status=='Approved / Published' %}{% if me %}<a class="btn" href="{{ url_for('claim',rid=r.report_id) }}">This is mine / I found its owner &ndash; submit claim</a>{% else %}<a class="btn sec" href="{{ url_for('login') }}">Log in to claim</a>{% endif %}{% endif %}</div>
{% if matches %}<div class="card"><h3>Possible matches <span class="muted">&ndash; a match is only a lead, not proof of ownership</span></h3>
{% for score,m in matches %}<div class="lead"><span class="tag {{m.type}}">{{m.type|upper}}</span> <b>{{m.title}}</b> &ndash; {{m.cat}}, {{m.area}}, {{m.date_of_event}}
<span style="float:right"><b>{{score}}%</b> similar &nbsp;<a href="{{ url_for('view_report',rid=m.report_id) }}">View details</a></span></div>{% endfor %}</div>{% endif %}
<div class="card"><h3>Status history</h3><div class="tl">{% for h in hist %}<div><b>{{h.new_status}}</b><br><span class="muted">{{h.changed_at}} &middot; by {{h.changed_by}}{% if h.reason %} &middot; {{h.reason}}{% endif %}</span></div>{% endfor %}</div></div>{% endblock %}""",
"denied.html": """{% extends 'base.html' %}{% block body %}<div class="card"><h2>Access denied</h2><p>You do not have permission to open this page. It is meant for authorised administrators.</p></div>{% endblock %}""",
"claim.html": """{% extends 'base.html' %}{% block body %}<div class="card"><h2>Submit a claim</h2>
<p>Item: <b>{{r.title}}</b></p><form method="post"><label>Identifying details that are not in the public listing *</label>
<textarea name="private_details" style="min-height:110px" placeholder="e.g. sticker on the back, contents of the bag, last digits of the ID number, lock-screen picture..."></textarea>
<p class="muted">These details are visible only to the administrator, who will compare them with the report before any handover.</p>
<p><button class="btn">Submit claim</button> <a class="btn sec" href="{{ url_for('view_report',rid=r.report_id) }}">Cancel</a></p></form></div>{% endblock %}""",
"admin.html": """{% extends 'base.html' %}{% block body %}<h2>Administrator dashboard</h2>
<div class="grid3" style="grid-template-columns:repeat(5,1fr)">{% for k,v in stats.items() %}<div class="stat"><b>{{v}}</b><span class="muted">{{k}}</span></div>{% endfor %}</div>
<h3>Reports waiting for review</h3><table><tr><th>Type</th><th>Item</th><th>Category / area</th><th>Reported by</th><th>Action</th></tr>
{% for r in pend %}<tr><td><span class="tag {{r.type}}">{{r.type|upper}}</span></td><td>{{r.title}}</td><td>{{r.cat}} / {{r.area}}</td><td>{{r.owner}}</td>
<td><form method="post" action="{{ url_for('admin_report',rid=r.report_id,action='approve') }}" style="display:inline"><button class="btn grn sm">Approve</button></form>
<form method="post" action="{{ url_for('admin_report',rid=r.report_id,action='reject') }}" style="display:inline"><button class="btn red sm">Reject (spam / duplicate)</button></form></td></tr>
{% else %}<tr><td colspan="5" class="muted">No reports are waiting.</td></tr>{% endfor %}</table>
<h3>Claims to verify</h3><table><tr><th>Item</th><th>Claimant</th><th>Private details given</th><th>Decision</th></tr>
{% for c in claims %}<tr><td>{{c.title}}</td><td>{{c.claimant}}</td><td>{{c.private_details}}</td>
<td><form method="post" style="display:flex;gap:6px"><input name="reason" placeholder="Reason / handover note" style="width:150px">
<button class="btn grn sm" formaction="{{ url_for('admin_claim',cid=c.claim_id,action='approve') }}">Approve &amp; hand over</button>
<button class="btn red sm" formaction="{{ url_for('admin_claim',cid=c.claim_id,action='decline') }}">Decline</button></form></td></tr>
{% else %}<tr><td colspan="4" class="muted">No claims are waiting.</td></tr>{% endfor %}</table>
<h3>Categories and campus locations</h3><div class="row"><div class="card"><b>Categories:</b> {% for c in cats %}<span class="st">{{c.name}}</span> {% endfor %}
<form method="post" action="{{ url_for('admin_lookup',kind='category') }}" style="display:flex;gap:6px;margin-top:8px"><input name="value" placeholder="New category"><button class="btn sm">Add</button></form></div>
<div class="card"><b>Campus areas:</b> {% for l in locs %}<span class="st">{{l.campus_area}}</span> {% endfor %}
<form method="post" action="{{ url_for('admin_lookup',kind='location') }}" style="display:flex;gap:6px;margin-top:8px"><input name="value" placeholder="New campus area"><button class="btn sm">Add</button></form></div></div>{% endblock %}""",
}
app.jinja_loader = DictLoader(T)

@app.errorhandler(403)
def forbidden(_):
    return render_template("denied.html"), 403

if __name__ == "__main__":
    init_db(); app.run(debug=False)

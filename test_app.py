"""Automated checks for the test cases T1-T10 of Table 5.4 (run: python test_app.py)."""
import os, tempfile, datetime
os.environ["LF_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
import app as A
A.init_db()
res = {}
def check(tid, cond): res[tid] = "Pass" if cond else "Fail"; print(tid, res[tid])
today = datetime.date.today().isoformat()
user, adm, other = A.app.test_client(), A.app.test_client(), A.app.test_client()

# T1 register + login, reach own dashboard
r = user.post("/register", data=dict(name="Karthik R", email="karthik@ksit.edu.in", phone="9000000001", password="secret123"), follow_redirects=True)
check("T1", r.status_code == 200 and b"My reports" in r.data)
# T2 submit a Lost report with all fields
form = dict(type="Lost", title="Black backpack", category_id="3", location_id="3", date_of_event=today, description="Black backpack with a red zip, left near the reading hall")
r = user.post("/report/new", data=form, follow_redirects=True)
with A.app.app_context():
    row = A.db().execute("SELECT * FROM item_report ORDER BY report_id DESC").fetchone()
check("T2", row is not None and row["status"] == A.S_PENDING)
rid_lost = row["report_id"]
# T3 required field empty
bad = dict(form, title="")
r = user.post("/report/new", data=bad)
check("T3", r.status_code == 400 and b"fill all required fields" in r.data)
# T4 admin approves -> published and appears in search
adm.post("/login", data=dict(email="admin@ksit.local", password="admin123"))
adm.post(f"/admin/report/{rid_lost}/approve")
r = user.get("/search?q=backpack")
check("T4", b"Black backpack" in r.data)
# T5 keyword + category + area filters
f2 = other.post("/register", data=dict(name="Varun KH", email="varun@ksit.edu.in", phone="9000000002", password="secret123"))
other.post("/report/new", data=dict(type="Found", title="Backpack (black)", category_id="3", location_id="3", date_of_event=today, description="Black bag found in the library, red zip"))
other.post("/report/new", data=dict(type="Found", title="Calculator", category_id="5", location_id="5", date_of_event=today, description="Scientific calculator in canteen"))
with A.app.app_context():
    ids = [r["report_id"] for r in A.db().execute("SELECT report_id FROM item_report").fetchall()]
for i in ids: adm.post(f"/admin/report/{i}/approve")
r = user.get("/search?q=bag&category=3&area=3")
check("T5", b"Backpack (black)" in r.data and b"Calculator" not in r.data)
# T6 possible match shown as lead only
r = user.get(f"/report/{rid_lost}")
check("T6", b"Possible matches" in r.data and b"only a lead" in r.data and b"Backpack (black)" in r.data)
# T7 claim -> status Claim Submitted
with A.app.app_context():
    found_id = A.db().execute("SELECT report_id FROM item_report WHERE title='Backpack (black)'").fetchone()[0]
user.post(f"/report/{found_id}/claim", data=dict(private_details="Keychain with a blue dolphin inside the front pocket"))
with A.app.app_context():
    st = A.db().execute("SELECT status FROM item_report WHERE report_id=?", (found_id,)).fetchone()[0]
    cid = A.db().execute("SELECT claim_id FROM claim WHERE report_id=?", (found_id,)).fetchone()[0]
check("T7", st == A.S_CLAIM)
# T8 admin declines with reason -> stays Published, reason in history
adm.post(f"/admin/claim/{cid}/decline", data=dict(reason="Details do not match"))
with A.app.app_context():
    st = A.db().execute("SELECT status FROM item_report WHERE report_id=?", (found_id,)).fetchone()[0]
    h = A.db().execute("SELECT reason FROM status_history WHERE report_id=? ORDER BY history_id DESC", (found_id,)).fetchone()[0]
check("T8", st == A.S_PUBLISHED and "Details do not match" in h)
# T9 admin approves second claim + handover
user.post(f"/report/{found_id}/claim", data=dict(private_details="Dolphin keychain; textbook inside with my name on page 2"))
with A.app.app_context():
    cid2 = A.db().execute("SELECT claim_id FROM claim WHERE decision IS NULL").fetchone()[0]
adm.post(f"/admin/claim/{cid2}/approve", data=dict(reason="Owner verified with ID card"))
with A.app.app_context():
    st = A.db().execute("SELECT status FROM item_report WHERE report_id=?", (found_id,)).fetchone()[0]
check("T9", st == A.S_RETURNED)
# T10 normal user opens admin dashboard -> denied
r = user.get("/admin")
check("T10", r.status_code == 403 and b"Access denied" in r.data)
assert all(v == "Pass" for v in res.values()), res
print("ALL PASS" if all(v=="Pass" for v in res.values()) else "FAILURES")

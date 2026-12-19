import os, threading, time, datetime
os.environ["LF_DB"]=os.path.join(os.path.dirname(os.path.abspath(__file__)),"demo.db")
os.environ["PLAYWRIGHT_BROWSERS_PATH"]="/opt/pw-browsers"
import app as A
A.init_db()
D=lambda n:(datetime.date.today()-datetime.timedelta(days=n)).isoformat()
def cl(): return A.app.test_client()
adm=cl(); adm.post("/login",data=dict(email="admin@ksit.local",password="admin123"))
users={}
for n,e in [("Karthik R","karthik@ksit.edu.in"),("Harsha Vardhan R J","harsha@ksit.edu.in"),("Sharath Chandra N V","sharath@ksit.edu.in"),("Varun K H","varun@ksit.edu.in")]:
    c=cl(); c.post("/register",data=dict(name=n,email=e,phone="90000000%02d"%len(users),password="secret123")); users[e]=c
K,H,S,V=users.values()
def rep(c,t,title,cat,loc,days,desc,approve=True):
    c.post("/report/new",data=dict(type=t,title=title,category_id=str(cat),location_id=str(loc),date_of_event=D(days),description=desc))
    with A.app.app_context(): rid=A.db().execute("SELECT MAX(report_id) FROM item_report").fetchone()[0]
    if approve: adm.post(f"/admin/report/{rid}/approve")
    return rid
# categories: 1 ID,2 Books,3 Bag,4 Keys,5 Electronics,6 Wallet,7 Clothing,8 Other ; locations: 1 Classrooms,2 Labs,3 Library,4 Corridors,5 Canteen,6 Sports,7 Parking
lost_bag=rep(K,"Lost","Black backpack",3,3,2,"Black backpack with a red zip and a laptop sleeve, left near the reading hall")
found_bag=rep(S,"Found","Backpack (black)",3,3,1,"Black bag with red zipper found on a library table, handed to the help desk")
rep(H,"Lost","Student ID card",1,2,3,"KSIT student ID card in a blue holder, lost in the computer lab")
rep(V,"Found","Bunch of keys",4,6,2,"Three keys on a steel ring with a blue tag found at the sports ground")
rep(S,"Found","Scientific calculator",5,1,4,"Casio scientific calculator found in a classroom after the lab session")
rep(H,"Lost","Water bottle",8,5,5,"Steel water bottle, silver, with a dent near the base, left in the canteen")
ret=rep(V,"Found","Blue umbrella",8,4,9,"Blue folding umbrella found in the corridor near the department office")
# full life cycle for the umbrella: claim -> decline -> claim -> approve
K.post(f"/report/{ret}/claim",data=dict(private_details="Black handle with a white sticker"))
with A.app.app_context(): c1=A.db().execute("SELECT claim_id FROM claim ORDER BY claim_id DESC").fetchone()[0]
adm.post(f"/admin/claim/{c1}/decline",data=dict(reason="Details did not match the report"))
H.post(f"/report/{ret}/claim",data=dict(private_details="Initials 'RJH' written inside the cover and a broken second rib"))
with A.app.app_context(): c2=A.db().execute("SELECT claim_id FROM claim ORDER BY claim_id DESC").fetchone()[0]
adm.post(f"/admin/claim/{c2}/approve",data=dict(reason="Owner verified with ID card; handed over at help desk"))
# a pending claim and pending reports for the admin dashboard
rep(H,"Found","Wallet (brown)",6,5,1,"Brown leather wallet found near the canteen counter",approve=False)
rep(K,"Lost","Earphones case",5,1,1,"White earphone case with a small scratch on the lid",approve=False)
calc=[r for r in range(1,40)][4]
with A.app.app_context(): keys=A.db().execute("SELECT report_id FROM item_report WHERE title='Bunch of keys'").fetchone()[0]
H.post(f"/report/{keys}/claim",data=dict(private_details="Third key is a bike lock key; the blue tag has the letter H"))

threading.Thread(target=lambda:A.app.run(port=5055,use_reloader=False),daemon=True).start(); time.sleep(1.5)
from playwright.sync_api import sync_playwright
B="http://127.0.0.1:5055"
with sync_playwright() as p:
    br=p.chromium.launch(); 
    def page(): 
        ctx=br.new_context(viewport={"width":1000,"height":640},device_scale_factor=2); return ctx,ctx.new_page()
    # 7.3 registration and login
    ctx,pg=page(); pg.goto(B+"/login"); pg.fill("input[name=name]","Sharath Chandra N V"); 
    pg.locator("form[action='/register'] input[name=email]").fill("sharath.new@ksit.edu.in"); pg.locator("form[action='/register'] input[name=phone]").fill("9000000009")
    pg.locator("form[action='/register'] input[name=password]").fill("secret1"); pg.screenshot(path="shots/fig7_3.png"); ctx.close()
    # user session helper
    def login(pg,email,pw="secret123"):
        pg.goto(B+"/login"); pg.locator("form[action='/login'] input[name=email]").fill(email); pg.locator("form[action='/login'] input[name=password]").fill(pw)
        pg.locator("form[action='/login'] button").click(); pg.wait_for_load_state()
    # 7.4 report submission
    ctx,pg=page(); login(pg,"karthik@ksit.edu.in"); pg.goto(B+"/report/new")
    pg.select_option("select[name=type]","Lost"); pg.fill("input[name=title]","Black backpack"); pg.select_option("select[name=category_id]","3"); pg.select_option("select[name=location_id]","3")
    pg.fill("input[name=date_of_event]",D(2)); pg.fill("textarea[name=description]","Black backpack with a red zip and a laptop sleeve, left near the reading hall")
    pg.screenshot(path="shots/fig7_4.png")
    # 7.5 search with filters
    pg.goto(B+"/search?q=bag&category=3&area=3"); pg.screenshot(path="shots/fig7_5.png")
    # 7.6 possible match view
    pg.goto(B+f"/report/{lost_bag}"); pg.screenshot(path="shots/fig7_6.png")
    # 7.7 claim form
    pg.goto(B+f"/report/{found_bag}/claim"); pg.fill("textarea[name=private_details]","A blue dolphin keychain is attached inside the front pocket, and my physics record book is inside.")
    pg.screenshot(path="shots/fig7_7.png"); ctx.close()
    # 7.8 admin dashboard
    ctx,pg=page(); login(pg,"admin@ksit.local","admin123"); pg.goto(B+"/admin"); pg.screenshot(path="shots/fig7_8.png")
    # 7.9 status history
    pg.goto(B+f"/report/{ret}"); pg.screenshot(path="shots/fig7_9.png",full_page=True); ctx.close(); br.close()
print("shots done")

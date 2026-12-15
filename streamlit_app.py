import os, sqlite3, tempfile, datetime as dt, pandas as pd, streamlit as st
from werkzeug.security import generate_password_hash, check_password_hash
from src import core

st.set_page_config(page_title="PrepWise",page_icon="🍛",layout="wide")
def secret(k):
    try: return st.secrets.get(k) or os.environ.get(k)
    except Exception: return os.environ.get(k)
MYSQL=bool(secret("DATABASE_URL"))
if MYSQL:
    os.environ["DATABASE_URL"]=secret("DATABASE_URL")
    if secret("DB_SSL_CA_TEXT"):
        p=os.path.join(tempfile.gettempdir(),"ca.pem"); open(p,"w").write(secret("DB_SSL_CA_TEXT")); os.environ["DB_SSL_CA"]=p
    from db import q
else:
    def q(sql,args=()):
        c=sqlite3.connect("canteen.db"); c.row_factory=sqlite3.Row
        try:
            with c:
                k=c.execute(sql.replace("%s","?"),args)
                return [dict(r) for r in k.fetchall()] if k.description else k.lastrowid
        finally: c.close()

@st.cache_resource
def setup(admin):
    import re
    s=open("schema.sql").read()
    if not MYSQL:
        s=s.replace("INT AUTO_INCREMENT PRIMARY KEY","INTEGER PRIMARY KEY AUTOINCREMENT").replace(" INDEX(service_date),","").replace("CREATE OR REPLACE VIEW","CREATE VIEW IF NOT EXISTS")
        s=re.sub(r"ENUM\([^)]*\)","TEXT",s)
    for x in s.split(";"):
        if x.strip(): q(x)
    if not q("SELECT 1 FROM users"): q("INSERT INTO users(username,password,role) VALUES('admin',%s,'manager')",(generate_password_hash(admin),))
    if not q("SELECT 1 FROM items"):
        ids={n:q("INSERT INTO items(name,meal_slot,base_demand,unit_cost,price,shortage_penalty,shelf_life_h,safe_max) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",(n,*v)) for n,v in core.ITEMS.items()}
        for r in core.synth()[0].to_dict("records"):
            q("INSERT INTO sales(service_date,item_id,units_prepared,units_sold,leftover_units,day_type,event_flag) VALUES(%s,%s,%s,%s,%s,%s,%s)",
              (r["service_date"],ids[r["item_id"]],r["units_prepared"],r["units_sold"],r["leftover_units"],r["day_type"],r["event_flag"]))

if not secret("ADMIN_PASSWORD"): st.error("Set ADMIN_PASSWORD in the app's Secrets."); st.stop()
setup(secret("ADMIN_PASSWORD"))

if "user" not in st.session_state:
    _,mid,_=st.columns([1,2,1])
    with mid:
        st.title("🍛 PrepWise"); a,b=st.tabs(["Sign in","Create staff account"])
        with a.form("login"):
            n=st.text_input("Username"); p=st.text_input("Password",type="password")
            if st.form_submit_button("Sign in",type="primary"):
                u=q("SELECT * FROM users WHERE username=%s",(n,))
                if u and check_password_hash(u[0]["password"],p): st.session_state.user=u[0]; st.rerun()
                st.error("Wrong username or password.")
        with b.form("signup"):
            n=st.text_input("New username"); p=st.text_input("New password (8+ characters)",type="password"); code=st.text_input("Signup code")
            if st.form_submit_button("Create account"):
                if not secret("SIGNUP_CODE") or code!=secret("SIGNUP_CODE"): st.error("Wrong signup code.")
                elif len(n.strip())<3 or len(p)<8: st.error("Username needs 3+ characters and password 8+.")
                elif q("SELECT 1 FROM users WHERE username=%s",(n.strip(),)): st.error("That username is taken.")
                else: q("INSERT INTO users(username,password) VALUES(%s,%s)",(n.strip(),generate_password_hash(p))); st.success("Account created. Sign in.")
    st.stop()

user=st.session_state.user; boss=user["role"]=="manager"
st.sidebar.title("🍛 PrepWise"); st.sidebar.caption(f"{user['username']} ({user['role']}). Sample sales are synthetic.")
page=st.sidebar.radio("Go to",["Prep plan","Sales","Reports"]+(["Menu items"] if boss else []))
if st.sidebar.button("Log out"): del st.session_state.user; st.rerun()
items={r["name"]:r for r in q("SELECT * FROM items")}
sales=pd.DataFrame(q("SELECT s.*,i.name item FROM sales s JOIN items i ON i.id=s.item_id ORDER BY service_date DESC"))
st.title(page)

if page=="Prep plan":
    a,b,c=st.columns(3)
    date=a.date_input("Service date",dt.date.today()+dt.timedelta(1)); day=b.selectbox("Day type",["regular","exam","holiday_eve"]); event=int(c.checkbox("Event planned"))
    d=sales[(sales.day_type!="closed")&(sales.service_date.astype(str)<str(date))].drop(columns="item_id").rename(columns={"item":"item_id"})
    d["service_date"]=d.service_date.astype(str); n=d.item_id.value_counts(); ok=[k for k in items if n.get(k,0)>=14]
    if not ok: st.info("Add at least 14 days of sales for an item."); st.stop()
    core.ITEMS.clear()
    for k in ok:
        i=items[k]; core.ITEMS[k]=(i["meal_slot"],i["base_demand"],float(i["unit_cost"]),float(i["price"]),float(i["shortage_penalty"]),i["shelf_life_h"],i["safe_max"])
    d=core.features(d[d.item_id.isin(ok)]); m=core.train(d)
    plan=pd.DataFrame([dict(item=k,**core.recommend(m,d,k,date.weekday(),day,event)) for k in ok]); plan["your_quantity"]=plan.prep
    a,b,c=st.columns(3); a.metric("Units recommended",int(plan.prep.sum())); b.metric("Expected waste",f"₹{plan.waste_cost.sum()}"); c.metric("Expected lost sales",f"₹{plan.lost_cost.sum()}")
    ed=st.data_editor(plan,hide_index=True,disabled=[x for x in plan if x!="your_quantity"]); st.bar_chart(ed.set_index("item")["your_quantity"])
    reason=st.text_input("Reason for changes")
    if st.button("Save plan",type="primary"):
        if any(pd.isna(r.your_quantity) or not 0<=r.your_quantity<=items[r.item]["safe_max"] for r in ed.itertuples()): st.error("A quantity is outside the safe limit.")
        else:
            for r in ed.itertuples():
                pid=q("INSERT INTO predictions(service_date,item_id,forecast,recommended) VALUES(%s,%s,%s,%s)",(str(date),items[r.item]["id"],int(r.forecast),int(r.prep)))
                q("INSERT INTO overrides(prediction_id,user_id,final_qty,reason) VALUES(%s,%s,%s,%s)",(pid,user["id"],int(r.your_quantity),reason[:200]))
            st.success("Plan saved.")
elif page=="Sales":
    with st.form("add",clear_on_submit=True):
        c=st.columns(4); date=c[0].date_input("Date"); item=c[1].selectbox("Item",list(items)); day=c[2].selectbox("Day type",["regular","exam","holiday_eve","closed"]); event=c[3].checkbox("Event")
        c=st.columns(3); prep=c[0].number_input("Prepared",0); sold=c[1].number_input("Sold",0); left=c[2].number_input("Leftover",0)
        if st.form_submit_button("Add entry"):
            if prep!=sold+left: st.error("Prepared must equal sold + leftover.")
            elif q("SELECT 1 FROM sales WHERE service_date=%s AND item_id=%s",(str(date),items[item]["id"])): st.error("This item already has an entry for that date.")
            else:
                q("INSERT INTO sales(service_date,item_id,units_prepared,units_sold,leftover_units,day_type,event_flag) VALUES(%s,%s,%s,%s,%s,%s,%s)",(str(date),items[item]["id"],prep,sold,left,day,int(event))); st.rerun()
    s=st.text_input("Search date or item").lower()
    st.dataframe(sales[(sales.service_date.astype(str)+" "+sales["item"]).str.contains(s,regex=False)],hide_index=True)
    if boss:
        rid=st.number_input("Entry ID to delete",0)
        if st.button("Delete entry",disabled=not rid): q("DELETE FROM sales WHERE id=%s",(rid,)); st.rerun()
elif page=="Reports":
    r=pd.DataFrame(q("SELECT * FROM item_report")); r["waste_cost"]=r.waste_cost.astype(float)
    st.bar_chart(r.set_index("item")["waste_cost"]); st.dataframe(r,hide_index=True); st.download_button("Download CSV",r.to_csv(index=False),"item_report.csv")
else:
    st.dataframe(pd.DataFrame(items.values()),hide_index=True)
    with st.form("price"):
        k=st.selectbox("Item",list(items)); cost=st.number_input("Unit cost ₹",1.0); price=st.number_input("Price ₹",1.0)
        if st.form_submit_button("Update"): q("UPDATE items SET unit_cost=%s,price=%s WHERE name=%s",(cost,price,k)); st.rerun()

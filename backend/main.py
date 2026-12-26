"""AbhiFlow - FastAPI + SQLite. Login, menu, POS, inventory (recipe-based), dashboard, CSV export."""
import csv, hashlib, io, os, secrets, sqlite3
from datetime import date, timedelta
from urllib.parse import urlencode, quote
import qrcode
import qrcode.image.svg
from pydantic import Field
from datetime import datetime
from typing import List, Literal, Optional
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("ABHIFLOW_DB", os.path.join(HERE, "abhiflow.db"))
import threading, webbrowser
app = FastAPI(title="AbhiFlow")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, salt TEXT, pw TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price REAL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS ingredients(id INTEGER PRIMARY KEY, name TEXT UNIQUE, unit TEXT, stock REAL DEFAULT 0, reorder REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS recipes(product_id INTEGER, ingredient_id INTEGER, qty REAL);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, number TEXT, created TEXT, cashier TEXT, order_type TEXT,
  subtotal REAL, discount REAL, tax REAL, total REAL, payment TEXT);
CREATE TABLE IF NOT EXISTS order_items(order_id INTEGER, product_id INTEGER, name TEXT, price REAL, qty INTEGER);
CREATE TABLE IF NOT EXISTS stock_movements(id INTEGER PRIMARY KEY, ingredient_id INTEGER, change REAL, reason TEXT, created TEXT);
"""

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def hp(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100_000).hex()

def add_user(c, u, p, role):
    s = secrets.token_hex(8); c.execute("INSERT OR IGNORE INTO users(username,salt,pw,role) VALUES(?,?,?,?)", (u, s, hp(p, s), role))

EXTRA = {"address": "", "shop_phone": "", "upi_id": "", "handle": "", "headline": "Freshly Brewed Coffee Just For You.",
         "footer": "Thank you! Visit again.", "offer_text": "Get 10% off your next cup this week!"}

@app.on_event("startup")
def init():
    old = os.path.join(HERE, "brew" + "desk.db")
    if DB == os.path.join(HERE, "abhiflow.db") and os.path.exists(old) and not os.path.exists(DB): os.rename(old, DB)
    c = db(); c.executescript(SCHEMA)
    c.execute("UPDATE settings SET v='Chai Cafe' WHERE k='shop_name' AND v='Demo Chai Cafe'")
    if os.environ.get("ABHIFLOW_OPEN"): threading.Timer(1.5, webbrowser.open, ["http://localhost:8000"]).start()
    if not c.execute("SELECT 1 FROM users").fetchone():
        add_user(c, "owner", "owner123", "owner")
        c.executemany("INSERT INTO settings VALUES(?,?)", [("shop_name", "Chai Cafe"), ("tax_percent", "5")])
        ing = [("Milk", "ml", 10000, 2000), ("Tea Leaves", "g", 2000, 300), ("Coffee Beans", "g", 2000, 300),
               ("Sugar", "g", 3000, 500), ("Cups", "pcs", 300, 50)]
        c.executemany("INSERT INTO ingredients(name,unit,stock,reorder) VALUES(?,?,?,?)", ing)
        menu = [("Masala Chai", "Tea", 20, {1: 100, 2: 5, 4: 10, 5: 1}), ("Ginger Tea", "Tea", 25, {1: 100, 2: 5, 4: 10, 5: 1}),
                ("Cappuccino", "Coffee", 120, {1: 150, 3: 10, 4: 8, 5: 1}), ("Cold Coffee", "Coffee", 140, {1: 200, 3: 12, 4: 15, 5: 1}),
                ("Black Coffee", "Coffee", 80, {3: 10, 5: 1})]
        for n, cat, pr, rec in menu:
            pid = c.execute("INSERT INTO products(name,category,price) VALUES(?,?,?)", (n, cat, pr)).lastrowid
            c.executemany("INSERT INTO recipes VALUES(?,?,?)", [(pid, i, q) for i, q in rec.items()])
    have = {r["name"] for r in c.execute("PRAGMA table_info(orders)")}
    for col in ("customer", "phone"):
        if col not in have: c.execute(f"ALTER TABLE orders ADD COLUMN {col} TEXT DEFAULT ''")
    c.executemany("INSERT OR IGNORE INTO settings VALUES(?,?)", list(EXTRA.items()))
    c.commit(); c.close()
    import backup; backup.start(DB)

def user(authorization: str = Header(None), token: Optional[str] = Query(None)):
    t = token or (authorization or "").replace("Bearer ", "")
    c = db(); r = c.execute("SELECT u.username,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (t,)).fetchone(); c.close()
    if not r: raise HTTPException(401, "Not logged in")
    return dict(r)

def owner(u=Depends(user)):
    if u["role"] != "owner": raise HTTPException(403, "Owner only")
    return u

class Login(BaseModel): username: str; password: str
class RecipeLine(BaseModel): ingredient_id: int; qty: float = Field(gt=0)
class ProductIn(BaseModel): name: str = Field(min_length=1); category: str = "General"; price: float = Field(gt=0); recipe: List[RecipeLine] = []
class IngIn(BaseModel): name: str = Field(min_length=1); unit: str = "pcs"; stock: float = Field(0, ge=0); reorder: float = Field(0, ge=0)
class Adjust(BaseModel): change: float; reason: str = "adjustment"
class Line(BaseModel): product_id: int; qty: int = Field(ge=1, le=999)
class OrderIn(BaseModel):
    items: List[Line]; order_type: Literal["takeaway", "dine-in"] = "takeaway"; discount: float = Field(0, ge=0)
    payment: Literal["cash", "upi", "card"] = "cash"; customer: str = Field("", max_length=60); phone: str = Field("", max_length=20)
class SettingsIn(BaseModel):
    shop_name: str = Field(min_length=1); tax_percent: float = Field(ge=0, le=100)
    address: str = ""; shop_phone: str = ""; upi_id: str = ""; handle: str = ""; headline: str = ""; footer: str = ""; offer_text: str = ""

def all_settings(c):
    s = {r["k"]: r["v"] for r in c.execute("SELECT * FROM settings")}
    return {**s, "tax_percent": float(s["tax_percent"])}

@app.post("/api/logout")
def logout(authorization: str = Header(""), u=Depends(user)):
    c = db(); c.execute("DELETE FROM sessions WHERE token=?", (authorization.replace("Bearer ", ""),)); c.commit(); c.close(); return {"ok": True}

@app.post("/api/login")
def login(b: Login):
    c = db(); r = c.execute("SELECT * FROM users WHERE username=?", (b.username,)).fetchone()
    if not r or hp(b.password, r["salt"]) != r["pw"]: raise HTTPException(401, "Invalid username or password")
    t = secrets.token_hex(24); c.execute("INSERT INTO sessions VALUES(?,?)", (t, r["id"])); c.commit(); c.close()
    return {"token": t, "username": r["username"], "role": r["role"]}

@app.get("/api/settings")
def get_settings(u=Depends(user)):
    c = db(); s = all_settings(c); c.close(); return s

@app.put("/api/settings")
def put_settings(b: SettingsIn, u=Depends(owner)):
    c = db(); c.executemany("REPLACE INTO settings VALUES(?,?)", [(k, str(v).strip()) for k, v in b.model_dump().items()]); c.commit(); c.close(); return {"ok": True}

@app.get("/api/products")
def products(u=Depends(user)):
    c = db(); out = []
    for p in c.execute("SELECT * FROM products WHERE active=1 ORDER BY category,name"):
        rec = [dict(r) for r in c.execute("SELECT r.ingredient_id,r.qty,i.name FROM recipes r JOIN ingredients i ON i.id=r.ingredient_id WHERE product_id=?", (p["id"],))]
        out.append({**dict(p), "recipe": rec})
    c.close(); return out

def save_recipe(c, pid, recipe):
    c.execute("DELETE FROM recipes WHERE product_id=?", (pid,))
    c.executemany("INSERT INTO recipes VALUES(?,?,?)", [(pid, r.ingredient_id, r.qty) for r in recipe])

@app.post("/api/products")
def add_product(b: ProductIn, u=Depends(owner)):
    c = db(); pid = c.execute("INSERT INTO products(name,category,price) VALUES(?,?,?)", (b.name, b.category, b.price)).lastrowid
    save_recipe(c, pid, b.recipe); c.commit(); c.close(); return {"id": pid}

@app.put("/api/products/{pid}")
def edit_product(pid: int, b: ProductIn, u=Depends(owner)):
    c = db(); c.execute("UPDATE products SET name=?,category=?,price=? WHERE id=?", (b.name, b.category, b.price, pid)); save_recipe(c, pid, b.recipe); c.commit(); c.close(); return {"ok": True}

@app.delete("/api/products/{pid}")
def del_product(pid: int, u=Depends(owner)):
    c = db(); c.execute("UPDATE products SET active=0 WHERE id=?", (pid,)); c.commit(); c.close(); return {"ok": True}

@app.get("/api/ingredients")
def ingredients(u=Depends(user)):
    c = db(); r = [dict(x) | {"low": x["stock"] <= x["reorder"]} for x in c.execute("SELECT * FROM ingredients ORDER BY name")]; c.close(); return r

@app.post("/api/ingredients")
def add_ing(b: IngIn, u=Depends(owner)):
    c = db()
    try: i = c.execute("INSERT INTO ingredients(name,unit,stock,reorder) VALUES(?,?,?,?)", (b.name, b.unit, b.stock, b.reorder)).lastrowid
    except sqlite3.IntegrityError: raise HTTPException(400, "Ingredient already exists")
    c.commit(); c.close(); return {"id": i}

@app.post("/api/ingredients/{iid}/adjust")
def adjust(iid: int, b: Adjust, u=Depends(owner)):
    c = db()
    if not c.execute("UPDATE ingredients SET stock=stock+? WHERE id=? AND stock+?>=0", (b.change, iid, b.change)).rowcount:
        c.close(); raise HTTPException(400, "Stock cannot go below zero")
    c.execute("INSERT INTO stock_movements(ingredient_id,change,reason,created) VALUES(?,?,?,?)", (iid, b.change, b.reason, datetime.now().isoformat(timespec="seconds"))); c.commit(); c.close(); return {"ok": True}

@app.post("/api/orders")
def create_order(b: OrderIn, u=Depends(user)):
    if not b.items: raise HTTPException(400, "Cart is empty")
    c = db(); c.execute("BEGIN IMMEDIATE"); now = datetime.now(); lines = []; sub = 0; need = {}
    for l in b.items:
        p = c.execute("SELECT * FROM products WHERE id=? AND active=1", (l.product_id,)).fetchone()
        if not p or l.qty < 1: raise HTTPException(400, "Invalid item")
        lines.append((p, l.qty)); sub += p["price"] * l.qty
        for r in c.execute("SELECT * FROM recipes WHERE product_id=?", (p["id"],)):
            need[r["ingredient_id"]] = need.get(r["ingredient_id"], 0) + r["qty"] * l.qty
    for iid, q in need.items():
        i = c.execute("SELECT name,stock FROM ingredients WHERE id=?", (iid,)).fetchone()
        if i and i["stock"] < q: c.close(); raise HTTPException(400, f"Not enough stock: {i['name']}")
    sub = round(sub, 2); disc = round(min(b.discount, sub), 2)
    taxp = float(c.execute("SELECT v FROM settings WHERE k='tax_percent'").fetchone()[0])
    tax = round((sub - disc) * taxp / 100, 2); total = round(sub - disc + tax, 2)
    n = c.execute("SELECT COUNT(*) FROM orders WHERE created LIKE ?", (now.strftime("%Y-%m-%d") + "%",)).fetchone()[0] + 1
    num = f"BD-{now:%Y%m%d}-{n:04d}"
    oid = c.execute("INSERT INTO orders(number,created,cashier,order_type,subtotal,discount,tax,total,payment) VALUES(?,?,?,?,?,?,?,?,?)",
                    (num, now.isoformat(timespec="seconds"), u["username"], b.order_type, sub, disc, tax, total, b.payment)).lastrowid
    c.execute("UPDATE orders SET customer=?,phone=? WHERE id=?", (b.customer.strip(), b.phone.strip(), oid))
    for p, q in lines:
        c.execute("INSERT INTO order_items VALUES(?,?,?,?,?)", (oid, p["id"], p["name"], p["price"], q))
        for r in c.execute("SELECT * FROM recipes WHERE product_id=?", (p["id"],)).fetchall():
            c.execute("UPDATE ingredients SET stock=stock-? WHERE id=?", (r["qty"] * q, r["ingredient_id"]))
            c.execute("INSERT INTO stock_movements(ingredient_id,change,reason,created) VALUES(?,?,?,?)", (r["ingredient_id"], -r["qty"] * q, "sale " + num, now.isoformat(timespec="seconds")))
    c.commit(); c.close(); return get_order(oid, u)

@app.get("/api/orders/{oid}")
def get_order(oid: int, u=Depends(user)):
    c = db(); o = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not o: raise HTTPException(404, "Order not found")
    items = [dict(i) for i in c.execute("SELECT name,price,qty FROM order_items WHERE order_id=?", (oid,))]
    s = all_settings(c); c.close()
    if o["payment"] == "upi" and s["upi_id"] and o["total"] > 0:
        data = "upi://pay?" + urlencode({"pa": s["upi_id"], "pn": s["shop_name"], "am": f"{o['total']:.2f}", "cu": "INR", "tn": o["number"]}, quote_via=quote, safe="@")
        label = "Scan to pay by UPI"
    else:
        data = f"{s['shop_name']}\nBill {o['number']}\n{o['created']}\nTotal Rs {o['total']:.2f} ({o['payment']})"
        label = "Scan for bill details"
    upi_qr = svg(data) if label.startswith("Scan to pay") and o["status"] != "paid" else ""
    url = f"{base_url()}/b/{o['token']}"
    qr = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, border=2).to_string().decode()
    return {**s, **dict(o), "items": items, "qr": qr, "qr_data": data, "qr_label": "Scan to download PDF bill", "upi_qr": upi_qr, "bill_url": url}

def span(start, end):
    start = start or date.today(); end = end or start
    if start > end: start, end = end, start
    return start, end

WHERE = "substr(o.created,1,10) BETWEEN ? AND ?"

@app.get("/api/orders")
def list_orders(start: Optional[date] = None, end: Optional[date] = None, u=Depends(user)):
    c = db(); r = [dict(x) for x in c.execute(f"SELECT * FROM orders o WHERE {WHERE} ORDER BY id DESC", tuple(map(str, span(start, end))))]; c.close(); return r

@app.get("/api/dashboard")
def dashboard(start: Optional[date] = None, end: Optional[date] = None, u=Depends(owner)):
    start, end = span(start, end); c = db()
    def totals(a, b):
        t = dict(c.execute(f"SELECT COUNT(*) orders, COALESCE(SUM(subtotal),0) gross, COALESCE(SUM(subtotal-discount),0) net, COALESCE(SUM(total),0) total FROM orders o WHERE {WHERE}", (str(a), str(b))).fetchone())
        t["avg"] = round(t["net"] / t["orders"], 2) if t["orders"] else 0
        return t
    arg = (str(start), str(end)); n = (end - start).days + 1
    q = lambda sql: [dict(r) for r in c.execute(sql, arg)]
    out = {"start": arg[0], "end": arg[1], **totals(start, end),
        "previous": totals(start - timedelta(n), start - timedelta(1)),
        "daily": q(f"SELECT substr(o.created,1,10) day, COUNT(*) orders, SUM(total) total FROM orders o WHERE {WHERE} GROUP BY day ORDER BY day"),
        "top_items": q(f"SELECT i.name, SUM(i.qty) qty, SUM(i.qty*i.price) revenue FROM order_items i JOIN orders o ON o.id=i.order_id WHERE {WHERE} GROUP BY i.name ORDER BY qty DESC LIMIT 5"),
        "payment_mix": q(f"SELECT payment, COUNT(*) orders, SUM(total) amount FROM orders o WHERE {WHERE} GROUP BY payment"),
        "low_stock": [dict(r) for r in c.execute("SELECT name,stock,unit FROM ingredients WHERE stock<=reorder")]}
    c.close(); return out

@app.get("/api/export/orders.csv")
def export_csv(start: Optional[date] = None, end: Optional[date] = None, u=Depends(owner)):
    c = db(); buf = io.StringIO(); w = csv.writer(buf)
    cols = ["number", "created", "cashier", "order_type", "customer", "phone", "subtotal", "discount", "tax", "total", "payment"]
    w.writerow(cols + ["items"])
    safe = lambda v: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
    rng = (str(start or "0000-01-01"), str(end or "9999-12-31"))
    for o in c.execute(f"SELECT * FROM orders o WHERE {WHERE} ORDER BY id", rng).fetchall():
        items = "; ".join(f"{i['name']} x{i['qty']}" for i in c.execute("SELECT name,qty FROM order_items WHERE order_id=?", (o["id"],)))
        w.writerow([safe(o[k]) for k in cols] + [safe(items)])
    c.close()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=orders.csv"})

@app.get("/extra.js")
def extra(): return FileResponse(os.path.join(HERE, "static", "extra.js"))

@app.get("/")
def index(): return FileResponse(os.path.join(HERE, "static", "index.html"))


# ================= v3: AI + advanced features =================
import json, random
from collections import Counter
import httpx

def _stats(c):
    """Shared analytics used by insights, chat and forecast."""
    today = date.today(); d30 = str(today - timedelta(29))
    q = lambda s, a=(): [dict(r) for r in c.execute(s, a)]
    daily = {r["day"]: r["t"] for r in q("SELECT substr(created,1,10) day,SUM(total) t FROM orders WHERE substr(created,1,10)>=? GROUP BY day", (d30,))}
    wk = {}
    for k, v in daily.items(): wk.setdefault(date.fromisoformat(k).weekday(), []).append(v)
    base = sum(daily.values()) / len(daily) if daily else 0
    fc = []
    for i in range(1, 8):
        d = today + timedelta(i); v = wk.get(d.weekday())
        fc.append({"day": str(d), "label": d.strftime("%a"), "pred": round(sum(v) / len(v) if v else base, 2)})
    last7 = sum(v for k, v in daily.items() if k >= str(today - timedelta(6)))
    prev7 = sum(v for k, v in daily.items() if str(today - timedelta(13)) <= k < str(today - timedelta(6)))
    trend = round((last7 - prev7) / prev7 * 100, 1) if prev7 else 0
    hourly = q("SELECT substr(created,12,2) h, COUNT(*) n, SUM(total) t FROM orders WHERE substr(created,1,10)>=? GROUP BY h ORDER BY h", (d30,))
    use = {r["ingredient_id"]: -r["u"] for r in q("SELECT ingredient_id, SUM(change) u FROM stock_movements WHERE change<0 AND reason LIKE 'sale%' AND created>=? GROUP BY ingredient_id", (str(today - timedelta(13)),))}
    stock = []
    for i in q("SELECT * FROM ingredients ORDER BY name"):
        per_day = use.get(i["id"], 0) / 14
        stock.append({**i, "per_day": round(per_day, 1), "days_left": round(i["stock"] / per_day, 1) if per_day else None,
                      "order_qty": round(max(0, per_day * 7 - i["stock"] + i["reorder"]), 0)})
    top = q("SELECT i.name, SUM(i.qty) qty, SUM(i.qty*i.price) rev FROM order_items i JOIN orders o ON o.id=i.order_id WHERE substr(o.created,1,10)>=? GROUP BY i.name ORDER BY qty DESC", (d30,))
    return dict(today=str(today), daily=daily, forecast=fc, last7=round(last7, 2), prev7=round(prev7, 2), trend=trend, hourly=hourly, stock=stock, top=top)

def _pairs(c):
    cnt = Counter()
    for r in c.execute("SELECT a.product_id x, b.product_id y FROM order_items a JOIN order_items b ON a.order_id=b.order_id AND a.product_id<>b.product_id"): cnt[(r["x"], r["y"])] += 1
    out = {}
    for (x, y), n in cnt.most_common(): out.setdefault(x, []).append(y)
    # cold start: fall back to overall bestsellers
    best = [r[0] for r in c.execute("SELECT product_id FROM order_items GROUP BY product_id ORDER BY SUM(qty) DESC LIMIT 4")]
    return out, best

@app.get("/api/ai/pairs")
def ai_pairs(u=Depends(user)):
    c = db(); p, best = _pairs(c); c.close(); return {"pairs": p, "best": best}

@app.get("/api/ai/insights")
def ai_insights(u=Depends(owner)):
    c = db(); s = _stats(c); tips = []
    if s["trend"] >= 10: tips.append({"t": "up", "m": f"Sales are up {s['trend']}% vs the previous 7 days. Keep your best sellers fully stocked."})
    elif s["trend"] <= -10: tips.append({"t": "down", "m": f"Sales dropped {abs(s['trend'])}% vs the previous 7 days. Try a combo offer or a happy-hour discount."})
    for i in s["stock"]:
        if i["days_left"] is not None and i["days_left"] < 3: tips.append({"t": "stock", "m": f"{i['name']} will run out in ~{i['days_left']} days. Order about {int(i['order_qty'])} {i['unit']}."})
    if s["hourly"]:
        pk = max(s["hourly"], key=lambda h: h["n"]); tips.append({"t": "time", "m": f"Peak hour is {pk['h']}:00. Keep extra staff and prepped milk/tea ready before it."})
        slow = min(s["hourly"], key=lambda h: h["n"])
        if slow["h"] != pk["h"]: tips.append({"t": "time", "m": f"{slow['h']}:00 is your slowest hour. A small offer here can lift sales."})
    if len(s["top"]) > 2:
        w = s["top"][-1]; tips.append({"t": "menu", "m": f"{w['name']} is your weakest seller ({int(w['qty'])} in 30 days). Promote it or replace it."})
    best_day = max(s["forecast"], key=lambda f: f["pred"]) if s["forecast"] else None
    if best_day and best_day["pred"]: tips.append({"t": "up", "m": f"{best_day['label']} looks strongest next week (about ₹{best_day['pred']:.0f})."})
    c.close(); return {**s, "tips": tips}

class Ask(BaseModel): question: str = Field(min_length=2, max_length=300)

def _rule_answer(q, s):
    q = q.lower(); money = lambda v: f"₹{v:,.0f}"
    if any(w in q for w in ("forecast", "predict", "tomorrow", "next week", "expect")):
        f = s["forecast"]; return f"Forecast for the next 7 days: {money(sum(x['pred'] for x in f))} total. Tomorrow ≈ {money(f[0]['pred'])}."
    if any(w in q for w in ("stock", "reorder", "run out", "buy", "low")):
        r = [i for i in s["stock"] if i["days_left"] is not None and i["days_left"] < 7]
        return "; ".join(f"{i['name']}: {i['days_left']} days left, order ~{int(i['order_qty'])} {i['unit']}" for i in r) or "Stock looks healthy for the next 7 days."
    if any(w in q for w in ("best", "top", "popular", "selling")):
        return "Top sellers (30 days): " + ", ".join(f"{t['name']} ({int(t['qty'])})" for t in s["top"][:3]) if s["top"] else "No sales yet."
    if any(w in q for w in ("worst", "weak", "slow item", "least")):
        return f"Weakest seller: {s['top'][-1]['name']}." if s["top"] else "No sales yet."
    if any(w in q for w in ("peak", "busy", "hour", "rush")):
        return f"Busiest hour: {max(s['hourly'], key=lambda h: h['n'])['h']}:00." if s["hourly"] else "Not enough data yet."
    if any(w in q for w in ("sales", "revenue", "week", "trend", "growth")):
        return f"Last 7 days: {money(s['last7'])} ({'+' if s['trend'] >= 0 else ''}{s['trend']}% vs previous 7 days)."
    return f"Last 7 days sales: {money(s['last7'])}. Try asking: top sellers, forecast, what to reorder, peak hours."

@app.post("/api/ai/ask")
def ai_ask(b: Ask, u=Depends(owner)):
    c = db(); s = _stats(c); c.close()
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        try:
            ctx = json.dumps({k: s[k] for k in ("last7", "prev7", "trend", "forecast", "hourly", "stock", "top")})[:6000]
            r = httpx.post("https://api.anthropic.com/v1/messages", timeout=25, headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json={"model": os.environ.get("ABHIFLOW_MODEL", "claude-sonnet-4-6"), "max_tokens": 400,
                      "system": "You are AbhiFlow AI, a concise business advisor for a tea & coffee shop in India. Use only the JSON data given. Amounts are in INR. Answer in under 90 words.",
                      "messages": [{"role": "user", "content": f"DATA: {ctx}\nQUESTION: {b.question}"}]})
            r.raise_for_status(); return {"answer": r.json()["content"][0]["text"], "engine": "claude"}
        except Exception: pass
    return {"answer": _rule_answer(b.question, s), "engine": "built-in"}

@app.get("/api/customers")
def customers(u=Depends(owner)):
    c = db(); out = []
    for r in c.execute("SELECT customer name, phone, COUNT(*) visits, SUM(total) spent, MAX(created) last FROM orders WHERE customer<>'' GROUP BY customer, phone ORDER BY spent DESC"):
        d = dict(r); d["points"] = int(d["spent"] // 10); d["tier"] = "Gold" if d["spent"] >= 2000 else "Silver" if d["spent"] >= 800 else "Bronze"; out.append(d)
    c.close(); return out

@app.post("/api/demo/seed")
def seed_demo(u=Depends(owner)):
    """Adds 30 days of realistic sample sales so the AI/analytics have data to learn from."""
    c = db(); prods = [dict(p) for p in c.execute("SELECT * FROM products WHERE active=1")]
    if not prods: c.close(); raise HTTPException(400, "No menu items")
    rnd = random.Random(7); names = ["Ravi", "Anita", "Karan", "Meera", "Sahil", "Priya", "Aman", ""]
    taxp = float(c.execute("SELECT v FROM settings WHERE k='tax_percent'").fetchone()[0]); made = 0
    for back in range(30, 0, -1):
        day = date.today() - timedelta(back); n = rnd.randint(10, 22) + (8 if day.weekday() >= 5 else 0)
        for k in range(n):
            hr = rnd.choices(range(8, 21), weights=[3, 5, 4, 2, 2, 4, 3, 2, 2, 5, 6, 4, 2])[0]
            ts = f"{day}T{hr:02d}:{rnd.randint(0, 59):02d}:00"; pick = rnd.sample(prods, rnd.choice([1, 1, 2, 3]))
            sub = sum(p["price"] * (q := rnd.randint(1, 2)) for p in pick); tax = round(sub * taxp / 100, 2)
            cust = rnd.choice(names); pay = rnd.choice(["cash", "upi", "upi", "card"])
            oid = c.execute("INSERT INTO orders(number,created,cashier,order_type,subtotal,discount,tax,total,payment,customer,phone) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (f"DEMO-{day:%Y%m%d}-{k:03d}", ts, "cashier", rnd.choice(["takeaway", "dine-in"]), sub, 0, tax, round(sub + tax, 2), pay, cust, "9" + str(rnd.randint(10**8, 10**9 - 1)) if cust else "")).lastrowid
            for p in pick:
                q = rnd.randint(1, 2); c.execute("INSERT INTO order_items VALUES(?,?,?,?,?)", (oid, p["id"], p["name"], p["price"], q))
                for r in c.execute("SELECT * FROM recipes WHERE product_id=?", (p["id"],)).fetchall():
                    c.execute("INSERT INTO stock_movements(ingredient_id,change,reason,created) VALUES(?,?,?,?)", (r["ingredient_id"], -r["qty"] * q, "sale demo", ts))
            made += 1
    c.commit(); c.close(); return {"orders": made}

import v4  # noqa: customer menu, payments, messaging

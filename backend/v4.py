import hashlib, hmac, os, secrets, socket, threading, time
from datetime import datetime, timedelta
from urllib.parse import quote
import httpx, qrcode, qrcode.image.svg
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fpdf import FPDF
import main
from main import app, db, owner, user, OrderIn, create_order, get_order, all_settings, HERE

E = os.environ.get
def svg(d): return qrcode.make(d, image_factory=qrcode.image.svg.SvgPathImage, border=2).to_string().decode()
def base_url():
    url = E("PUBLIC_URL") or E("RENDER_EXTERNAL_URL")
    if url: return url.rstrip("/")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]
    except OSError: ip = "localhost"
    finally: s.close()
    return f"http://{ip}:{E('PORT', '8000')}"
main.svg, main.base_url = svg, base_url

def run(sql, a=()):
    c = db(); r = [dict(x) for x in c.execute(sql, a).fetchall()]; c.commit(); c.close(); return r

@app.on_event("startup")
def migrate():
    have = {r["name"] for r in run("PRAGMA table_info(orders)")}
    for col, d in (("token", ""), ("status", "paid")):
        if col not in have: run(f"ALTER TABLE orders ADD COLUMN {col} TEXT DEFAULT '{d}'")
    run("UPDATE orders SET token=lower(hex(randomblob(16))) WHERE token=''")
    run("CREATE TRIGGER IF NOT EXISTS tk AFTER INSERT ON orders BEGIN UPDATE orders SET token=lower(hex(randomblob(16))) WHERE id=NEW.id; END")
    run("CREATE TABLE IF NOT EXISTS optin(phone TEXT PRIMARY KEY, name TEXT, token TEXT, last TEXT DEFAULT '', active INTEGER DEFAULT 1)")
    run("DELETE FROM users WHERE role='cashier'")
    if E("OWNER_PASSWORD"):
        salt = secrets.token_hex(8); run("UPDATE users SET salt=?,pw=? WHERE role='owner'", (salt, main.hp(E("OWNER_PASSWORD"), salt)))
    threading.Thread(target=loop, daemon=True).start()

def num(p):
    d = "".join(x for x in p if x.isdigit()); return "91" + d if len(d) == 10 else d

def whatsapp(phone, template, params):
    if not (E("WHATSAPP_TOKEN") and E("WHATSAPP_PHONE_ID") and template): return False
    try:
        httpx.post(f"https://graph.facebook.com/{E('WHATSAPP_API_VERSION', 'v23.0')}/{E('WHATSAPP_PHONE_ID')}/messages", timeout=15,
            headers={"Authorization": "Bearer " + E("WHATSAPP_TOKEN")},
            json={"messaging_product": "whatsapp", "to": num(phone), "type": "template", "template": {"name": template, "language": {"code": E("WHATSAPP_LANG", "en")},
                  "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}]}}).raise_for_status()
        return True
    except httpx.HTTPError: return False

def offers(send=True):
    c = db(); s = all_settings(c); c.close(); due = []
    cut = (datetime.now() - timedelta(5)).isoformat()
    for r in run("SELECT * FROM optin WHERE active=1 AND last<?", (cut,)):
        msg = f"Hi {r['name'] or 'there'}! {s['offer_text']} - {s['shop_name']}. Stop: {base_url()}/stop/{r['token']}"
        if send and whatsapp(r["phone"], E("WHATSAPP_OFFER_TEMPLATE"), [r["name"] or "there", s["offer_text"], f"{base_url()}/stop/{r['token']}"]): mark(r["phone"])
        else: due.append({**r, "link": f"https://wa.me/{num(r['phone'])}?text={quote(msg)}"})
    return due
def mark(p): run("UPDATE optin SET last=? WHERE phone=?", (datetime.now().isoformat(), p))
def loop():
    while True:
        try: offers()
        except Exception as e: print("offers:", e)
        time.sleep(3600)

def optin(name, phone):
    if len(num(phone)) >= 10: run("INSERT OR IGNORE INTO optin(phone,name,token) VALUES(?,?,?)", (phone, name, secrets.token_hex(12)))

@app.post("/api/optin")
def add_optin(b: dict, u=Depends(owner)): optin(str(b.get("name", ""))[:60], str(b.get("phone", ""))[:20]); return {}
@app.get("/api/offers")
def due(u=Depends(owner)): return offers(False)
@app.post("/api/offers/sent")
def sent(b: dict, u=Depends(owner)): mark(str(b.get("phone"))); return {}
@app.get("/stop/{t}")
def stop(t: str): run("UPDATE optin SET active=0 WHERE token=?", (t,)); return HTMLResponse("<h2>You will not receive more offers.</h2>")

def send(o):
    text = f"{o['shop_name']} bill {o['number']}: Rs {o['total']:.2f}. PDF: {o['bill_url']}"
    ok = whatsapp(o["phone"], E("WHATSAPP_BILL_TEMPLATE"), [o["number"], f"{o['total']:.2f}", o["bill_url"]]) if o["phone"] else False
    return {"sent": ok, "text": text, "phone": num(o["phone"])}
@app.post("/api/send/{oid}")
def send_bill(oid: int, u=Depends(user)): return send(get_order(oid, u))

def bill(t):
    r = run("SELECT id FROM orders WHERE token=?", (t,))
    if not r: raise HTTPException(404, "Bill not found")
    return get_order(r[0]["id"], {})

def pay_info(o):
    return {"number": o["number"], "total": o["total"], "paid": o["status"] == "paid", "items": o["items"], "shop": o["shop_name"],
            "upi": o["qr_data"] if o["qr_data"].startswith("upi:") else "", "upi_qr": o["upi_qr"], "gateway": bool(E("RAZORPAY_KEY_ID") and E("RAZORPAY_KEY_SECRET"))}

@app.get("/b/{t}.pdf")
def pdf(t: str):
    o = bill(t); p = FPDF(format="A5"); p.add_page()
    safe = lambda v: str(v).encode("latin-1", "replace").decode("latin-1")
    def line(text, size=11, style="", align="C"): p.set_font("Helvetica", style, size); p.multi_cell(0, 7, safe(text), align=align, new_x="LMARGIN", new_y="NEXT")
    p.set_text_color(21, 101, 245); line(o["shop_name"], 20, "B"); p.set_text_color(40, 25, 15)
    line(f"{o['address']} {o['shop_phone']}"); line(f"{o['number']}  |  {o['created'].replace('T', ' ')}")
    p.set_draw_color(201, 162, 39); p.line(10, p.get_y() + 2, 138, p.get_y() + 2); p.ln(5)
    for i in o["items"]: line(f"{i['name']} x {i['qty']}  -  Rs {i['price'] * i['qty']:.2f}")
    line(f"Discount Rs {o['discount']:.2f} | Tax Rs {o['tax']:.2f}")
    line(f"TOTAL Rs {o['total']:.2f} ({'PAID' if o['status'] == 'paid' else 'UNPAID'})", 15, "B"); line(o["footer"])
    return Response(bytes(p.output()), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={o['number']}.pdf"})

@app.get("/b/{t}")
@app.get("/menu")
def customer_page(t: str = ""): return FileResponse(os.path.join(HERE, "static", "menu.html"))
@app.get("/api/public/bill/{t}")
def public_bill(t: str): return pay_info(bill(t))
@app.get("/api/public/menu")
def public_menu():
    c = db(); s = all_settings(c); c.close()
    return {"shop": s["shop_name"], "items": run("SELECT id,name,category,price FROM products WHERE active=1 ORDER BY category,name")}

@app.post("/api/public/order")
def public_order(b: OrderIn, offers: bool = False):
    if len(num(b.phone)) < 10: raise HTTPException(400, "Enter a valid mobile number")
    if len(b.items) > 30 or any(l.qty > 20 for l in b.items): raise HTTPException(400, "Order too large, please ask at the counter")
    b.discount = 0; o = create_order(b, {"username": "customer"})
    run("UPDATE orders SET status='unpaid' WHERE id=?", (o["id"],))
    if offers: optin(b.customer, b.phone)
    o = get_order(o["id"], {}); send(o); return {"token": o["token"]}

def rz(path, body):
    r = httpx.post("https://api.razorpay.com/v1/" + path, json=body, auth=(E("RAZORPAY_KEY_ID", ""), E("RAZORPAY_KEY_SECRET", "")), timeout=20)
    if r.is_error: raise HTTPException(502, "Payment gateway error")
    return r.json()
@app.post("/api/public/pay/{t}")
def pay(t: str):
    o = bill(t)
    if o["status"] == "paid": raise HTTPException(400, "Already paid")
    x = rz("orders", {"amount": round(o["total"] * 100), "currency": "INR", "receipt": o["number"], "notes": {"bill": t}})
    return {"key": E("RAZORPAY_KEY_ID"), "order_id": x["id"], "amount": x["amount"]}
@app.post("/api/public/verify/{t}")
def verify(t: str, b: dict):
    oid, pid = str(b.get("razorpay_order_id")), str(b.get("razorpay_payment_id"))
    good = hmac.new(E("RAZORPAY_KEY_SECRET", "").encode(), f"{oid}|{pid}".encode(), hashlib.sha256).hexdigest()
    if not E("RAZORPAY_KEY_SECRET") or not hmac.compare_digest(good, str(b.get("razorpay_signature"))): raise HTTPException(400, "Payment not verified")
    x = httpx.get("https://api.razorpay.com/v1/orders/" + oid, auth=(E("RAZORPAY_KEY_ID"), E("RAZORPAY_KEY_SECRET")), timeout=20).json()
    if x.get("notes", {}).get("bill") != t: raise HTTPException(400, "Payment does not match this bill")
    run("UPDATE orders SET status='paid' WHERE token=?", (t,)); return {}

@app.get("/api/pending")
def pending(u=Depends(owner)):
    return [{**o, "items": run("SELECT name,qty FROM order_items WHERE order_id=?", (o["id"],))} for o in run("SELECT * FROM orders WHERE status='unpaid' ORDER BY id DESC")]
@app.post("/api/pending/{oid}/{action}")
def act(oid: int, action: str, u=Depends(owner)):
    r = run("SELECT number FROM orders WHERE id=? AND status='unpaid'", (oid,))
    if not r: raise HTTPException(404, "Order not found")
    if action == "paid": run("UPDATE orders SET status='paid' WHERE id=?", (oid,))
    elif action == "cancel":
        for m in run("SELECT ingredient_id i, change q FROM stock_movements WHERE reason=?", ("sale " + r[0]["number"],)):
            run("UPDATE ingredients SET stock=stock-? WHERE id=?", (m["q"], m["i"]))
        run("DELETE FROM stock_movements WHERE reason=?", ("sale " + r[0]["number"],))
        run("DELETE FROM order_items WHERE order_id=?", (oid,)); run("DELETE FROM orders WHERE id=?", (oid,))
    return {}
@app.get("/api/menu-qr")
def menu_qr(u=Depends(owner)): return {"url": base_url() + "/menu", "qr": svg(base_url() + "/menu")}

app.mount("/s", StaticFiles(directory=os.path.join(HERE, "static")), name="s")

@app.get("/api/analytics")
def analytics(start: str, end: str, u=Depends(owner)):
    return run("SELECT COALESCE(p.category,'Other') category, SUM(i.qty*i.price) amount FROM order_items i JOIN orders o ON o.id=i.order_id LEFT JOIN products p ON p.id=i.product_id WHERE substr(o.created,1,10) BETWEEN ? AND ? GROUP BY category", (start, end))

import os, sys, tempfile
os.environ["ABHIFLOW_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from fastapi.testclient import TestClient
from datetime import date, timedelta
from main import app, db

def test_flow():
    with TestClient(app) as c:
        assert c.post("/api/login", json={"username": "owner", "password": "bad"}).status_code == 401
        tok = c.post("/api/login", json={"username": "owner", "password": "owner123"}).json()["token"]
        h = {"Authorization": "Bearer " + tok}
        ct = h
        prods = c.get("/api/products", headers=h).json(); assert len(prods) == 5
        milk_before = [i for i in c.get("/api/ingredients", headers=h).json() if i["name"] == "Milk"][0]["stock"]
        o = c.post("/api/orders", headers=ct, json={"items": [{"product_id": [p for p in prods if p["name"] == "Masala Chai"][0]["id"], "qty": 2}], "discount": 5, "payment": "upi"}).json()
        assert o["subtotal"] > 0 and o["total"] > 0 and o["number"].startswith("BD-")
        milk_after = [i for i in c.get("/api/ingredients", headers=h).json() if i["name"] == "Milk"][0]["stock"]
        assert milk_after < milk_before
        d = c.get("/api/dashboard", headers=h).json(); assert d["orders"] == 1 and d["payment_mix"][0]["payment"] == "upi"
        assert "BD-" in c.get("/api/export/orders.csv?token=" + tok).text
        assert c.post("/api/orders", headers=ct, json={"items": []}).status_code == 400
        # QR + customer, previous days, stock guard
        st = c.get("/api/settings", headers=h).json(); st["upi_id"] = "shop@upi"
        assert c.put("/api/settings", headers=h, json=st).status_code == 200
        pid = prods[0]["id"]
        o2 = c.post("/api/orders", headers=ct, json={"items": [{"product_id": pid, "qty": 1}], "payment": "upi", "customer": "Ravi"}).json()
        assert o2["qr"].startswith("<svg") and o2["upi_qr"] == "" and "pa=shop@upi" in o2["qr_data"] and f"am={o2['total']:.2f}" in o2["qr_data"]
        old = str(date.today() - timedelta(1))
        x = db(); x.execute("UPDATE orders SET created=? WHERE id=?", (old + "T10:00:00", o2["id"])); x.commit(); x.close()
        y = c.get(f"/api/dashboard?start={old}", headers=h).json(); assert y["orders"] == 1
        assert c.get("/api/dashboard", headers=h).json()["previous"]["orders"] == 1
        assert c.post("/api/orders", headers=ct, json={"items": [{"product_id": pid, "qty": 999}]}).status_code == 400
def test_public():
    with TestClient(app) as c:
        h = {"Authorization": "Bearer " + c.post("/api/login", json={"username": "owner", "password": "owner123"}).json()["token"]}
        pid = c.get("/api/public/menu").json()["items"][0]["id"]
        t = c.post("/api/public/order?offers=true", json={"items": [{"product_id": pid, "qty": 1}], "phone": "9876543210", "payment": "upi"}).json()["token"]
        assert c.get(f"/b/{t}.pdf").content.startswith(b"%PDF") and c.get("/menu").status_code == 200
        assert not c.get(f"/api/public/bill/{t}").json()["paid"]
        oid = c.get("/api/pending", headers=h).json()[0]["id"]
        assert c.post(f"/api/send/{oid}", headers=h).json()["phone"] == "919876543210"
        assert c.get("/api/offers", headers=h).json() and c.get("/api/menu-qr", headers=h).json()["qr"].startswith("<svg")
        assert c.post(f"/api/pending/{oid}/cancel", headers=h).status_code == 200
        for p in ("/s/theme.css", "/s/v4.js", "/extra.js"): assert c.get(p).status_code == 200

def test_ai():
    with TestClient(app) as c:
        h = {"Authorization": "Bearer " + c.post("/api/login", json={"username": "owner", "password": "owner123"}).json()["token"]}
        assert c.post("/api/demo/seed", headers=h).json()["orders"] > 300
        i = c.get("/api/ai/insights", headers=h).json(); assert len(i["forecast"]) == 7 and i["tips"]
        assert "answer" in c.post("/api/ai/ask", headers=h, json={"question": "what to reorder?"}).json()
        assert c.get("/api/customers", headers=h).json()[0]["tier"]
        assert c.get("/api/ai/pairs", headers=h).json()["best"]
if __name__ == "__main__": test_flow(); test_public(); test_ai(); print("ALL TESTS PASSED")

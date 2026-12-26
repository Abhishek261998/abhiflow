"""Google Drive backup: uploads a copy of the database whenever it changes."""
import base64, hashlib, os, sqlite3, tempfile, threading, time
from datetime import datetime
import httpx

def snapshot(db_path):
    fd, tmp = tempfile.mkstemp(); os.close(fd)
    src, dst = sqlite3.connect(db_path), sqlite3.connect(tmp)
    src.backup(dst); src.close()
    dst.execute("DELETE FROM sessions"); dst.commit(); dst.execute("VACUUM"); dst.close()
    with open(tmp, "rb") as f: data = f.read()
    os.remove(tmp); return data

def upload(data):
    r = httpx.post(os.environ["BACKUP_URL"], follow_redirects=True, timeout=60, json={
        "key": os.environ.get("BACKUP_KEY", ""), "name": f"abhiflow-{datetime.now():%Y-%m-%d_%H-%M}.db",
        "data": base64.b64encode(data).decode()})
    r.raise_for_status()
    if r.text.strip() != "OK": raise RuntimeError("Drive script replied: " + r.text[:100])

def start(db_path):
    if not os.environ.get("BACKUP_URL"): return
    def loop():
        last = None
        while True:
            try:
                data = snapshot(db_path); h = hashlib.sha256(data).hexdigest()
                if h != last: upload(data); last = h; print("Drive backup done")
            except Exception as e: print("Drive backup failed:", type(e).__name__)
            time.sleep(300)
    threading.Thread(target=loop, daemon=True).start()

# AbhiFlow
Tea & Coffee shop management — SS IT TECHNO & SERVICE blueprint, MVP scope:
login + roles, shop settings, menu, POS billing + receipt, recipe-based inventory, daily dashboard, CSV export.

## Run
- Windows: double-click `run.bat`  |  Linux/Mac: `./run.sh`
- Open http://localhost:8000 (API docs: /docs)

## Test checklist
1. Cashier: tap items → add discount → Confirm → receipt shows.
2. Owner > Inventory: milk/tea/cups stock reduced by recipe; adjust stock or record wastage.
3. Owner > Dashboard: orders, net sales, AOV, top items, payment mix, low stock.
4. Owner > Menu: add item with recipe, change tax %, Export CSV.
5. Cashier must NOT see Menu/Dashboard (API returns 403).
Automated: `pip install pytest && python tests/smoke_test.py`

## Known limits (MVP)
Single shop (no multi-tenant/branches), no offline sync, no printer/UPI integration, demo passwords — change before real use.
Reset data: delete `backend/abhiflow.db`.

## v3 additions
- Premium dark glass UI, smart upsell chips at billing (learns from past orders)
- AI tab: 7-day sales forecast, hourly demand, smart reorder quantities, auto insights, ask-in-plain-English chat
- Customers tab with loyalty points and tiers
- Optional Claude-powered chat: set `ANTHROPIC_API_KEY` (works offline with built-in analytics otherwise)
- Owner > AI > 'Load 30 days demo data' to try the AI instantly

## v4
- Brown/gold/white theme. Cashier login removed; customers order from Owner > Menu QR.
- Phone must be on the same Wi-Fi as the PC (or set PUBLIC_URL to your hosted HTTPS address).
- Without Razorpay keys: UPI QR (set UPI ID in Menu > settings), no online card payment, owner marks orders paid.
- Without WhatsApp Cloud API: bill and offers are sent with one tap. Automatic sending needs approved templates
  (bill: number, amount, link | offer: name, offer text, stop link). Offers run only while the server is running.

## Deploy: GitHub + Render
1. `git init && git add . && git commit -m "AbhiFlow" && git branch -M main`
2. Create an empty private GitHub repo, then `git remote add origin <repo-url> && git push -u origin main`
3. Render > New > Blueprint > select the repo. Enter a strong `OWNER_PASSWORD`. Username: `owner`.

On Render's free plan the SQLite data is lost on restart/redeploy. For real use, take a paid plan, add a disk mounted at `/var/data` and set `ABHIFLOW_DB=/var/data/abhiflow.db`.

# SCB Connect Transaction Tracker

ระบบรับแจ้งเตือนธุรกรรมจาก LINE SCB Connect ผ่าน MacroDroid บันทึกลง Supabase และมี Dashboard สำหรับดูรายการ ค้นหา กรอง และจัดหมวดหมู่ด้วยตนเอง

## ความสามารถ

- `POST /api/v1/transactions/ingest` รับข้อความจาก MacroDroid, เก็บข้อความดิบ, แกะธุรกรรม และป้องกันรายการซ้ำ
- Dashboard แสดงยอดเงินเข้า/ออกและรายการล่าสุดสูงสุด 500 รายการ
- ค้นหา กรองตามประเภท/หมวดหมู่ แก้หมวดหมู่และบันทึกโน้ต พร้อมดาวน์โหลด CSV
- Dashboard API ใช้ Basic Auth แยกจาก webhook secret
- `/health` สำหรับตรวจสถานะ API

## ตั้งค่า

คัดลอก `.env.example` เป็น `.env` ที่โฟลเดอร์หลัก แล้วกรอกค่าจริง:

```text
SUPABASE_URL=...
SUPABASE_KEY=...
WEBHOOK_SECRET=...
DASHBOARD_USERNAME=...
DASHBOARD_PASSWORD=...
```

ใช้ Supabase key ฝั่ง server เท่านั้น และตั้ง `DASHBOARD_PASSWORD` เป็นรหัสผ่านที่เดายาก อย่า commit `.env`

ตรวจว่ารัน migration `supabase/migrations/001_init_transactions.sql` ใน Supabase แล้ว

## รันบนเครื่อง

จาก PowerShell ที่โฟลเดอร์หลักของ repo:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

เปิด `http://127.0.0.1:8000` เพื่อใช้ Dashboard, `http://127.0.0.1:8000/docs` สำหรับ API docs และ `http://127.0.0.1:8000/health` เพื่อตรวจสถานะ

## รันด้วย Docker Compose

เมื่อตั้งค่า `.env` แล้ว:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f api
```

บริการ bind ที่ `127.0.0.1:8000` เพื่อให้ Cloudflare Tunnel บนเครื่องเดียวกันส่งต่อได้ โดยไม่เปิดพอร์ต API ให้เครือข่าย LAN โดยตรง หยุดด้วย `docker compose down`

## Cloudflare Workers target

มี target แยกสำหรับ Cloudflare Workers โดยไม่เปลี่ยน Docker/local app เดิม ไฟล์หลักคือ `worker.py`, `wrangler.jsonc`, `backend/app/workers_app.py` และ `backend/app/workers_store.py` การเชื่อม Supabase ใช้ Workers Fetch API แทน Python socket client และ Dashboard ใช้ Workers Static Assets

ต้องใช้ Python 3.13 ขึ้นไปกับ `uv`:

```powershell
uv sync
Copy-Item .dev.vars.example .dev.vars
```

กรอก `.dev.vars` สำหรับ local Worker แล้วรัน:

```powershell
uv run pywrangler dev
```

เปิด `http://127.0.0.1:8787/health` และ Dashboard บน port `8787` เพื่อทดสอบก่อน deploy

เมื่อตั้ง Cloudflare `workers.dev` subdomain แล้ว ให้ล็อกอินและ deploy:

```powershell
uv run pywrangler login
uv run pywrangler deploy
```

จากนั้นเพิ่ม Secrets ใน **Workers & Pages → scb-tx-tracker → Settings → Variables and Secrets**: `SUPABASE_URL`, `SUPABASE_KEY`, `WEBHOOK_SECRET`, `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD` ห้ามคัดลอก `.env` หรือ `.dev.vars` เข้า Git และยังไม่ต้องเปลี่ยน MacroDroid จนกว่า Worker จะผ่านการทดสอบ ingest, Dashboard และการบันทึก Supabase

Python Workers รองรับ FastAPI ผ่าน ASGI และเสิร์ฟ frontend ผ่าน Static Assets; ตรวจ dependency ทุกครั้ง เพราะ Workers รองรับแพ็กเกจ Python เฉพาะที่เข้ากับ runtime นี้

## ตั้ง MacroDroid

ยิง HTTP `POST` ไปที่:

```text
https://<your-tunnel-host>/api/v1/transactions/ingest
```

ตั้ง `Content-Type: application/json`, header `X-Webhook-Secret` ให้ตรงกับ `.env` และ body ตัวอย่าง:

```json
{"message":"รายการเงินออก 200.25 บาท จากบัญชี X-0000 วันที่ 06/12/2026 @16:45 ยอดเงินที่ใช้ได้ 13,301.25 บาท"}
```

`X-Webhook-Secret` ใช้เฉพาะ MacroDroid ส่วน Dashboard ใช้ `DASHBOARD_USERNAME` และ `DASHBOARD_PASSWORD`

## API ของ Dashboard

- `GET /api/v1/transactions?limit=200` — อ่านรายการ; รองรับ `tx_type=INCOME|EXPENSE` และ `category`
- `GET /api/v1/categories` — รายชื่อหมวดหมู่
- `PATCH /api/v1/transactions/{id}` — แก้ `category` และ `note`

API ทั้งสามเส้นทางต้องยืนยันตัวตนด้วย HTTP Basic Auth บนหน้า Dashboard

## ทดสอบ

```powershell
python -m pytest backend\tests
```

ข้อมูลตัวอย่างใช้บัญชีสมมติ `X-0000` เท่านั้น ห้ามนำข้อความแจ้งเตือนจริงหรือเลขบัญชีจริงเข้า repo

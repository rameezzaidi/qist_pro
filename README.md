# QistPro — Installment (Qist) Management SaaS

Python (FastAPI) + React. Roles: Super Admin, Admin, Accountant. Single / multi branch.

## Folder kahan rakhna hai
Zip ko kisi bhi folder mein extract karein, maslan `D:\qistpro`. Andar ka structure na badlein.

    qistpro/
      start.bat            Windows: double-click se server
      backend/             Python API, scheduler, database
        .env               (optional) .env.example ko copy karke banayein
        seed_demo.py       demo data
        create_admin.py    live super admin
      frontend/            React source (dist/ pehle se built hai)

## Chalana (Python 3.10+)
Windows: `start.bat` double-click, phir http://127.0.0.1:8000

Manual (commands `backend` folder mein):

    python -m venv .venv
    .venv\Scripts\activate          (Linux/Mac: source .venv/bin/activate)
    pip install -r requirements.txt
    python seed_demo.py             (sirf demo ke liye)
    uvicorn app.main:app --port 8000

## Demo logins (seed_demo.py ke baad)
| Role | Email | Password |
|---|---|---|
| Super Admin | super@qistpro.pk | Super@123 |
| Admin | admin@alnoor.pk | Admin@123 |
| Accountant | accounts@alnoor.pk | Account@123 |

## Live use
Demo database use NA karein. `backend/qistpro.db` delete karke `python create_admin.py` chalayein,
phir super admin se companies banayein. PostgreSQL ke liye `.env` mein `DATABASE_URL` set karein.
Internet par HTTPS (reverse proxy) ke peechay chalayein aur database ka backup rakhein.

## Products, stock, returns aur complaints
- Products admin banata hai; Stock in admin aur accountant, transfer aur adjust sirf admin.
- New Sale mein product chunein to us branch ka stock khud kam hota hai; contract cancel par wapas aata hai.
- Return: request koi bhi kare, approve sirf admin. Resellable item stock mein wapas jata hai, baqaya khatam ho jata hai.
- Complaints: priority ke hisaab se due time (1 / 3 / 7 din), assign, notes aur resolution.
- Purane database mein demo products dalne ke liye: `python seed_modules.py`

## Auto reminders aur scheduler
- Server chalte hue har 60 minute (JOB_INTERVAL_MINUTES) late fee lagti hai aur reminders queue hote hain.
- `.env` mein WhatsApp Cloud API ya SMS gateway set ho to khud send hote hain.
- Keys na hon to reminders "pending" rehte hain: WhatsApp button se aik click mein bhejein.
- Server band ho (ya serverless hosting jaise Vercel) to background job nahi chalta.

## Frontend mein tabdeeli (Node 18+)
`frontend` folder mein: `npm install`, `npm run dev` (http://localhost:5173), phir `npm run build`.

## Tests
`backend` folder mein: `pip install pytest` phir `python -m pytest tests`

## Naye features (version 2)

| Feature | Kahan |
|---|---|
| Excel import (purane customers + adhoori qistein) | Excel Import (admin) |
| CNIC / photo / agreement upload, printable agreement | Contract screen |
| Daily cash closing (din lock ho jata hai; admin reopen kar sakta hai) | Cash Closing |
| Automatic backup (roz, aakhri 14) | Super admin > Backup; files `backend/backups/` |
| Recovery officer phone screen | Users & Roles se "Recovery officer" banayein, Defaulters se customers assign karein |
| Follow-up, promise date, blacklist | Defaulters & Recovery |
| Early settlement discount | Contract screen; % Settings mein |
| Sale approval | Settings mein limit (0 = band) |
| Supplier ledger | Supplier Ledger; Stock In mein supplier chunein |
| Customer portal | `/portal`; Contract screen se "Portal PIN" |

Demo recovery officer: `officer@alnoor.pk` / `Officer@123`.
Portal demo: CNIC `42101-1000000-1`, PIN `123456`. Demo logins live server par use na karein.

**Phone / portal bahar se chalane ke liye** server ko online host karna hoga (HTTPS ke saath).
Location aur "Install app" sirf HTTPS (ya usi PC par localhost) par chalte hain.
Online payment gateway connected nahi hai: customer transaction ID bhejta hai, staff bank/wallet mein check karke verify karta hai.
Agreement ki wording sample hai; istemal se pehle wakeel se check karwayein.

## IMEI / serial tracking aur Profit & Loss

- **IMEI / Serials:** Stock In karte waqt numbers likhein (har line par ek), ya pehle se mojood stock ke liye "Register serials". New Sale mein number chunein. Transfer aur Adjust mein bhejne wale numbers likhein.
- **Profit & Loss** (admin): sale ka munafa sale wali date par gina jata hai. Haath se likhe item (jin ki cost maloom nahi) munafe mein shamil nahi hote.

## 1000-record demo data

`backend\seed_bulk.py` demo company (admin@alnoor.pk) mein har module ke 1000+ records banata hai:
1000 customers (profile, guarantor, document), 1000 products, suppliers, sales, payments, returns,
complaints, follow-ups, expenses waghera. Pehle backup banata hai aur sirf ek dafa chalta hai.
Customer profile: Customers screen par kisi bhi naam par click karein.
Sirf testing ke liye; asli data wale database par na chalayein.

## Markup / interest aur due dates (admin)

Menu: **Charges & Due Dates**. Markup ka tareeqa (ek dafa % ya har mahine %), installments ke hisaab se alag rate,
minimum down payment, due ka din, late fee, grace days, settlement discount aur approval limit.
Staff ko markup ya first due date badalne se roka ja sakta hai. Ye rules nayi sales par lagte hain.
Purane contract par admin **Change markup** aur installment ke samne **Change date** istemal kare (reason lazmi).

## Accounting, security and restore testing

- **Ledger & Trial Balance** (admin): double-entry vouchers are posted automatically from sales, receipts, voids, returns, cancellations, stock, supplier entries, expenses and cash closing. Old entries are never edited; changes appear as correcting entries. Existing data is posted on first use. There is no manual journal voucher or opening cash/bank balance entry yet.
- **Contract profit**: cost, principal, markup, collected, outstanding and realized profit (in proportion to money collected).
- **Payment allocation**: a preview before saving and a breakdown on every receipt. Overdue first, then due today, then advance. Amounts above the outstanding balance are refused.
- **Security**: uploaded documents are encrypted; 5 wrong passwords or PINs lock an account for 15 minutes; a customer must replace the PIN issued by the shop; logins and document views are in the audit log.
- **Backups**: each daily backup is restored into an empty database and checked. To restore one, stop the app and run `python restore.py` inside `backend`.

**Important:** `backend/.doc-key` is created on first start. Copy it to a safe place, separately from the database. Without it, uploaded documents cannot be opened.

## Message boxes aur Quick plans
- Browser ke alert/confirm ki jagah animated message boxes (`ask()` aur toasts). Naye confirm ke liye `const { ask } = useApp()` istemal karein.
- New Sale par "Quick plans": price aur down payment likhte hi har qist-plan (kitni qistein, markup, total) ready milta hai. Down payment 10/20/30/50% ek click mein, aur "Customer can pay per installment" likhne par kam se kam qistein wala plan khud chun lena.

## Dropdowns and loaders (v10)
- Every dropdown is a searchable Select2-style list (type to filter, arrow keys + Enter, Esc to close).
- Tables show shimmering placeholder rows with a spinner until data arrives; a thin progress bar runs at the top while any request is in flight.
- Tables use a Crystal Reports style grid: bordered cells, steel-blue header, row numbers, alternate row shading and a footer band with record count and page.
- The loader is animated (orbiting rings, pulsing logo, progress line) and tables show placeholder rows while loading.

## Live deployment (Vercel + Neon)
Two Vercel projects from this repo: `backend` (FastAPI, root directory `backend`) and `frontend` (Vite, root directory `frontend`).
Backend environment variables: `DATABASE_URL` (Neon address), `SECRET_KEY`, `DOC_KEY` (keep a copy: it decrypts uploaded documents), `CRON_SECRET`, `DISABLE_SCHEDULER=1`.
Frontend: in `frontend/vercel.json` replace `BACKEND-URL` with the backend's Vercel domain.
Automatic jobs (late fees, reminders, ledger) run through Vercel Cron (`backend/vercel.json`, daily). File backups are for SQLite only; on Neon use its built-in point-in-time restore.

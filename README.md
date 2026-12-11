# Buildline CRM

A mobile-first, self-hosted construction sales CRM. Python 3.10+ standard library, SQLite persistent database, vanilla JavaScript and CSS. No external package installation or API keys are required.

## Run locally

```bash
CRM_DEMO=1 python3 app.py
```
Open `http://127.0.0.1:8000`. Demo owner: `owner@buildline.local`, password `DemoBuildline2026!`. Demo salesperson: `rep1@buildline.local` with the same password. Sample data is fictional. Demo initialization only applies to a new database. Never expose demo accounts on the public internet.

## Start a real database

```bash
CRM_DB=./data/live.sqlite3 CRM_ADMIN_EMAIL=owner@example.com CRM_ADMIN_PASSWORD='replace-with-a-unique-long-password' python3 app.py
```
The owner credentials are initialized only if the database has no users. Admin center can create, edit or deactivate accounts and reset passwords. Store credentials securely; do not commit them. Keep the database outside the repository.

## Features

- Responsive navigation, dark/light themes, mobile card views, leaderboards and top-three ranking cards.
- Dashboard with date/branch filters, signed sales, conversion, lead results, appointments, outstanding collections.
- Lead entry, assignment, customer details, source, dates, results, notes, searches, and phone links.
- Sold leads create linked projects; managers/admins edit contract amounts, signed dates, costs, finance type, collections and production status. Cancellation synchronizes the lead and excludes the contract from net signed sales.
- Pipeline, salesperson profiles, monthly targets and estimated commissions.
- Owner admin center, activity log, transactional CSV import with external-ID upserts, CSV exports, role-scoped customer records.
- Server-side authorization, password hashing (PBKDF2), expiring sessions, CSRF checks, SQL parameters, escaped HTML.

## Metrics and permissions

Net signed sales: sum of non-cancelled contract amounts for the selected signed-date range. Conversion: number of distinct leads received in the range with a non-cancelled contract signed as of today, divided by all leads received in that range (including no-shows and open leads). Signed-deal count uses signed dates, so it may differ from the conversion numerator. Estimated commission = current profile rate × net signed sales; not an earned or paid commission ledger. All-time pipeline and collection balances are separate from period metrics. Users are deactivated rather than deleted to preserve history. Sales reps can enter and update their assigned leads and project notes; managers can manage their branch; admins manage all records. Team-wide aggregate performance is visible to authenticated users; other reps' customer details are not.

## CSV

Use the in-app template. `customer` and `product` are required. Optional: `external_id, phone, email, address, source, owner_email, branch, status, received_date, appointment, followup, estimate, contract, signed_date, notes`. Dates are `YYYY-MM-DD`; appointment is `YYYY-MM-DDTHH:MM`; amounts are dollars with up to two decimals. Use exact status labels shown in the app. `Sold` requires a positive contract amount on first signing. Existing external IDs update the existing lead; rows without external IDs create new leads. Imports are full lead-row replacements (not partial patches). Existing projects are edited in Projects rather than by CSV. Maximum 2,000 rows per import. Exported reports are not the import template.

## Deploy

Dockerfile is included. Use a persistent volume for `/app/data`; e.g. `docker build -t buildline .`. For actual company use, deploy behind an HTTPS reverse proxy with `CRM_SECURE_COOKIE=1` and a private network or IP restriction, configure rate limiting for authentication, backups, monitoring and access reviews. The built-in server is intended for a local prototype or controlled internal pilot, not direct public internet exposure. Before production, add hardened HTTP serving, password reset/invitations, MFA, automated backups and restore testing, security review and load testing. No live lead-source integration, document/photo storage, SMS/email automation, or hosted deployment is included; CSV is the available ingestion mechanism. No third-party integration credentials are present.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

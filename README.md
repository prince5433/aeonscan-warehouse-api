# AeonScan Warehouse API

Django REST Framework API for a 24-location warehouse, with role-based access, immediate stock movements and persistent audit/history data.

- UI and primary documentation: https://github.com/prince5433/aeonscan-warehouse-ui
- API source: https://github.com/prince5433/aeonscan-warehouse-api
- Runtime: **Python 3.12** (verified with 3.12.10), Django 5.2 LTS.
- Hosted API: https://aeonscan-warehouse-api.onrender.com
- Public health endpoint: https://aeonscan-warehouse-api.onrender.com/health/
- Browser login: https://aeonscan-warehouse-ui.onrender.com/login

## Local setup

Create and activate a Python virtual environment, then run at this repository's root:

```sh
pip install -r requirements.txt
python manage.py migrate --noinput
```

Environment variables are read from the process. Django does **not** automatically load `.env`; import it into your shell or use the UI repository's Node.js development helper. Set `SQLITE_PATH` **before migration**, and use the same path for seed/start/test commands.

Supply all six variables below, with your own distinct disposable passwords (12–128 characters, no whitespace). Examples intentionally contain placeholders:

```sh
export SQLITE_PATH="/absolute/path/warehouse.sqlite3"
export EVAL_ADMIN_USERNAME="<local-admin-username>"
export EVAL_ADMIN_PASSWORD="<local-admin-password>"
export EVAL_AUDITOR_USERNAME="<local-auditor-username>"
export EVAL_AUDITOR_PASSWORD="<local-auditor-password>"
export EVAL_TECHNICIAN_USERNAME="<local-technician-username>"
export EVAL_TECHNICIAN_PASSWORD="<local-technician-password>"
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

In PowerShell, use `$env:VARIABLE = 'value'` instead of `export`. The evaluator supplies these credential variables itself; do not replace them with hosted credentials.

`seed_demo` is transactional and repeatable. It creates or updates the selected three demo accounts, seeds missing locations and history, and only creates sample stock when there have never been pallets or movements. Existing stock, users with other usernames and movement records are preserved. Repeating setup intentionally resets the selected demo users' roles, active status and supplied passwords. There is no destructive reset command.

`evaluation.json` supplies the seed command, CORS origin and unauthenticated `/health/` readiness endpoint. `/` also responds with API health.

## Configuration

| Variable | Meaning |
| --- | --- |
| `SQLITE_PATH` | Local database filename; takes precedence over `DATABASE_URL` |
| `DATABASE_URL` | Hosted PostgreSQL URL; omit `SQLITE_PATH` for hosting |
| `DJANGO_DEBUG` | `true` for local development; set `false` on hosting |
| `DJANGO_SECRET_KEY` | Required when debug is false; generate a private random secret |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames, without schemes |
| `CORS_ALLOWED_ORIGINS` | Comma-separated complete UI origins, including scheme and port |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_{USERNAME,PASSWORD}` | Demo seed credentials |
| `SQLITE_TEST_PATH` | Optional explicit file for the disposable Django test database |

SQLite transactions use `BEGIN IMMEDIATE` and a 20-second busy timeout. PostgreSQL stock operations acquire the singleton warehouse row lock. Both modes also use unique/check constraints and atomic audit/history writes. PostgreSQL needs TLS; its connection URL remains private.

## API contract

Authenticated routes use `Authorization: Bearer <session-token>`. Paths below are relative to `/api`.

| Method | Path | Access / result |
| --- | --- | --- |
| POST | `/auth/login/` | Public; `{username,password}` → `{token,user}` |
| GET | `/auth/me/` | All roles; current account/role |
| POST | `/auth/logout/` | Revoke the requesting session |
| GET | `/warehouse/` | All roles; 25 map cells and current counts |
| POST | `/pallets/load/` | Admin/technician; `{number,barcode,product_name,quantity,location}` |
| POST | `/locations/B2/unload/` | Admin/technician; `{pallet_id}` required to reject stale requests |
| GET | `/shuttle/` | All roles; identifier, status, battery |
| GET | `/dashboard/` | Admin/auditor; seven days, current pallets, latest 30 movements |
| GET, POST | `/users/` | Admin; list/create accounts |
| PATCH | `/users/<id>/` | Admin; change role, reset password, deactivate/reactivate |

`400` means invalid input, `401` means missing/expired/revoked authentication, `403` means insufficient role, and `409` means a stock conflict or SQLite contention. Passwords and stored session hashes are never returned. JSON booleans and fractional values are rejected for quantities.

## Tests

```sh
python manage.py test --noinput
python manage.py makemigrations --check --dry-run
python manage.py check
```

Django creates and destroys a separate file-backed test database (default: `SQLITE_PATH` with `.test` appended). Point `SQLITE_TEST_PATH` only at a disposable test file: Django's test runner may delete an existing test database with `--noinput`.

The suite verifies stock lifecycle, conflict rollback, stale unload prevention, quantity validation, authorization, last-admin protection, session revocation, setup idempotence, daily history and concurrent load serialization. See the UI repository's `TEST_RESULTS.md` for actual recorded results and Playwright instructions.

## Hosted deployment

The API is deployed as a free Render Python web service in Oregon, connected over TLS to **Neon PostgreSQL 18 in AWS Oregon**. `DATABASE_URL` uses the direct Neon connection endpoint with `sslmode=require`; this supports startup migrations and the app's small fixed worker count. The three hosted usernames are `demo_admin`, `demo_auditor`, `demo_technician`; each has a distinct private disposable password. Passwords, database credentials and the production Django secret are supplied through Render environment variables and are never committed. `render.yaml` is an optional blueprint for reproducing the API service; the current services were configured through provider dashboards.

Startup on a Linux host:

```sh
python manage.py migrate --noinput
python manage.py seed_demo
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 60
```

This requires the six seed variables on the host at startup. Seed is intentionally idempotent. On hosting set `DJANGO_DEBUG=false`, your secret, allowed API hostname, and exact UI CORS origin. No hosted SQLite on ephemeral disks.

The database was migrated from Render to Neon before submission to remove Render Postgres's fixed 30-day expiry. A private consistent snapshot, imported-record comparison, three demo-account password checks and a live-session lookup in Neon verified the transfer. Existing stock, users and audit history were preserved; old login sessions were intentionally not copied. Migration files and credentials remain outside Git.

Free Render web services sleep after 15 minutes without incoming traffic and can take about a minute to wake; workspace quotas are shared with other services. [Neon Free](https://neon.com/pricing) has no fixed time limit or required payment card, with 1 GB storage and 100 CU-hours per project/month. Its compute scales to zero after five minutes idle; usage quotas still apply. Keep both services and the Neon project available for **at least 30 days after the actual form submission**, monitor quotas and do not buy an upgrade for uptime. Hosted results are in the UI's `TEST_RESULTS.md`. Future availability and idle wake-up timing are not established by a passing test run.

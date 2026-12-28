# Arthik

Arthik is a hotel concierge. Ask for a room in plain language, and it searches, ranks and prepares a booking that you confirm by paying.

To use sign-in, bookings, and payments, run the FastAPI server below and set `VITE_BACKEND_URL` to its origin. The root `vercel.json` builds `client/` when the repository is imported into Vercel.

## Status

A prototype. Hotels come from your own database (`server/seed.ts` or `seed_db.py` for sample rows); there is no live hotel inventory, and payments go to PayU's test gateway. An unpaid booking holds its time slot for 30 minutes (`BOOKING_HOLD_MINUTES`); after that, the next request for the same slot releases it. The server verifies the database's TLS certificate: set `DATABASE_SSL_CA` if yours is signed by a private authority.

`seed_db.py` drops every table before seeding. Point it only at a disposable database.

## Run

```bash
cd server && python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && uvicorn main:app --reload
cd client && npm ci && npm run dev
```

The server needs `SECRET_KEY` and `INTERNAL_API_KEY`. Agent search and PayU payments need their own keys. Use local values only.

API notes: [server/API.md](server/API.md).

## Test

```bash
cd server && pip install pytest ruff && ruff check . && PYTHONPATH=. pytest tests/ -q
cd client && npm ci && npm run build
```

The test environment variables CI uses are listed in [.github/workflows/server-ci.yml](.github/workflows/server-ci.yml); some tests expect those exact values. `npm run lint` currently reports existing errors that are not yet fixed.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). The server code is MIT licensed ([server/LICENSE](server/LICENSE)).

## Layout

```
server/    FastAPI backend, bookings, and payments
client/    React guest app
```

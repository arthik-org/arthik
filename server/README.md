# Arthik

[![CI](https://github.com/arthik-org/arthik/actions/workflows/server-ci.yml/badge.svg)](https://github.com/arthik-org/arthik/actions/workflows/server-ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Arthik is a FastAPI backend for a hotel concierge. It covers user accounts (password and Google sign-in), ranked hotel search, bookings with double-booking protection, PayU payments with invoice PDFs, and a LangGraph chat agent that can search the web and start a booking on a user's behalf.

Live: https://arthik-omega.vercel.app

## Architecture

```mermaid
flowchart LR
  Client[Web / mobile client] --> API[FastAPI]
  API --> Auth["/auth, /user/"]
  API --> Hotels["/hotels/"]
  API --> Booking["/booking/"]
  API --> Payment["/payment/"]
  API --> Agent["/agent/chat/"]
  Agent -->|HTTP + X-Internal-Key| Hotels
  Agent -->|HTTP + X-Internal-Key| Booking
  Agent --> LLM[LLM via Baseten]
  Agent --> Serper[Serper web search]
  Agent --> Checkpoints[(Postgres checkpoints)]
  Auth --> DB[(Postgres)]
  Hotels --> DB
  Hotels --> Redis[(Redis cache, optional)]
  Booking --> DB
  Payment --> DB
  Payment --> PayU[PayU]
```

- `routers/` one module per area: `auth`, `users`, `hotels`, `booking`, `payment`, `agent`.
- `bot.py` the LangGraph graph: `summarize -> chatbot <-> tool_node`. Tools: `search_places` (Serper) and `book_best_hotel` (calls the service's own `/hotels/search` and `/booking` endpoints). The agent streams server-sent events and checkpoints per-user memory in Postgres.
- `utils/ranking.py` weighted score of price, rating, facility match and location. `utils/cache.py` optional Redis cache for search.
- `models.py` / `alembic/` SQLAlchemy models and migrations. `pdfs/invoice.py` invoice generation.
- Payment flow: `POST /booking` creates a `PENDING` booking and a signed PayU payload; the client posts it to PayU; PayU calls `/payment/callback/*`, which verifies the response hash, merchant key, transaction id and amount before confirming the booking.

See [API.md](API.md) for endpoints and auth.

## Local setup

Requires Python 3.12 and Postgres (Neon works). Redis is optional.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # or: uv sync
cp .env.example .env                   # then fill in values
make migrate                           # alembic upgrade head
make start                             # uvicorn on :8000, docs at /docs
```

`make seed` runs `seed.ts` (needs `npm install`) to load sample providers and hotels.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Postgres URL. Falls back to in-memory SQLite if unset (not usable for the agent). |
| `DATABASE_SSL_CA` | CA bundle for a database whose certificate is not in the system store. |
| `DATABASE_SSL_VERIFY` | `false` turns certificate checking off. Verified by default. |
| `BOOKING_HOLD_MINUTES` | How long an unpaid booking holds its slot (default 30). |
| `SECRET_KEY` | JWT signing key. **Required**; the app refuses to start without it. |
| `INTERNAL_API_KEY` | Shared secret for `/booking/*` and the agent's booking tool. Endpoints reject all requests if unset. |
| `PAYU_MERCHANT_KEY`, `PAYU_MERCHANT_SALT` | PayU credentials used to sign requests and verify responses. |
| `PAYU_SUCCESS_URL`, `PAYU_FAILURE_URL` | Public URLs of `/payment/callback/success` and `/failure`. |
| `FRONTEND_URL` | Where users are redirected after payment / Google sign-in. |
| `APP_URL` | Public base URL of this API (Google OAuth redirect). |
| `BACKEND_URL` | Base URL the agent uses to call this API. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth. |
| `BASETEN_API_KEY` | LLM provider key used by the agent. |
| `SERPER_API_KEY` | Web search for the agent. |
| `REDIS_URL` | Optional search cache. |
| `PDF_TEMP_PATH` | Directory for generated invoices. |

## Tests and lint

```bash
pip install pytest ruff
make lint     # ruff check .
make test     # pytest tests/
```

Tests run against in-memory SQLite with dummy credentials. PayU, Google OAuth, Redis, the LLM and Serper are all mocked, so no network or API keys are needed. CI (`.github/workflows/server-ci.yml`) runs the same two commands on every push to `main` and every pull request.

## Deployment

- **Docker / Hugging Face Spaces:** the `Dockerfile` serves `main:app` on port 7860. Space metadata lives in [README.hf.md](README.hf.md); `scripts/` holds helper scripts for the Space (they read tokens from the environment).
- **Vercel:** `vercel.json` routes everything to `api/index.py`.
- Set the variables above in the host's secret store, run `alembic upgrade head` against the production database, and set `PAYU_SUCCESS_URL` / `PAYU_FAILURE_URL` to the deployed callback URLs.

## Known limitations

- A payment that arrives after its hold expired, for a slot someone else has taken, is logged as `REFUND NEEDED`; refunds are manual.
- Demo hotels are returned when the database has no matching rows.

## License

MIT, see [LICENSE](LICENSE).

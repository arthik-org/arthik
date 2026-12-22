# Arthik

A hotel concierge you talk to. Ask for a room in plain language, and the agent searches hotels, ranks them, books and takes payment.

## Layout

| Path | What's in it |
|---|---|
| [`server/`](server) | FastAPI backend: auth, hotel search, bookings, PayU payments and a LangGraph agent, with Alembic migrations and tests. See [server/API.md](server/API.md) |
| [`client/`](client) | React + TypeScript guest app: chat with the concierge, browse hotels, pay and see past bookings |

## Run locally

```bash
cd server && pip install -r requirements.txt && uvicorn main:app --reload
cd client && npm install && npm run dev
```

**Stack:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL (Neon), LangGraph, PayU, React + Vite, Vercel, Docker on Hugging Face Spaces.

**Status:** Finished. The hosted API is offline.

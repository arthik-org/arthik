# Arthik

**A hotel concierge you talk to.**

## The problem

Booking a hotel means filling in search forms, comparing dozens of listings, and then switching to a payment page. Travellers know what they want in plain words, but the tools make them translate it into filters.

## What Arthik does

Ask for a room the way you would ask a person. The agent searches hotels, ranks them, books the one you pick and takes payment through PayU. A guest app shows the chat, the hotels, payments and past bookings.

## How it is built

| Path | What's in it |
|---|---|
| [`server/`](server) | FastAPI backend: auth, hotel search, bookings, PayU payments and a LangGraph agent, with Alembic migrations and tests. See [server/API.md](server/API.md) |
| [`client/`](client) | React + TypeScript guest app: chat with the concierge, browse hotels, pay and see past bookings |

**Stack:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL (Neon), LangGraph, PayU, React, Vite, Vercel, Docker on Hugging Face Spaces.

## Run locally

```bash
cd server && pip install -r requirements.txt && uvicorn main:app --reload
cd client && npm install && npm run dev
```

The server needs `SECRET_KEY` and `INTERNAL_API_KEY` in the environment, plus the model, search and PayU keys for the agent and payments.

## Status

Finished. The hosted API is offline.

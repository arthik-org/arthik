# Arthik

A hotel concierge you talk to. Ask for a room in plain language, and the agent searches hotels, ranks them, books and takes payment.

| Repo | What's in it |
|---|---|
| [server-arthik](https://github.com/arthik-org/server-arthik) | FastAPI backend: auth, hotel search, bookings, PayU payments and a LangGraph agent, with Alembic migrations and tests for search and booking transactions |
| client-arthik (private) | React + TypeScript guest app: chat with the concierge, browse hotels, pay and see past bookings |

**Stack:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL (Neon), LangGraph, PayU, React + Vite, Vercel, Docker on Hugging Face Spaces.

**Status:** Archived. The hosted API is offline.

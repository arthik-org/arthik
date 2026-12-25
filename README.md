# Arthik

Arthik is a hotel concierge. Ask for a room in plain language, and it searches, ranks, books, and takes payment.

Live client preview: [https://arthik-lilac.vercel.app](https://arthik-lilac.vercel.app)

The hosted API is offline. The Vercel preview serves the static React client from `client/`; set `VITE_BACKEND_URL` and run the server below to use sign-in, bookings, and payments. A root `vercel.json` builds `client/` when the repository is imported into Vercel.

## Run

```bash
cd server && pip install -r requirements.txt && uvicorn main:app --reload
cd client && npm install && npm run dev
```

The server needs `SECRET_KEY` and `INTERNAL_API_KEY`. Agent search and PayU payments need their own keys. Use local values only.

API notes: [server/API.md](server/API.md).

## Layout

```
server/    FastAPI backend, bookings, and payments
client/    React guest app
```

# Arthik

Arthik is a hotel concierge. Ask for a room in plain language, and it searches, ranks, books, and takes payment.

The hosted API is offline.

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

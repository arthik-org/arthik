# API reference

Interactive docs are served by FastAPI at `/docs` (Swagger) and `/openapi.json`.

Auth model:

- **User JWT**: `Authorization: Bearer <token>` from `POST /auth/token`. Used by `/user/*` and `/agent/chat`.
- **Internal key**: `X-Internal-Key: <INTERNAL_API_KEY>`. Used by `/booking/*` (service-to-service, e.g. the agent's booking tool). If `INTERNAL_API_KEY` is unset these endpoints reject every request.
- **PayU callbacks** are authenticated by PayU's SHA-512 response hash, not by a token.

## Health

`GET /` and `GET /health` return `{"status": "healthy", ...}`.

## Auth

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/auth/` | Register. JSON: `username, email, first_name, last_name, password (min 6), role` (`guest` default, or `vendor`; `admin` is rejected). 201 on success. |
| POST | `/auth/token` | OAuth2 password form (`username`, `password`) -> `{access_token, token_type}`. JWT lasts 60 minutes. |
| GET/POST | `/auth/google/login` | Returns `{url}` for the Google consent screen. |
| GET/POST | `/auth/google/callback` | Exchanges the Google `code` (query, or JSON `{"code": ...}`), creates a `guest` user on first login, returns a token. A GET redirects to `FRONTEND_URL/auth/callback?token=...` when `FRONTEND_URL` is set. |

```bash
curl -X POST localhost:8000/auth/token -d "username=ada&password=s3cret-pass"
```

## User (JWT)

- `GET /user/` current profile (no password hash).
- `GET /user/bookings` the caller's bookings, newest first.
- `PUT /user/password` JSON `{password, new_password (min 6)}` -> 204.

## Hotels

`GET /hotels/search` query params: `location`, `budget_min`, `budget_max`, `rating_min`, `facilities` (comma separated tags). Returns up to 20 `{service, score}` items ranked by price, rating, facility match and location. Optional `checkin` and `checkout` (`YYYY-MM-DD`) leave out hotels already booked in that range. An empty list means nothing matches; there are no placeholder hotels. Results are cached in Redis when `REDIS_URL` is set.

## Bookings (internal key)

- `POST /booking` JSON `{user_id, service_id, booking_datetime, special_requests}`. Creates a `PENDING` booking and returns `{booking_id, payu_payload}`. 400 if the slot is taken or the service is unavailable, 404 for unknown user or service.
- `GET /booking/{id}` status summary.
- `GET /booking/{id}/download` invoice PDF once the booking is confirmed.

## Payments

- `POST /payment/initiate` (internal key) JSON `{booking_id}` returns a signed PayU payload for that pending booking; amount and payer come from the database. Returns 503 when PayU is not configured.
- `GET /user/bookings/{id}/invoice` (user token) downloads the invoice for your own confirmed booking.
- `POST /payment/callback/success` and `POST /payment/callback/failure`: PayU form posts. The response hash, merchant key, transaction id and amount are verified before a booking moves `PENDING -> CONFIRMED` (invoice PDF generated) or `PENDING -> FAILED`. Confirmed bookings are never downgraded and replays are ignored. The browser is redirected (303) to `FRONTEND_URL/payment/success|failure`.

## Agent (JWT)

`POST /agent/chat` JSON `{message}` streams `text/event-stream`. Each `data:` line is JSON with a `type` of `content`, `search_start`, `search_results` or `payment_initiation` (the last carries the PayU payload for the frontend to submit). Conversation memory is checkpointed in Postgres per user id.

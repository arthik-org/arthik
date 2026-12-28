# Contributing

1. Fork, branch, and keep changes focused.
2. Server: `cd server && pip install -r requirements.txt pytest ruff`, then `ruff check .` and `PYTHONPATH=. pytest tests/ -q` (see the env block in `.github/workflows/server-ci.yml`).
3. Client: `cd client && npm ci && npm run build`.
4. Add tests for bug fixes. Never commit secrets; use placeholders in `.env.example`.

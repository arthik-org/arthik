---
title: Arthik Concierge
emoji: 🏨
colorFrom: blue
colorTo: gray
sdk: docker
pinned: false
---

# Arthik Concierge

FastAPI + LangGraph backend for hotel search, booking, and PayU payments.

This file is the Hugging Face Space card. GitHub uses [README.md](README.md).
When pushing this repo to the Space, copy this file over `README.md` (or keep both
in sync) so the Space UI keeps its YAML front-matter.

Live API: https://arthik-omega.vercel.app

```bash
docker build -t arthik .
docker run -p 7860:7860 --env-file .env arthik
```

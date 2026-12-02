# Tests

| Suite | Location | Command |
|---|---|---|
| Backend (pytest) — API, full lifecycle, RBAC, AI guardrails | `backend/tests/` | `cd backend && .venv/Scripts/python -m pytest -q` |
| Frontend unit (Vitest) | `frontend/src/**/*.test.ts` | `cd frontend && npx vitest run` |
| End-to-end judge flow (Playwright, real UI) | `frontend/e2e/` | start both servers on a fresh seed, then `cd frontend && npx playwright test --config e2e/playwright.config.ts` |

# Rezilla agent guidance

The main agent runs Luna. Before changing code, read `PROJECT.md`, `MVP_TASKS.md`, and `README.md`. Execute tasks sequentially from `MVP_TASKS.md`, preserving the order and verifying each completed task before moving to the next.

Keep these Rezilla guardrails active:

- Never weaken the approximately 14/20 identity consensus gate to force a match.
- Keep active eBay asking prices and SoldComps historical sales visibly separate and condition-matched.
- Never expose `COPILOT_SOLD_COMPS_API_KEY` in client code, logs, test output, or committed examples.
- Verify changes with `cd backend && .venv/bin/python -m pytest -q`.

Luna should handle FastAPI routes, Pydantic models, HTTP client wiring, SwiftUI updates, mock fixtures, and unit tests directly. Spawn the `sol-architect` subagent only when tuning OCR or label-query weighting, modifying consensus or comparable-pricing math, or after pytest fails twice on the same issue. Give Sol the narrow diagnosis or review needed, then have Luna integrate and verify the result.

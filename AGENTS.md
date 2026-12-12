# Notes for coding agents

- Read `docs/PLAN.md` first; work milestone by milestone.
- Commands: `uv sync --extra dev`, `uv run pytest`, `uv run fc validate`.
- The catalog in `catalog/*.yaml` is data. Never hard-code part sizes, hardware or thresholds in code; reference IDs (`ST-xx`, `CN-xx`, `CP-xx`, `SF-xx`, `FR-xx`).
- Every new part must map to a `CP-xx` stock item. Fabrication limited to tool tiers T0/T1.
- A design that fails a check must not produce build outputs.
- Do not write "EN compliant" anywhere; say "checked against project rules".
- Keep core dependencies free of GPL code.
- After changing the catalog, run `uv run fc validate`.

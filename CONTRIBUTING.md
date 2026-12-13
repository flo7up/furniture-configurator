# Contributing

Thanks for helping. Issues with a clear description (what you did, what you expected, what happened, a
share link to the design if there is one) help as much as code.

## Set up

```bash
uv sync --extra dev --extra api
cd web && npm install && cd ..
uv run fc serve                     # API and the built app on http://127.0.0.1:8000
cd web && npm run dev               # in a second terminal, for frontend work (port 5173)
```

The chat needs Claude credentials (see the README); everything else works without them.

## Before you open a pull request

```bash
uv run fc validate                  # catalog cross-references
uv run ruff check .
uv run pytest -q                    # never calls the Claude API; no key needed
cd web && npm run build             # type check and build
```

CI runs the same steps on every pull request.

## Rules of the code base

Read [docs/PLAN.md](docs/PLAN.md) first; [AGENTS.md](AGENTS.md) has the short version.

- The catalog in `catalog/*.yaml` is data. Do not hard-code part sizes, hardware or thresholds in code;
  reference the IDs (`ST-xx`, `CN-xx`, `CP-xx`, `SF-xx`, `FR-xx`).
- Every part maps to a `CP-xx` stock item or a straight cut from one; fabrication stays within tool tiers
  T0/T1 (shop cut-to-size, drill/driver, jigsaw, dowel or pocket jig).
- A design that fails a check produces no build outputs.
- Never write "EN compliant"; say "checked against project rules".
- Keep core dependencies free of GPL code.
- Changes to the chat's tools: the strict tool grammar has size limits the mocked tests cannot see. Add new
  options in separate non-strict tools, and try one real chat turn before merging.
- Prices and SKUs in `catalog/shops/` are dated; say where a new price comes from and when you read it.

## Secrets and private data

Never commit API keys, access codes, owner keys, subscription ids or real deployment names. Configuration
comes from environment variables; `.env` files and local `app.yaml` deployment files are ignored by git.
Quality data (`data/`) holds people's conversations and stays out of the repository.

## License

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).

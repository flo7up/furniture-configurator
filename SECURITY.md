# Security

## Reporting a vulnerability

Please do not open a public issue for a security problem. Report it privately through GitHub:
**Security > Report a vulnerability** on this repository
([direct link](https://github.com/flo7up/furniture-configurator/security/advisories/new)).
Include what is affected, how to reproduce it and what an attacker could do with it. The maintainer will
acknowledge the report and keep you posted on the fix.

## Scope

The configurator is a prototype. Things worth reporting include:

- ways around the access code (`FC_ACCESS_CODE`), the owner key (`FC_OWNER_KEY`), the daily spend cap or the
  per-visitor chat limit (`src/furniture_configurator/guard.py`, `quality_api.py`);
- ways to make the chat assistant spend far more than one turn's tokens, or to read other visitors'
  conversations or ratings;
- injection through uploaded reference images, shared design links (`#d=...`) or design files;
- secrets that ended up in the repository or its history.

## Running it safely

- `fc serve` listens on 127.0.0.1 by default. Before exposing it, set `FC_OWNER_KEY`, and for a public demo
  `FC_ACCESS_CODE`, `FC_DAILY_BUDGET_USD` and `FC_CHAT_PER_HOUR` (see the README).
- Keep API keys, access codes and owner keys in environment variables or your host's secret store, never in
  the repository.
- The quality database (`data/quality.sqlite3`) stores every chat turn; treat it as personal data.

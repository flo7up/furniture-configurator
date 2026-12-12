"""Guards for a public deployment: an access code, a daily spend cap and a per-visitor chat limit.

All three are off unless their environment variable is set, so `fc serve` on a laptop is unchanged.

FC_ACCESS_CODE        visitors enter this code once (or open a link with ?access=<code>); a cookie
                      remembers it for 30 days. Every page and API route needs it except /healthz.
FC_DAILY_BUDGET_USD   chat turns stop for the rest of the UTC day once Claude usage reaches this
                      estimate in US dollars. The ledger is a small JSON file in FC_DATA_DIR (or data/),
                      so it survives restarts when that folder is on persistent storage.
FC_CHAT_PER_HOUR      chat turns one visitor (by IP address) may start per hour.
FC_TRUST_PROXY=1      take the visitor's address from X-Forwarded-For (behind a reverse proxy).

Costs are estimates from token counts and list prices (PRICES, US$ per million tokens); a turn already
running when the cap is reached finishes, so the cap can be passed by at most one turn per visitor.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

COOKIE = "fc_access"
COOKIE_DAYS = 30
OPEN_PATHS = {"/healthz", "/access"}

# US$ per million tokens: (input, output). Cache writes cost 1.25x input, cache reads 0.1x input.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
FALLBACK_PRICE = (10.0, 50.0)  # unknown model: assume the most expensive tier


def env_float(name: str) -> float | None:
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def turn_cost(model: str, usage: dict[str, int]) -> float:
    """Estimated US$ for these token counts on this model."""
    price_in, price_out = PRICES.get(model, FALLBACK_PRICE)
    tokens_in = (usage.get("input_tokens", 0) + 1.25 * usage.get("cache_creation_input_tokens", 0)
                 + 0.1 * usage.get("cache_read_input_tokens", 0))
    return (tokens_in * price_in + usage.get("output_tokens", 0) * price_out) / 1_000_000


# -- access code ---------------------------------------------------------------------------------------

def access_code() -> str:
    return os.environ.get("FC_ACCESS_CODE", "").strip()


def cookie_value(code: str) -> str:
    return hashlib.sha256(f"fc-access:{code}".encode()).hexdigest()


def has_access(request: Request, code: str) -> bool:
    given = request.cookies.get(COOKIE, "")
    return bool(given) and hmac.compare_digest(given, cookie_value(code))


def code_matches(given: str, code: str) -> bool:
    return hmac.compare_digest(given.strip().encode(), code.encode())


def set_access_cookie(response: Response, request: Request, code: str) -> None:
    response.set_cookie(COOKIE, cookie_value(code), max_age=COOKIE_DAYS * 86400, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https"
                        or request.headers.get("x-forwarded-proto") == "https")


def safe_next(value: str) -> str:
    """A local path to return to after entering the code (never another site)."""
    return value if value.startswith("/") and not value.startswith("//") else "/"


ACCESS_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Furniture configurator</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #f6f3ee;
         font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; color: #2b2620; }}
  form {{ background: #fff; padding: 32px; border-radius: 16px; width: min(360px, 86vw);
         box-shadow: 0 1px 3px rgba(0,0,0,.08), 0 8px 24px rgba(0,0,0,.06); }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  p {{ margin: 0 0 20px; color: #6b6259; font-size: 14px; }}
  input {{ width: 100%; box-sizing: border-box; padding: 10px 12px; font: inherit; border: 1px solid #d8d0c6;
          border-radius: 10px; margin-bottom: 12px; }}
  button {{ width: 100%; padding: 10px; font: inherit; border: 0; border-radius: 10px; background: #2b2620;
           color: #fff; cursor: pointer; }}
  .error {{ color: #a33; font-size: 14px; margin: -4px 0 12px; }}
</style></head>
<body><form method="post" action="/access">
  <h1>Furniture configurator</h1>
  <p>This demo is private. Enter the access code you were given.</p>
  <input type="hidden" name="next" value="{next}">
  <input name="code" type="password" autocomplete="current-password" placeholder="Access code" autofocus required>
  {error}<button type="submit">Open the configurator</button>
</form></body></html>"""


def access_page(next_path: str, error: str = "", status: int = 401) -> HTMLResponse:
    error_html = f'<div class="error">{html.escape(error, quote=False)}</div>' if error else ""
    return HTMLResponse(ACCESS_PAGE.format(next=html.escape(safe_next(next_path)), error=error_html),
                        status_code=status, headers={"Cache-Control": "no-store"})


def install_access_gate(app: FastAPI) -> None:
    """Require FC_ACCESS_CODE (read per request, so tests and restarts pick up changes)."""

    @app.middleware("http")
    async def gate(request: Request, call_next: Any) -> Response:
        code = access_code()
        path = request.url.path
        if not code or path in OPEN_PATHS or has_access(request, code):
            return await call_next(request)
        given = request.query_params.get("access")
        if given is not None and code_matches(given, code):
            rest = [(k, v) for k, v in request.query_params.multi_items() if k != "access"]
            target = path + (f"?{urlencode(rest)}" if rest else "")
            response = RedirectResponse(target, status_code=303)
            set_access_cookie(response, request, code)
            return response
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Access code required"}, status_code=401)
        query = request.url.query
        return access_page(path + (f"?{query}" if query else ""))

    @app.get("/access", include_in_schema=False)
    def access_form(request: Request, next: str = "/") -> Response:
        code = access_code()
        if not code or has_access(request, code):
            return RedirectResponse(safe_next(next), status_code=303)
        return access_page(next, status=200)

    @app.post("/access", include_in_schema=False)
    async def access_submit(request: Request) -> Response:
        code = access_code()
        form = parse_qs((await request.body()).decode(errors="replace")[:2000])
        next_path = safe_next((form.get("next") or ["/"])[0])
        if not code:
            return RedirectResponse(next_path, status_code=303)
        if not code_matches((form.get("code") or [""])[0], code):
            await asyncio.sleep(0.5)  # slows guessing a little
            return access_page(next_path, "That code didn't match. Try again.")
        response = RedirectResponse(next_path, status_code=303)
        set_access_cookie(response, request, code)
        return response


# -- spend and rate limits ----------------------------------------------------------------------------

def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


class DailyBudget:
    """Estimated Claude spend per UTC day, kept in a JSON file: {"date", "usd", "turns"}."""

    def __init__(self, path: Path, limit_usd: float | None) -> None:
        self.path = path
        self.limit = limit_usd
        self._lock = threading.Lock()

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict) or data.get("date") != today():
            return {"date": today(), "usd": 0.0, "turns": 0}
        return data

    def spent(self) -> float:
        with self._lock:
            return float(self._read().get("usd", 0.0))

    def exhausted(self) -> bool:
        return self.limit is not None and self.spent() >= self.limit

    def add(self, model: str, usage: dict[str, int]) -> float:
        cost = turn_cost(model, usage)
        if self.limit is None:
            return cost  # no cap: nothing to keep
        with self._lock:
            data = self._read()
            data["usd"] = round(float(data.get("usd", 0.0)) + cost, 6)
            data["turns"] = int(data.get("turns", 0)) + 1
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data))
                tmp.replace(self.path)
            except OSError:
                pass  # the cap then only holds until the next restart; never break the chat for it
        return cost

    def status(self) -> dict[str, Any]:
        spent = self.spent()
        return {"limit_usd": self.limit, "spent_usd": round(spent, 2),
                "exhausted": self.limit is not None and spent >= self.limit}


class RateLimit:
    """At most `per_hour` events per key in any rolling hour (in memory)."""

    def __init__(self, per_hour: int | None) -> None:
        self.per_hour = per_hour
        self.events: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        if not self.per_hour:
            return True
        now = time.monotonic()
        seen = self.events[key]
        while seen and now - seen[0] > 3600:
            seen.popleft()
        if len(seen) >= self.per_hour:
            return False
        seen.append(now)
        if len(self.events) > 10000:  # forget idle visitors
            for k in [k for k, v in self.events.items() if not v or now - v[-1] > 3600]:
                del self.events[k]
        return True


def client_key(request: Request) -> str:
    """The visitor's address. Behind a proxy (FC_TRUST_PROXY=1), the address the proxy saw: the last
    X-Forwarded-For entry, which the client cannot forge."""
    if os.environ.get("FC_TRUST_PROXY", "").strip().lower() in {"1", "on", "true", "yes"}:
        forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if forwarded:
            return forwarded[-1]
    return request.client.host if request.client else "unknown"


class ChatGuard:
    """The spend cap and per-visitor limit for chat turns."""

    def __init__(self, data_dir: Path) -> None:
        per_hour = env_float("FC_CHAT_PER_HOUR")
        self.budget = DailyBudget(data_dir / "spend.json", env_float("FC_DAILY_BUDGET_USD"))
        self.rate = RateLimit(int(per_hour) if per_hour else None)

    def refuse(self, request: Request) -> str:
        """Why this chat turn may not start, or "" if it may."""
        if self.budget.exhausted():
            return ("The demo has used its AI budget for today. The 3D designer, prices and build guide "
                    "still work; the chat is back tomorrow.")
        if not self.rate.allow(client_key(request)):
            return "That's a lot of messages in one hour. Please wait a while before sending more."
        return ""

    def record(self, model: str, usage: dict[str, int]) -> None:
        if any(usage.values()):
            self.budget.add(model, usage)

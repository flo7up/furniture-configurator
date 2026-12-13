"""Generations, their ratings and eval runs, in a local SQLite file (data/quality.sqlite3, or FC_DATA_DIR).

A generation is one chat turn of the design assistant: the person's message, what the designer did
(tool calls, the team's review), the design before and after, the reply, tokens and time. People rate it
in the chat (thumbs, points per criterion, a comment); Claude can grade it against the same criteria; the
owner can mark it as an example or attach a lesson, which the designer then reads (see
Assistant.system_prompt). Eval runs and their results per case live here too.

Scores are never stored: they are computed from the points with today's criteria, so a change of weights
re-scores the whole history consistently.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

from .criteria import Criteria

DATA_DIR = Path(__file__).resolve().parents[3] / "data"

SCHEMA = """
CREATE TABLE IF NOT EXISTS generations (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    conversation_id TEXT,
    turn INTEGER,
    origin TEXT NOT NULL DEFAULT 'chat',
    eval_run_id TEXT,
    case_id TEXT,
    model TEXT,
    fingerprint TEXT,
    brief TEXT NOT NULL,
    reply TEXT NOT NULL DEFAULT '',
    start_spec TEXT,
    final_spec TEXT,
    design TEXT,
    steps TEXT NOT NULL DEFAULT '[]',
    usage TEXT NOT NULL DEFAULT '{}',
    duration_ms INTEGER,
    error TEXT NOT NULL DEFAULT '',
    example INTEGER NOT NULL DEFAULT 0,
    lesson TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS generations_created ON generations (origin, created_at);
CREATE INDEX IF NOT EXISTS generations_conversation ON generations (conversation_id, turn);
CREATE TABLE IF NOT EXISTS ratings (
    id TEXT PRIMARY KEY,
    generation_id TEXT NOT NULL REFERENCES generations (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    source TEXT NOT NULL,
    rater TEXT NOT NULL,
    owner INTEGER NOT NULL DEFAULT 0,
    thumb INTEGER,
    scores TEXT NOT NULL DEFAULT '{}',
    reasons TEXT NOT NULL DEFAULT '{}',
    comment TEXT NOT NULL DEFAULT '',
    criteria_version INTEGER NOT NULL,
    UNIQUE (generation_id, source, rater)
);
CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    model TEXT,
    grader_model TEXT,
    criteria_version INTEGER,
    cases INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS eval_results (
    run_id TEXT NOT NULL REFERENCES eval_runs (id) ON DELETE CASCADE,
    case_id TEXT NOT NULL,
    generation_id TEXT,
    passed INTEGER NOT NULL,
    score REAL,
    expectations TEXT NOT NULL DEFAULT '[]',
    error TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (run_id, case_id)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS generation_images (
    generation_id TEXT NOT NULL REFERENCES generations (id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    media_type TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (generation_id, idx)
);
"""

JSON_COLUMNS = {"start_spec", "final_spec", "design", "steps", "usage", "scores", "reasons", "expectations",
                "summary"}


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def data_dir() -> Path:
    return Path(os.environ.get("FC_DATA_DIR") or DATA_DIR)


def _row(row: sqlite3.Row) -> dict[str, Any]:
    out = dict(row)
    for k in JSON_COLUMNS & out.keys():
        out[k] = json.loads(out[k]) if out[k] else None
    for k in ("example", "owner", "passed"):
        if k in out:
            out[k] = bool(out[k])
    return out


def _avg(values: list[float]) -> float | None:
    return round(mean(values), 1) if values else None


class Store:
    """One SQLite file, safe to share between the server's threads and its event loop."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(SCHEMA)

    @classmethod
    def default(cls) -> Store:
        return cls(data_dir() / "quality.sqlite3")

    def _q(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [_row(r) for r in self._db.execute(sql, args).fetchall()]

    def _x(self, sql: str, args: tuple[Any, ...] = ()) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, args).rowcount

    # -- generations -----------------------------------------------------------------------------

    def record_generation(self, rec: dict[str, Any]) -> str:
        gid = rec.get("id") or uuid.uuid4().hex
        cols = ["id", "created_at", "conversation_id", "turn", "origin", "eval_run_id", "case_id", "model",
                "fingerprint", "brief", "reply", "start_spec", "final_spec", "design", "steps", "usage",
                "duration_ms", "error"]
        values = {**rec, "id": gid, "created_at": rec.get("created_at") or now(),
                  "origin": rec.get("origin") or "chat", "reply": rec.get("reply") or "",
                  "steps": rec.get("steps") or [], "usage": rec.get("usage") or {}, "error": rec.get("error") or ""}
        args = tuple(json.dumps(values.get(c)) if c in JSON_COLUMNS else values.get(c) for c in cols)
        images = rec.get("images") or []
        with self._lock, self._db:
            self._db.execute(f"INSERT INTO generations ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                             args)
            # Reference images (small previews) live in their own table so listing generations stays light.
            self._db.executemany(
                "INSERT INTO generation_images (generation_id, idx, media_type, data) VALUES (?, ?, ?, ?)",
                [(gid, i, img["media_type"], img["data"]) for i, img in enumerate(images)])
        return gid

    def images(self, gid: str) -> list[dict[str, str]]:
        """The reference images the person attached to this generation's message: {media_type, data}."""
        return self._q("SELECT media_type, data FROM generation_images WHERE generation_id = ? ORDER BY idx", (gid,))

    def _image_counts(self, gids: list[str]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for i in range(0, len(gids), 500):
            chunk = gids[i:i + 500]
            for r in self._q(f"SELECT generation_id, COUNT(*) AS n FROM generation_images WHERE generation_id IN "
                             f"({', '.join('?' * len(chunk))}) GROUP BY generation_id", tuple(chunk)):
                counts[r["generation_id"]] = r["n"]
        return counts

    def generation(self, gid: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM generations WHERE id = ?", (gid,))
        if not rows:
            return None
        gen = rows[0]
        gen["images"] = self.images(gid)
        gen["ratings"] = self._ratings([gid]).get(gid, [])
        gen["earlier"] = [r["brief"] for r in self._q(
            "SELECT brief FROM generations WHERE conversation_id = ? AND turn < ? ORDER BY turn",
            (gen["conversation_id"], gen["turn"] or 0))] if gen["conversation_id"] else []
        return gen

    def curate(self, gid: str, example: bool | None = None, lesson: str | None = None) -> dict[str, Any]:
        if self.generation(gid) is None:
            raise KeyError(gid)
        if example is not None:
            self._x("UPDATE generations SET example = ? WHERE id = ?", (int(example), gid))
        if lesson is not None:
            self._x("UPDATE generations SET lesson = ? WHERE id = ?", (lesson.strip()[:600], gid))
        self._x("INSERT INTO meta (key, value) VALUES ('guidance', '1') "
                "ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1")
        return self.generation(gid) or {}

    def revision(self) -> int:
        """Changes whenever the owner's guidance (examples, lessons) changes."""
        rows = self._q("SELECT value FROM meta WHERE key = 'guidance'")
        return int(rows[0]["value"]) if rows else 0

    def guidance(self, examples: int = 4, lessons: int = 12) -> dict[str, Any]:
        """The owner's curated examples and lessons, newest first, for the designer's prompt."""
        ex = self._q("SELECT id, brief, design, lesson FROM generations WHERE example = 1 "
                     "ORDER BY created_at DESC LIMIT ?", (examples,))
        notes = self._ratings([e["id"] for e in ex])
        for e in ex:
            owner = [r for r in notes.get(e["id"], []) if r["owner"] and r["comment"]]
            e["comment"] = owner[0]["comment"] if owner else ""
        ls = self._q("SELECT lesson FROM generations WHERE lesson != '' ORDER BY created_at DESC LIMIT ?",
                     (lessons,))
        return {"examples": ex, "lessons": [r["lesson"] for r in ls]}

    def wishes(self, limit: int = 100) -> list[dict[str, Any]]:
        """Wishes the designer could not fully meet (its note_wish calls in chat turns), newest first: what
        people ask for that the configurator lacks."""
        rows = self._q("SELECT id, created_at, brief, steps FROM generations WHERE origin = 'chat' "
                       "AND steps LIKE '%note_wish%' ORDER BY created_at DESC LIMIT ?", (max(1, limit),))
        out = []
        for r in rows:
            for step in r["steps"] or []:
                if step.get("kind") != "tool" or step.get("tool") != "note_wish" or not step.get("ok"):
                    continue
                given = step.get("input") or {}
                out.append({"generation_id": r["id"], "created_at": r["created_at"], "brief": r["brief"][:400],
                            "wish": str(given.get("wish", ""))[:300], "closest": str(given.get("closest", ""))[:300]})
        return out[:limit]

    # -- ratings ---------------------------------------------------------------------------------

    def rate(self, gid: str, *, source: str, rater: str, criteria_version: int, owner: bool = False,
             thumb: int | None = None, scores: dict[str, Any] | None = None,
             reasons: dict[str, str] | None = None, comment: str = "") -> dict[str, Any]:
        """Add or replace one rater's rating of a generation."""
        if not self._q("SELECT id FROM generations WHERE id = ?", (gid,)):
            raise KeyError(gid)
        if thumb not in (None, 1, -1):
            raise ValueError("thumb must be 1, -1 or null")
        stamp = now()
        self._x(
            "INSERT INTO ratings (id, generation_id, created_at, updated_at, source, rater, owner, thumb, scores, "
            "reasons, comment, criteria_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (generation_id, source, rater) DO UPDATE SET updated_at = excluded.updated_at, "
            "owner = excluded.owner, thumb = excluded.thumb, scores = excluded.scores, reasons = excluded.reasons, "
            "comment = excluded.comment, criteria_version = excluded.criteria_version",
            (uuid.uuid4().hex, gid, stamp, stamp, source, rater, int(owner), thumb, json.dumps(scores or {}),
             json.dumps(reasons or {}), comment.strip()[:2000], criteria_version),
        )
        return self._q("SELECT * FROM ratings WHERE generation_id = ? AND source = ? AND rater = ?",
                       (gid, source, rater))[0]

    def _ratings(self, gids: list[str]) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for i in range(0, len(gids), 500):
            chunk = gids[i:i + 500]
            for r in self._q(f"SELECT * FROM ratings WHERE generation_id IN ({', '.join('?' * len(chunk))}) "
                             "ORDER BY updated_at", tuple(chunk)):
                out[r["generation_id"]].append(r)
        return out

    def calibration(self, limit: int = 4, exclude: str | None = None) -> list[dict[str, Any]]:
        """Generations the owner scored, newest first: they show the grader how the owner scores."""
        rows = self._q(
            "SELECT g.id, g.brief, g.reply, g.design, r.scores, r.comment FROM ratings r "
            "JOIN generations g ON g.id = r.generation_id WHERE r.owner = 1 AND r.source = 'people' "
            "AND r.scores != '{}' AND g.id != ? ORDER BY r.updated_at DESC LIMIT ?", (exclude or "", limit))
        return rows

    # -- views for the owner ---------------------------------------------------------------------

    def _scored(self, gens: list[dict[str, Any]], criteria: Criteria) -> list[dict[str, Any]]:
        """Each generation with its people's and Claude's scores, thumbs and comments."""
        ratings = self._ratings([g["id"] for g in gens])
        image_counts = self._image_counts([g["id"] for g in gens])
        out = []
        for g in gens:
            rs = ratings.get(g["id"], [])
            people = [r for r in rs if r["source"] == "people"]
            claude = [r for r in rs if r["source"] == "claude"]
            p_scores = [s for r in people if (s := criteria.score(r["scores"])) is not None]
            c_scores = [s for r in claude if (s := criteria.score(r["scores"])) is not None]
            design = g.get("design") or {}
            out.append({
                **{k: g.get(k) for k in ("id", "created_at", "conversation_id", "turn", "origin", "case_id",
                                         "eval_run_id", "brief", "error", "example", "lesson", "model")},
                "title": design.get("title"), "product": design.get("product"),
                "option": (design.get("spec") or {}).get("option"),
                "buildable": design.get("buildable"),
                "price": (design.get("price") or {}).get("total"),
                "people_score": _avg(p_scores), "claude_score": _avg(c_scores),
                "thumbs": {"up": sum(r["thumb"] == 1 for r in people), "down": sum(r["thumb"] == -1 for r in people)},
                "rated": bool(people), "comments": [r["comment"] for r in people if r["comment"]],
                "image_count": image_counts.get(g["id"], 0),
                "_people": people, "_claude": claude,
            })
        return out

    def _chat_generations(self, since: str | None = None, until: str | None = None,
                          origin: str = "chat") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM generations WHERE origin = ?", [origin]
        if since:
            sql, args = sql + " AND created_at >= ?", [*args, since]
        if until:
            sql, args = sql + " AND created_at < ?", [*args, until]
        return self._q(sql + " ORDER BY created_at DESC LIMIT 5000", tuple(args))

    def list_generations(self, criteria: Criteria, view: str = "attention", limit: int = 50, offset: int = 0,
                         origin: str = "chat") -> dict[str, Any]:
        """Generations for the owner. `attention`: rated ones, thumbs down first, then lowest score."""
        items = self._scored(self._chat_generations(origin=origin), criteria)
        if view == "attention":
            items = [g for g in items if g["rated"] or g["claude_score"] is not None or g["error"]]

            def key(g: dict[str, Any]) -> tuple[int, float]:
                score = g["people_score"] if g["people_score"] is not None else g["claude_score"]
                return (0 if g["thumbs"]["down"] or g["error"] else 1, 101.0 if score is None else score)

            items.sort(key=key)
        elif view == "down":
            items = [g for g in items if g["thumbs"]["down"]]
        elif view == "unrated":
            items = [g for g in items if not g["rated"] and not g["error"]]
        elif view == "curated":
            items = [g for g in items if g["example"] or g["lesson"]]
        elif view != "all":
            raise ValueError(f"Unknown view {view}")
        page = items[offset:offset + limit]
        for g in page:
            g.pop("_people")
            g.pop("_claude")
        return {"items": page, "total": len(items)}

    def summary(self, criteria: Criteria, days: int = 30, today: date | None = None) -> dict[str, Any]:
        """Quality of chat generations over the last `days` days and the period before, by day and criterion."""
        end = (today or datetime.now(UTC).date()) + timedelta(days=1)
        start, before = end - timedelta(days=days), end - timedelta(days=2 * days)
        iso = lambda d: d.isoformat() + "T00:00:00Z"
        current = self._scored(self._chat_generations(iso(start), iso(end)), criteria)
        previous = self._scored(self._chat_generations(iso(before), iso(start)), criteria)

        def overall(gens: list[dict[str, Any]]) -> dict[str, Any]:
            people = [g["people_score"] for g in gens if g["people_score"] is not None]
            claude = [g["claude_score"] for g in gens if g["claude_score"] is not None]
            up = sum(g["thumbs"]["up"] for g in gens)
            down = sum(g["thumbs"]["down"] for g in gens)
            return {
                "generations": len(gens), "rated": sum(g["rated"] for g in gens),
                "people_score": _avg(people), "claude_score": _avg(claude),
                "good_share": round(100 * sum(s >= criteria.pass_score for s in people) / len(people))
                if people else None,
                "thumbs_up": up, "thumbs_down": down,
                "thumbs_up_share": round(100 * up / (up + down)) if up + down else None,
                "errors": sum(bool(g["error"]) for g in gens),
            }

        by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for g in current:
            by_day[g["created_at"][:10]].append(g)
        daily = []
        for i in range(days):
            d = (start + timedelta(days=i)).isoformat()
            gens = by_day.get(d, [])
            people = [g["people_score"] for g in gens if g["people_score"] is not None]
            claude = [g["claude_score"] for g in gens if g["claude_score"] is not None]
            daily.append({"date": d, "generations": len(gens), "people": _avg(people), "claude": _avg(claude),
                          "people_n": len(people), "claude_n": len(claude)})

        def per_criterion(gens: list[dict[str, Any]], source: str, cid: str) -> dict[str, float]:
            """Mean normalised points per generation for one criterion."""
            out = {}
            for g in gens:
                vals = [Criteria.normalised(r["scores"][cid]) for r in g[f"_{source}"] if cid in (r["scores"] or {})]
                if vals:
                    out[g["id"]] = mean(vals)
            return out

        shares = criteria.shares()
        rows = []
        for c in criteria.criteria:
            people, claude = per_criterion(current, "people", c.id), per_criterion(current, "claude", c.id)
            prev = per_criterion(previous, "people", c.id)
            pairs = [abs(people[g] - claude[g]) for g in people.keys() & claude.keys()]
            p_mean = _avg(list(people.values()))
            prev_mean = _avg(list(prev.values()))
            rows.append({
                "id": c.id, "name": c.name, "weight": c.weight, "share": shares[c.id], "graded": c.graded,
                "people": p_mean, "people_n": len(people), "claude": _avg(list(claude.values())),
                "claude_n": len(claude), "previous": prev_mean,
                "change": round(p_mean - prev_mean, 1) if p_mean is not None and prev_mean is not None else None,
                "disagreement": _avg(pairs), "pairs": len(pairs),
            })
        return {"days": days, "from": start.isoformat(), "to": (end - timedelta(days=1)).isoformat(),
                "pass_score": criteria.pass_score, "current": overall(current), "previous": overall(previous),
                "daily": daily, "criteria": rows}

    # -- eval runs -------------------------------------------------------------------------------

    def create_run(self, *, fingerprint: str, model: str, grader_model: str | None, criteria_version: int,
                   cases: int, note: str = "") -> str:
        rid = uuid.uuid4().hex[:12]
        self._x("INSERT INTO eval_runs (id, created_at, status, fingerprint, model, grader_model, criteria_version, "
                "cases, note) VALUES (?, ?, 'running', ?, ?, ?, ?, ?, ?)",
                (rid, now(), fingerprint, model, grader_model, criteria_version, cases, note[:300]))
        return rid

    def add_result(self, run_id: str, case_id: str, *, generation_id: str | None, passed: bool,
                   score: float | None, expectations: list[dict[str, Any]], error: str = "") -> None:
        self._x("INSERT OR REPLACE INTO eval_results (run_id, case_id, generation_id, passed, score, expectations, "
                "error) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, case_id, generation_id, int(passed), score, json.dumps(expectations), error[:500]))

    def finish_run(self, run_id: str, status: str, summary: dict[str, Any]) -> None:
        self._x("UPDATE eval_runs SET status = ?, finished_at = ?, summary = ? WHERE id = ?",
                (status, now(), json.dumps(summary), run_id))

    def runs(self, limit: int = 30) -> list[dict[str, Any]]:
        return self._q("SELECT * FROM eval_runs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,))

    def run(self, run_id: str) -> dict[str, Any] | None:
        rows = self._q("SELECT * FROM eval_runs WHERE id = ?", (run_id,))
        if not rows:
            return None
        run = rows[0]
        run["results"] = self._q(
            "SELECT e.*, g.brief, g.reply, g.design, g.error AS generation_error FROM eval_results e "
            "LEFT JOIN generations g ON g.id = e.generation_id WHERE e.run_id = ? ORDER BY e.case_id", (run_id,))
        return run

    def previous_run(self, run_id: str | None = None) -> dict[str, Any] | None:
        """The last finished run before `run_id` (or the last finished run at all)."""
        if run_id:
            rows = self._q("SELECT created_at FROM eval_runs WHERE id = ?", (run_id,))
            if not rows:
                return None
            found = self._q("SELECT id FROM eval_runs WHERE status = 'done' AND created_at <= ? AND id != ? "
                            "ORDER BY created_at DESC, rowid DESC LIMIT 1", (rows[0]["created_at"], run_id))
        else:
            found = self._q("SELECT id FROM eval_runs WHERE status = 'done' ORDER BY created_at DESC, rowid DESC "
                            "LIMIT 1")
        return self.run(found[0]["id"]) if found else None

    def mark_stale_runs(self) -> None:
        """Runs still marked running when the server starts were cut off by a restart."""
        self._x("UPDATE eval_runs SET status = 'stopped', finished_at = ? WHERE status = 'running'", (now(),))

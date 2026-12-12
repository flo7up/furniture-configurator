"""What a good generation is: the owner's criteria, each with a scale and a weight.

The criteria live in evals/criteria.yaml (data, like the catalog). The Quality page edits the same file;
each save bumps `version`. A rating stores the points it gave and the scale it gave them on
(`{"fits-brief": {"points": 4, "of": 5}}`), so an older rating stays comparable after a scale changes.
Scores are normalised to 0-1 per criterion and weighted with today's weights into a 0-100 score.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, model_validator

EVALS_DIR = Path(__file__).resolve().parents[3] / "evals"

HEADER = """\
# What a good generation is. The owner sets these, here or on the Quality page (/#/quality).
#
# Each criterion is a question a rater answers on a scale from 1 to `scale` points (2 = no/yes).
# `weight` sets how much it counts in the 0-100 quality score; `graded: true` lets Claude grade it too.
# Every save bumps `version`, and every rating keeps the scale it was made with, so older ratings stay
# comparable when a scale or weight changes. A generation (or an eval case) at or above `pass_score`
# counts as good.
"""


def criteria_path() -> Path:
    return Path(os.environ.get("FC_CRITERIA") or EVALS_DIR / "criteria.yaml")


class Criterion(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    name: str = Field(min_length=1, max_length=60)
    question: str = Field(min_length=1, max_length=300)
    scale: int = Field(default=5, ge=2, le=10)
    low: str = Field(default="", max_length=200)
    high: str = Field(default="", max_length=200)
    weight: float = Field(default=1, gt=0, le=10)
    graded: bool = True


class Criteria(BaseModel):
    version: int = Field(default=1, ge=1)
    pass_score: int = Field(default=70, ge=0, le=100)
    criteria: list[Criterion] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _unique_ids(self) -> Criteria:
        ids = [c.id for c in self.criteria]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"Criterion ids must be unique: {', '.join(dupes)}")
        return self

    def by_id(self) -> dict[str, Criterion]:
        return {c.id: c for c in self.criteria}

    def shares(self) -> dict[str, float]:
        """Each criterion's share of the overall score, in percent."""
        total = sum(c.weight for c in self.criteria)
        return {c.id: round(100 * c.weight / total, 1) for c in self.criteria}

    def clean_scores(self, scores: dict[str, Any] | None) -> dict[str, dict[str, int]]:
        """Points per criterion as given by a rater, checked against today's scales."""
        out: dict[str, dict[str, int]] = {}
        known = self.by_id()
        for cid, points in (scores or {}).items():
            c = known.get(cid)
            if c is None:
                raise ValueError(f"Unknown criterion {cid!r}")
            if points is None:
                continue
            if isinstance(points, bool) or not isinstance(points, int) or not 1 <= points <= c.scale:
                raise ValueError(f"{c.name}: give 1 to {c.scale} points")
            out[cid] = {"points": points, "of": c.scale}
        return out

    def score(self, scores: dict[str, dict[str, int]] | None) -> float | None:
        """Weighted 0-100 score over the criteria that were scored (today's weights), or None."""
        known = self.by_id()
        total = weight = 0.0
        for cid, s in (scores or {}).items():
            c = known.get(cid)
            if c is None or s.get("of", 0) < 2:
                continue
            total += c.weight * (min(s["points"], s["of"]) - 1) / (s["of"] - 1)
            weight += c.weight
        return round(100 * total / weight, 1) if weight else None

    @staticmethod
    def normalised(s: dict[str, int]) -> float:
        """One criterion's points as 0-100."""
        return 100 * (min(s["points"], s["of"]) - 1) / (s["of"] - 1)


FALLBACK = Criteria(criteria=[Criterion(
    id="overall", name="Overall", question="How good is this design and answer overall?",
    low="Not usable", high="Excellent", weight=1)])


def load_criteria(path: Path | None = None) -> Criteria:
    p = path or criteria_path()
    if not p.is_file():
        return FALLBACK
    return Criteria.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")) or {})


def save_criteria(new: Criteria, path: Path | None = None) -> Criteria:
    """Write the owner's criteria as the next version. Atomic: a reader sees the old or the new file."""
    p = path or criteria_path()
    old = load_criteria(p)
    saved = new.model_copy(update={"version": old.version + 1})
    body = yaml.safe_dump(saved.model_dump(mode="json"), sort_keys=False, allow_unicode=True, width=110)
    tmp = p.with_suffix(".yaml.tmp")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(HEADER + body, encoding="utf-8")
    tmp.replace(p)
    return saved

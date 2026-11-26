"""
World Rules service (Chunk 14B): rule definitions loader + helpers.

The canonical rule definitions live in docs/rules-analysis/rules.yaml
(override with the WORLD_RULES_PATH env var). They are derived from Ruchir
Sharma's "The 10 Rules of Successful Nations". This module loads, validates
and caches them, and serves the per-rule `help` text used by the UI.
"""

import os
from pathlib import Path

import yaml

REQUIRED_RULE_IDS = [
    "population", "politics", "inequality", "state_power", "geography",
    "investment", "inflation", "currency", "debt", "hype",
]
HELP_KEYS = ("summary", "how_scored", "stock_impact", "watch")
RESULT_LEVELS = ("ok", "warning", "fail", "info")
EVIDENCE_TYPES = ("quantitative", "qualitative")
EXCHANGE_SEPARATOR = ":"

_cache: dict[tuple[str, float], dict] = {}


def default_path() -> Path:
    env = os.getenv("WORLD_RULES_PATH")
    if env:
        return Path(env)
    # backend/app/services/world_rules.py -> repo root is parents[3]
    return Path(__file__).resolve().parents[3] / "docs" / "rules-analysis" / "rules.yaml"


def normalise_code(code: str) -> str:
    """'NASDAQ:NVDA' / ' nvda ' -> 'NVDA'. Superhero codes have no exchange prefix."""
    c = code.strip().upper()
    if EXCHANGE_SEPARATOR in c:
        c = c.split(EXCHANGE_SEPARATOR, 1)[1]
    return c


def validate_definitions(d: dict) -> list[str]:
    """Return a list of problems (empty = valid)."""
    problems: list[str] = []
    meta = d.get("meta") or {}
    if not meta.get("version"):
        problems.append("meta.version missing")
    for k in ("result_levels", "aggregate", "flags"):
        if not (meta.get("help") or {}).get(k):
            problems.append(f"meta.help.{k} missing")

    rules = d.get("rules") or []
    ids = [r.get("id") for r in rules]
    if sorted(ids, key=str) != sorted(REQUIRED_RULE_IDS):
        problems.append(f"rule ids must be exactly {REQUIRED_RULE_IDS}, got {ids}")

    for r in rules:
        rid = r.get("id", "?")
        help_ = r.get("help") or {}
        for k in HELP_KEYS:
            if not str(help_.get(k, "")).strip():
                problems.append(f"{rid}: help.{k} missing or empty")
        if not r.get("indicators"):
            problems.append(f"{rid}: no indicators")
        tests = r.get("tests") or []
        if not tests:
            problems.append(f"{rid}: no tests")
        for i, t in enumerate(tests):
            if not t.get("when"):
                problems.append(f"{rid}: test {i} has no 'when'")
            if t.get("result") not in RESULT_LEVELS:
                problems.append(f"{rid}: test {i} result must be one of {RESULT_LEVELS} (got {t.get('result')!r})")
            if not str(t.get("ref", "")).strip():
                problems.append(f"{rid}: test {i} has no book 'ref'")
            if not str(t.get("evidence", "")).strip():
                problems.append(f"{rid}: test {i} has no 'evidence'")
            if "score" in t or "delta" in t:
                problems.append(f"{rid}: test {i} must not carry a score or delta (book gives tests, not scores)")
        if (meta.get("evidence_by_rule") or {}).get(rid) not in EVIDENCE_TYPES:
            problems.append(f"{rid}: meta.evidence_by_rule must be one of {EVIDENCE_TYPES}")
    return problems


def load_definitions(path: Path | str | None = None) -> dict:
    """Load + validate rules.yaml (cached by path and mtime). Raises ValueError if invalid."""
    p = Path(path) if path else default_path()
    key = (str(p), p.stat().st_mtime)
    if key in _cache:
        return _cache[key]
    with open(p, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    problems = validate_definitions(d)
    if problems:
        raise ValueError("Invalid rules.yaml: " + "; ".join(problems))
    _cache.clear()
    _cache[key] = d
    return d

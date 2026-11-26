"""
Portfolio roll-up of per-holding flags (Chunk 14D). Pure functions.

Weighting is equal across holdings unless `weights` (security_code -> value) is supplied:
SWS snapshots do not store position values yet, so value-weighting needs a value source
(open decision). No composite score and no rule weights: the book does not rank the rules.
"""

from __future__ import annotations


def rollup(holdings: list[dict], weights: dict[str, float] | None = None) -> dict:
    """holdings: output items of /flags. Returns portfolio summary per rule + attention lists."""
    if not holdings:
        return {"weighting": "equal", "holdings": 0, "rules": {}, "most_flagged": [], "needs_review": []}

    use_values = bool(weights) and any((weights or {}).get(h["security_code"], 0) > 0 for h in holdings)
    raw = {h["security_code"]: (weights.get(h["security_code"], 0.0) if use_values else 1.0)
           for h in holdings}
    total = sum(raw.values()) or 1.0
    w = {k: v / total for k, v in raw.items()}

    rule_ids = list(holdings[0]["rules"].keys())
    rules = {}
    for rid in rule_ids:
        flagged = sum(w[h["security_code"]] * h["rules"][rid]["flagged_share"] for h in holdings)
        unscored = sum(w[h["security_code"]] * h["rules"][rid]["unscored_share"] for h in holdings)
        hit = sorted(
            ({"security_code": h["security_code"], "flagged_share": h["rules"][rid]["flagged_share"]}
             for h in holdings if h["rules"][rid]["flagged_share"] > 0),
            key=lambda x: -x["flagged_share"],
        )
        rules[rid] = {
            "flagged_share": round(flagged, 4),
            "unscored_share": round(unscored, 4),
            "holdings_flagged": len(hit),
            "top_holdings": hit[:5],
        }

    most = sorted(
        ({"security_code": h["security_code"], "rules_flagged": h["rules_flagged"],
          "weight": round(w[h["security_code"]], 4)} for h in holdings),
        key=lambda x: (-x["rules_flagged"], -x["weight"], x["security_code"]),
    )
    return {
        "weighting": "value" if use_values else "equal",
        "holdings": len(holdings),
        "rules_flagged": sum(1 for r in rules.values() if r["flagged_share"] > 0),
        "rules": rules,
        "most_flagged": most[:10],
        "needs_review": sorted(h["security_code"] for h in holdings if h["needs_review"]),
    }

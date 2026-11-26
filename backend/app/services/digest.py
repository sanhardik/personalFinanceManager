"""
Daily World Rules digest (Chunk 14F). Pure function: portfolio payload -> short markdown text.

Deterministic and book-only: it reports which of the book's tests flag which revenue, with no
scores, weights or buy/sell calls. These are signals, not advice.
"""

from __future__ import annotations


def _pct(v: float) -> str:
    return f"{v * 100:.0f}%"


def build_digest(payload: dict, rule_names: dict[str, str], as_of: str) -> dict:
    summary, holdings = payload["summary"], payload["holdings"]
    if not holdings:
        text = f"World Rules digest ({as_of})\n\nNo holdings have country exposure loaded yet."
        return {"as_of": as_of, "headline": "No exposure data", "text": text}

    rules = summary["rules"]
    flagged_rules = sorted(
        ((rid, r) for rid, r in rules.items() if r["flagged_share"] > 0),
        key=lambda x: -x[1]["flagged_share"],
    )
    n = len(rules)
    headline = (f"{summary['rules_flagged']} of {n} rules show flagged revenue exposure "
                f"({summary['weighting']}-weighted, {summary['holdings']} holdings)")

    lines = [f"World Rules digest ({as_of})", "", headline, ""]
    if flagged_rules:
        lines.append("Rules with the most flagged revenue:")
        for rid, r in flagged_rules[:3]:
            top = ", ".join(f"{h['security_code']} {_pct(h['flagged_share'])}" for h in r["top_holdings"][:3])
            lines.append(f"- {rule_names.get(rid, rid)}: {_pct(r['flagged_share'])} of revenue ({top})")
        lines.append("")
    top_h = [h for h in summary["most_flagged"] if h["rules_flagged"] > 0][:5]
    if top_h:
        lines.append("Holdings flagged on the most rules:")
        lines += [f"- {h['security_code']}: {h['rules_flagged']} rules" for h in top_h]
        lines.append("")
    if summary["needs_review"]:
        lines.append(f"Exposure data still needs review for: {', '.join(summary['needs_review'])}")
        lines.append("")
    unscored = [rid for rid, r in rules.items() if r["unscored_share"] >= 0.5]
    if unscored:
        lines.append("Mostly unscored (limited data): " + ", ".join(rule_names.get(r, r) for r in unscored))
        lines.append("")
    lines.append("Signals from the book's tests, not financial advice.")
    return {"as_of": as_of, "headline": headline, "text": "\n".join(lines).rstrip()}

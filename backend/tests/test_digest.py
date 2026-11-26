from app.services.digest import build_digest
from app.services.portfolio_rollup import rollup


def hold(code, flagged, review=False):
    rs = {r: {"flagged_share": flagged.get(r, 0.0), "unscored_share": 0.0, "contributors": []} for r in ("a", "b")}
    return {"security_code": code, "rules_flagged": sum(1 for v in rs.values() if v["flagged_share"] > 0),
            "needs_review": review, "rules": rs}


def test_empty_digest():
    d = build_digest({"summary": rollup([]), "holdings": []}, {}, "2026-11-26")
    assert "No holdings" in d["text"]


def test_digest_content():
    hs = [hold("AAA", {"a": 1.0}, review=True), hold("BBB", {"a": 0.5, "b": 0.2})]
    d = build_digest({"summary": rollup(hs), "holdings": hs}, {"a": "Debt", "b": "Currency"}, "2026-11-26")
    assert "2 of 2 rules" in d["headline"]
    assert "Debt: 75% of revenue (AAA 100%, BBB 50%)" in d["text"]
    assert "BBB: 2 rules" in d["text"] and "needs review for: AAA" in d["text"]
    assert d["text"].endswith("not financial advice.")

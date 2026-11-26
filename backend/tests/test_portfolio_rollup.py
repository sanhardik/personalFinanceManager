from app.services.portfolio_rollup import rollup


def h(code, flagged, unscored=0.0, review=False, rules=("a", "b")):
    rs = {r: {"flagged_share": flagged.get(r, 0.0), "unscored_share": unscored, "contributors": []}
          for r in rules}
    return {"security_code": code, "rules_flagged": sum(1 for v in rs.values() if v["flagged_share"] > 0),
            "needs_review": review, "rules": rs}


def test_empty():
    assert rollup([])["holdings"] == 0


def test_equal_weighting():
    out = rollup([h("X", {"a": 1.0}), h("Y", {"a": 0.5, "b": 0.2}, review=True)])
    assert out["weighting"] == "equal"
    assert out["rules"]["a"]["flagged_share"] == 0.75
    assert out["rules"]["a"]["holdings_flagged"] == 2
    assert out["rules"]["b"]["top_holdings"] == [{"security_code": "Y", "flagged_share": 0.2}]
    assert out["rules_flagged"] == 2
    assert out["most_flagged"][0]["security_code"] == "Y"
    assert out["needs_review"] == ["Y"]


def test_value_weighting():
    out = rollup([h("X", {"a": 1.0}), h("Y", {})], weights={"X": 300, "Y": 100})
    assert out["weighting"] == "value" and out["rules"]["a"]["flagged_share"] == 0.75
    # zero/missing weights fall back to equal
    assert rollup([h("X", {"a": 1.0})], weights={"Z": 5})["weighting"] == "equal"

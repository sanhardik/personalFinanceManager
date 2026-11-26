"""
Country test evaluator (Chunk 14C).

Evaluates the book's quantitative tests (rules.yaml) against World Bank indicator series.
Pure functions: no DB, no network. Tests with no free data source return "no_data".

Operational choices the book does not define (documented, not hidden):
- Emerging vs developed: World Bank income level HIC = developed, anything else = emerging.
- "Rising/falling": latest value vs the value 5 years earlier.
- Working-age growth: annualised (CAGR) over the 5 years to the latest year.
- Peak investment: highest value in the 10 years to the latest year.
- Inflation "much above": strictly above 4% (emerging) / 2% (developed).
- Data older than STALE_YEARS before as_of_year counts as no_data.
"""

from __future__ import annotations

STALE_YEARS = 3
LOOKBACK = 5
PEAK_WINDOW = 10

# Tests the evaluator can compute. Every other test id in rules.yaml -> "no_data".
AUTOMATED = {
    "pop_2pct", "pop_below_2", "pop_shrinking", "pop_dependency",
    "state_deficit",
    "geo_open",
    "inv_sweet_spot", "inv_low", "inv_excess", "inv_peak30", "inv_peak40",
    "inv_dev_rising", "inv_dev_falling",
    "infl_benchmark", "infl_surge",
    "cur_mild", "cur_3pct", "cur_danger",
    "debt_15", "debt_25", "debt_40",
}

SEVERITY = {"fail": 3, "warning": 2, "ok": 1, "info": 0}


def is_developed(income_level: str | None) -> bool | None:
    if not income_level:
        return None
    return income_level == "HIC"


class _Series:
    """Year->value series with helpers. Returns None when data is missing/stale."""

    def __init__(self, data: dict[int, float] | None, as_of_year: int):
        self.data = data or {}
        self.as_of = as_of_year

    def latest_year(self) -> int | None:
        ys = [y for y in self.data if y <= self.as_of]
        if not ys:
            return None
        y = max(ys)
        return y if y >= self.as_of - STALE_YEARS else None

    def latest(self) -> float | None:
        y = self.latest_year()
        return None if y is None else self.data[y]

    def back(self, n: int) -> float | None:
        y = self.latest_year()
        return None if y is None else self.data.get(y - n)

    def change(self, n: int = LOOKBACK) -> float | None:
        a, b = self.latest(), self.back(n)
        return None if a is None or b is None else a - b

    def cagr(self, n: int = LOOKBACK) -> float | None:
        a, b = self.latest(), self.back(n)
        if a is None or b is None or b <= 0 or a <= 0:
            return None
        return ((a / b) ** (1 / n) - 1) * 100

    def window(self, n: int) -> list[float]:
        y = self.latest_year()
        if y is None:
            return []
        return [self.data[k] for k in range(y - n + 1, y + 1) if k in self.data]

    def peak(self, n: int = PEAK_WINDOW) -> float | None:
        w = self.window(n)
        return max(w) if w else None


def evaluate_country(
    indicators: dict[str, dict[int, float]],
    income_level: str | None,
    as_of_year: int,
    tests: list[dict],
) -> list[dict]:
    """
    tests: flat list of {id, rule_id, result, when} (from rules.yaml).
    Returns one dict per test: {test_id, rule_id, result, status, detail}
    status: "triggered" | "not_triggered" | "no_data".
    """
    s = {k: _Series(v, as_of_year) for k, v in indicators.items()}
    for k in ("working_age_pop", "dependency_ratio", "trade_pct_gdp", "investment_pct_gdp",
              "cpi_yoy", "current_account_pct_gdp", "private_credit_pct_gdp", "deficit_pct_gdp"):
        s.setdefault(k, _Series(None, as_of_year))
    dev = is_developed(income_level)

    def res(cond: bool | None, detail: str):
        if cond is None:
            return "no_data", "insufficient data"
        return ("triggered" if cond else "not_triggered"), detail

    def f(v):  # format
        return "n/a" if v is None else f"{v:.2f}"

    out = []
    for t in tests:
        tid = t["id"]
        status, detail = "no_data", "no free data source"
        if tid in AUTOMATED:
            status, detail = _eval(tid, s, dev, res, f)
        out.append({"test_id": tid, "rule_id": t["rule_id"], "result": t["result"],
                    "status": status, "detail": detail})
    return out


def _eval(tid, s, dev, res, f):
    wa, dr = s["working_age_pop"], s["dependency_ratio"]
    inv, cpi = s["investment_pct_gdp"], s["cpi_yoy"]
    ca, pc = s["current_account_pct_gdp"], s["private_credit_pct_gdp"]

    if tid in ("pop_2pct", "pop_below_2", "pop_shrinking"):
        g = wa.cagr()
        if g is None:
            return res(None, "")
        cond = {"pop_2pct": g >= 2, "pop_below_2": 0 <= g < 2, "pop_shrinking": g < 0}[tid]
        return res(cond, f"working-age growth {f(g)}%/yr (5y)")
    if tid == "pop_dependency":
        c = dr.change()
        return res(None if c is None else c > 0, f"dependency ratio change {f(c)} pts (5y)")
    if tid == "state_deficit":
        v = s["deficit_pct_gdp"].latest()
        return res(None if v is None else v < -3, f"net lending {f(v)}% of GDP")
    if tid == "geo_open":
        v = s["trade_pct_gdp"].latest()
        return res(None if v is None else v >= 60, f"trade {f(v)}% of GDP")

    if tid in ("inv_sweet_spot", "inv_low", "inv_dev_rising", "inv_dev_falling"):
        v, c = inv.latest(), inv.change()
        if v is None or c is None or dev is None:
            return res(None, "")
        d = f"investment {f(v)}% of GDP, 5y change {f(c)} pts, {'developed' if dev else 'emerging'}"
        cond = {
            "inv_sweet_spot": (not dev) and 25 <= v <= 35 and c > 0,
            "inv_low": (not dev) and v <= 20 and c < 0,
            "inv_dev_rising": dev and c > 0,
            "inv_dev_falling": dev and c < 0,
        }[tid]
        return res(cond, d)
    if tid == "inv_excess":
        v = inv.latest()
        return res(None if v is None else v > 40, f"investment {f(v)}% of GDP")
    if tid in ("inv_peak30", "inv_peak40"):
        v, p, c = inv.latest(), inv.peak(), inv.change()
        if v is None or p is None or c is None:
            return res(None, "")
        limit = 30 if tid == "inv_peak30" else 40
        return res(p > limit and c < 0, f"10y peak {f(p)}%, latest {f(v)}%, 5y change {f(c)} pts")

    if tid in ("infl_benchmark", "infl_surge"):
        v = cpi.latest()
        if v is None or (tid == "infl_benchmark" and dev is None):
            return res(None, "")
        cond = v >= 20 if tid == "infl_surge" else v > (2 if dev else 4)
        return res(cond, f"CPI {f(v)}% yoy")

    if tid in ("cur_mild", "cur_3pct", "cur_danger"):
        w = ca.window(5)
        if len(w) < 5:
            return res(None, "")
        avg_def = -sum(w) / 5
        cond = {"cur_mild": 2 <= avg_def < 4,
                "cur_3pct": all(-x > 3 for x in w),
                "cur_danger": avg_def >= 5}[tid]
        return res(cond, f"5y avg current-account deficit {f(avg_def)}% of GDP")

    if tid in ("debt_15", "debt_25", "debt_40"):
        c = pc.change()
        if c is None:
            return res(None, "")
        cond = {"debt_15": 15 <= c < 25, "debt_25": 25 <= c < 40, "debt_40": c >= 40}[tid]
        return res(cond, f"private credit change {f(c)} pts of GDP (5y)")
    return "no_data", "not implemented"


def rule_status(test_results: list[dict]) -> str:
    """fail > warning (triggered) > ok (triggered) > clear (data, nothing triggered) > no_data."""
    best, any_data = None, False
    for r in test_results:
        if r["status"] == "no_data":
            continue
        any_data = True
        if r["status"] == "triggered":
            if best is None or SEVERITY[r["result"]] > SEVERITY[best]:
                best = r["result"]
    if best in ("fail", "warning"):
        return best
    if best == "ok":
        return "ok"
    return "clear" if any_data else "no_data"


def country_flags(test_results: list[dict]) -> dict[str, str]:
    """rule_id -> status."""
    by_rule: dict[str, list[dict]] = {}
    for r in test_results:
        by_rule.setdefault(r["rule_id"], []).append(r)
    return {rid: rule_status(rs) for rid, rs in by_rule.items()}


def is_flagged(status: str) -> bool:
    return status in ("warning", "fail")

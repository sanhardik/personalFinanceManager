"""Chunk 14C: pure unit tests (no DB, no network) + DB endpoint tests with a fake World Bank client."""

import pytest

from app.services import macro_fetcher
from app.services.country_tests import (
    AUTOMATED, country_flags, evaluate_country, is_developed, rule_status,
)
from app.services.world_rules import load_definitions

Y = 2024


def series(vals, end=Y):
    """list of values ending at `end`, oldest first."""
    return {end - len(vals) + 1 + i: v for i, v in enumerate(vals)}


def all_tests():
    d = load_definitions()
    return [{"id": t["id"], "rule_id": r["id"], "result": t["result"], "when": t["when"]}
            for r in d["rules"] for t in r["tests"]]


def run(ind, income="UMC"):
    return {r["test_id"]: r for r in evaluate_country(ind, income, Y, all_tests())}


def test_automated_ids_exist_in_rules_yaml():
    ids = {t["id"] for t in all_tests()}
    assert AUTOMATED <= ids


def test_unautomatable_tests_are_no_data():
    r = run({})
    assert r["ineq_outlier"]["status"] == "no_data"
    assert r["pol_tenure"]["status"] == "no_data"
    assert r["pop_2pct"]["status"] == "no_data"  # automated but no data


def test_developed_flag():
    assert is_developed("HIC") is True and is_developed("UMC") is False and is_developed(None) is None


def test_working_age_growth_bands():
    grow = {"working_age_pop": series([100, 103, 106, 109, 112, 115])}  # ~2.8%/yr
    r = run(grow)
    assert r["pop_2pct"]["status"] == "triggered"
    assert r["pop_below_2"]["status"] == "not_triggered"
    shrink = {"working_age_pop": series([100, 99, 98, 97, 96, 95])}
    r = run(shrink)
    assert r["pop_shrinking"]["status"] == "triggered" and r["pop_2pct"]["status"] == "not_triggered"
    flat = {"working_age_pop": series([100, 100.5, 101, 101.5, 102, 102.5])}
    assert run(flat)["pop_below_2"]["status"] == "triggered"


def test_dependency_rising():
    assert run({"dependency_ratio": series([50, 51, 52, 53, 54, 55])})["pop_dependency"]["status"] == "triggered"
    assert run({"dependency_ratio": series([55, 54, 53, 52, 51, 50])})["pop_dependency"]["status"] == "not_triggered"


def test_deficit_and_trade():
    assert run({"deficit_pct_gdp": {Y: -4.0}})["state_deficit"]["status"] == "triggered"
    assert run({"deficit_pct_gdp": {Y: -2.0}})["state_deficit"]["status"] == "not_triggered"
    assert run({"trade_pct_gdp": {Y: 60.0}})["geo_open"]["status"] == "triggered"
    assert run({"trade_pct_gdp": {Y: 59.9}})["geo_open"]["status"] == "not_triggered"


def test_investment_emerging_sweet_spot_and_low():
    r = run({"investment_pct_gdp": series([26, 27, 28, 29, 30, 31])}, "UMC")
    assert r["inv_sweet_spot"]["status"] == "triggered" and r["inv_low"]["status"] == "not_triggered"
    r = run({"investment_pct_gdp": series([24, 23, 22, 21, 20, 19])}, "LMC")
    assert r["inv_low"]["status"] == "triggered"
    # developed markets never trigger emerging tests
    r = run({"investment_pct_gdp": series([26, 27, 28, 29, 30, 31])}, "HIC")
    assert r["inv_sweet_spot"]["status"] == "not_triggered" and r["inv_dev_rising"]["status"] == "triggered"


def test_investment_peaks_and_excess():
    falling = [42, 41, 38, 35, 32, 30, 29, 28, 27, 26]
    r = run({"investment_pct_gdp": series(falling)}, "UMC")
    assert r["inv_peak40"]["status"] == "triggered" and r["inv_peak30"]["status"] == "triggered"
    r = run({"investment_pct_gdp": series([41] * 6)})
    assert r["inv_excess"]["status"] == "triggered"
    assert r["inv_peak40"]["status"] == "not_triggered"  # not falling


def test_inflation_benchmarks():
    assert run({"cpi_yoy": {Y: 4.5}}, "UMC")["infl_benchmark"]["status"] == "triggered"
    assert run({"cpi_yoy": {Y: 4.0}}, "UMC")["infl_benchmark"]["status"] == "not_triggered"
    assert run({"cpi_yoy": {Y: 2.5}}, "HIC")["infl_benchmark"]["status"] == "triggered"
    assert run({"cpi_yoy": {Y: 25}})["infl_surge"]["status"] == "triggered"
    assert run({"cpi_yoy": {Y: 4.5}}, None)["infl_benchmark"]["status"] == "no_data"


def test_current_account():
    r = run({"current_account_pct_gdp": series([-3.5] * 5)})
    assert r["cur_mild"]["status"] == "triggered" and r["cur_3pct"]["status"] == "triggered"
    assert r["cur_danger"]["status"] == "not_triggered"
    r = run({"current_account_pct_gdp": series([-6, -5, -5, -6, -5])})
    assert r["cur_danger"]["status"] == "triggered"
    assert run({"current_account_pct_gdp": series([-6, -5])})["cur_danger"]["status"] == "no_data"


def test_private_credit_change_bands():
    def band2(delta):
        return run({"private_credit_pct_gdp": {Y - 5: 50.0, Y: 50.0 + delta}})
    assert band2(16)["debt_15"]["status"] == "triggered"
    assert band2(26)["debt_25"]["status"] == "triggered" and band2(26)["debt_15"]["status"] == "not_triggered"
    assert band2(40)["debt_40"]["status"] == "triggered"
    assert band2(5)["debt_15"]["status"] == "not_triggered"


def test_stale_data_is_no_data():
    old = {"trade_pct_gdp": {Y - 6: 80.0}}
    assert run(old)["geo_open"]["status"] == "no_data"


def test_rule_status_precedence():
    mk = lambda res, st: {"rule_id": "r", "result": res, "status": st, "test_id": "x", "detail": ""}
    assert rule_status([mk("ok", "triggered"), mk("fail", "triggered")]) == "fail"
    assert rule_status([mk("ok", "triggered"), mk("warning", "triggered")]) == "warning"
    assert rule_status([mk("ok", "triggered")]) == "ok"
    assert rule_status([mk("warning", "not_triggered")]) == "clear"
    assert rule_status([mk("warning", "no_data")]) == "no_data"
    assert country_flags([mk("fail", "triggered")]) == {"r": "fail"}


# ---------------------------------------------------------------- fetcher parsing


def test_pseudo_and_coverage_filters():
    assert macro_fetcher.is_real_country("US") and not macro_fetcher.is_real_country("ZZ")
    assert not macro_fetcher.is_real_country("EU") and not macro_fetcher.is_real_country("usa")
    assert macro_fetcher.fetchable_countries(["US", "TW", "EU", "ZZ", "CN", "US"]) == ["CN", "US"]


def test_parse_indicator_payload():
    payload = [{"page": 1}, [
        {"country": {"id": "US"}, "date": "2023", "value": 3.5},
        {"country": {"id": "US"}, "date": "2022", "value": None},
        {"country": {"id": "EU"}, "date": "2023", "value": 1.0},   # aggregate dropped
        {"country": {"id": "CN"}, "date": "bad", "value": 1.0},
    ]]
    assert macro_fetcher.parse_indicator_payload(payload) == [("US", 2023, 3.5)]
    with pytest.raises(ValueError):
        macro_fetcher.parse_indicator_payload([{"message": [{"id": "120"}]}])  # falsy-safe below
    with pytest.raises(ValueError):
        macro_fetcher.parse_indicator_payload([{"message": "bad indicator"}])
    with pytest.raises(ValueError):
        macro_fetcher.parse_indicator_payload({})


def test_parse_profiles_payload():
    payload = [{"page": 1}, [
        {"iso2Code": "AU", "name": "Australia", "incomeLevel": {"id": "HIC"}},
        {"iso2Code": "1W", "name": "World", "incomeLevel": {"id": "NA"}},
    ]]
    assert macro_fetcher.parse_profiles_payload(payload) == [
        {"country_code": "AU", "name": "Australia", "income_level": "HIC"}]
    assert macro_fetcher.parse_profiles_payload([{"page": 1}, None]) == []


class FakeWB:
    def __init__(self, fail_key=None):
        self.fail_key = fail_key

    async def profiles(self, countries):
        names = {"US": ("United States", "HIC"), "CN": ("China", "UMC")}
        return [{}, [{"iso2Code": c, "name": names[c][0], "incomeLevel": {"id": names[c][1]}}
                     for c in countries if c in names]]

    async def indicator(self, countries, wb_code, start, end):
        if self.fail_key and wb_code == macro_fetcher.INDICATORS[self.fail_key]:
            raise RuntimeError("boom")
        if wb_code != macro_fetcher.INDICATORS["cpi_yoy"] and wb_code != macro_fetcher.INDICATORS["trade_pct_gdp"]:
            return [{}, []]
        v = 25.0 if wb_code == macro_fetcher.INDICATORS["cpi_yoy"] else 70.0
        return [{}, [{"country": {"id": c}, "date": str(end), "value": v} for c in countries]]


@pytest.mark.asyncio
async def test_fetch_all_isolates_errors():
    rows, profiles, errors = await macro_fetcher.fetch_all(FakeWB(fail_key="dependency_ratio"), ["US"], 2010, 2024)
    assert any(k == "cpi_yoy" for _, k, _, _ in rows)
    assert len(errors) == 1 and errors[0].startswith("dependency_ratio")
    assert profiles[0]["country_code"] == "US"


# ---------------------------------------------------------------- endpoints (need MariaDB test DB)


@pytest.mark.asyncio
async def test_refresh_countries_and_flags(client):
    from app.main import app
    from app.routers.world_rules import get_wb_client

    app.dependency_overrides[get_wb_client] = lambda: FakeWB()
    try:
        for code, items in {
            "AAA": [("US", 0.6), ("CN", 0.3), ("ZZ", 0.1)],
            "BBB": [("US", 1.0)],
        }.items():
            r = await client.put("/world-rules/exposure", json={
                "security_code": code, "as_of": "2025-01-01", "needs_review": False,
                "items": [{"country_code": c, "weight": w, "source": "test"} for c, w in items]})
            assert r.status_code == 200, r.text

        r = await client.post("/world-rules/macro/refresh", json={"end_year": 2024})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["countries"] == ["CN", "US"] and body["skipped"] == ["ZZ"]
        assert body["indicators_saved"] == 4 and body["profiles_saved"] == 2

        r = await client.get("/world-rules/countries", params={"as_of_year": 2024})
        by = {c["country_code"]: c for c in r.json()}
        assert by["CN"]["income_level"] == "UMC"
        assert by["CN"]["flags"]["inflation"] == "fail"       # cpi 25 >= 20
        assert by["US"]["flags"]["geography"] == "ok"         # trade 70 >= 60

        r = await client.get("/world-rules/flags", params={"as_of_year": 2024})
        flags = {h["security_code"]: h for h in r.json()}
        infl = flags["AAA"]["rules"]["inflation"]
        # US inflation also flagged (cpi 25 > 2 developed); CN fail; ZZ unscored
        assert infl["flagged_share"] == 0.9 and infl["unscored_share"] == 0.1
        assert flags["AAA"]["rules_flagged"] >= 1
        assert flags["BBB"]["rules"]["geography"]["flagged_share"] == 0.0

        r = await client.get("/world-rules/portfolio", params={"as_of_year": 2024})
        body = r.json()
        assert body["summary"]["weighting"] == "equal" and body["summary"]["holdings"] == 2
        assert {h["security_code"] for h in body["holdings"]} == {"AAA", "BBB"}
        assert body["holdings"][0]["sws"] is None
    finally:
        app.dependency_overrides.pop(get_wb_client, None)

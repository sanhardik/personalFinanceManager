"""
Tests for World Rules (Chunk 14B): rule definitions loader, country exposure,
and SWS snapshot ingest.

Covers: rules.yaml validity + help text, validation failures, code
normalisation, exposure CRUD/validation, unmapped-holding flagging, SWS upsert.
"""

import copy
import io
import os

import pytest
from httpx import AsyncClient

from app.services.world_rules import (
    HELP_KEYS,
    REQUIRED_RULE_IDS,
    load_definitions,
    normalise_code,
    validate_definitions,
)

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


async def _upload_superhero(client: AsyncClient):
    with open(os.path.join(FIXTURES_DIR, "superhero_sample.csv")) as f:
        content = f.read()
    r = await client.post(
        "/upload",
        files={"file": ("superhero_sample.csv", io.BytesIO(content.encode()), "text/csv")},
    )
    assert r.status_code == 200, r.text


def _exposure(code="NVDA", items=None, **kw):
    items = items if items is not None else [
        {"country_code": "US", "weight": 0.6, "source": "10-K FY2025"},
        {"country_code": "TW", "weight": 0.25},
        {"country_code": "XX", "weight": 0.15},
    ]
    return {"security_code": code, "as_of": "2026-11-25", "items": items, **kw}


# ── Loader / definitions (unit) ───────────────────────────────

def test_rules_yaml_is_valid():
    d = load_definitions()
    assert validate_definitions(d) == []
    assert [r["id"] for r in d["rules"]] == REQUIRED_RULE_IDS


def test_every_rule_has_help_text():
    for r in load_definitions()["rules"]:
        for k in HELP_KEYS:
            assert r["help"][k].strip(), f"{r['id']} help.{k} empty"


def test_validate_flags_missing_help():
    d = copy.deepcopy(load_definitions())
    d["rules"][0]["help"]["summary"] = ""
    probs = validate_definitions(d)
    assert any("help.summary" in p for p in probs)


def test_validate_flags_bad_result_and_missing_rule():
    d = copy.deepcopy(load_definitions())
    d["rules"][1]["tests"][0]["result"] = "great"
    d["rules"].pop()
    probs = validate_definitions(d)
    assert any("result must be one of" in p for p in probs)
    assert any("rule ids must be exactly" in p for p in probs)


def test_every_test_cites_the_book_and_has_no_score():
    for r in load_definitions()["rules"]:
        assert r["tests"], r["id"]
        for t in r["tests"]:
            assert t["ref"].strip() and t["evidence"].strip(), (r["id"], t["id"])
            assert "score" not in t and "delta" not in t, (r["id"], t["id"])


def test_validate_rejects_scores_and_missing_ref():
    d = copy.deepcopy(load_definitions())
    d["rules"][0]["tests"][0]["score"] = 8
    d["rules"][2]["tests"][0]["ref"] = ""
    probs = validate_definitions(d)
    assert any("must not carry a score" in p for p in probs)
    assert any("no book 'ref'" in p for p in probs)


def test_validate_flags_missing_version():
    d = copy.deepcopy(load_definitions())
    d["meta"]["version"] = ""
    assert "meta.version missing" in validate_definitions(d)


@pytest.mark.parametrize("raw,expected", [
    ("NASDAQ:NVDA", "NVDA"), (" asx:ivv ", "IVV"), ("PMGOLD", "PMGOLD"), ("nvda", "NVDA"),
])
def test_normalise_code(raw, expected):
    assert normalise_code(raw) == expected


# ── GET /world-rules/definitions ──────────────────────────────

@pytest.mark.asyncio
async def test_definitions_endpoint(client: AsyncClient):
    r = await client.get("/world-rules/definitions")
    assert r.status_code == 200
    body = r.json()
    assert body["version"]
    assert len(body["rules"]) == 10
    assert body["help"]["aggregate"]
    assert all(set(HELP_KEYS) <= set(rule["help"]) for rule in body["rules"])
    assert set(body["evidence_by_rule"]) == set(REQUIRED_RULE_IDS)
    assert body["result_levels"] == ["ok", "warning", "fail", "info"]


# ── Exposure ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_exposure_empty(client: AsyncClient):
    r = await client.get("/world-rules/exposure")
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.asyncio
async def test_holdings_listed_unmapped(client: AsyncClient):
    await _upload_superhero(client)
    r = await client.get("/world-rules/exposure")
    rows = r.json()
    codes = {h["security_code"] for h in rows}
    assert {"IVV", "VTS"} <= codes
    assert all(h["mapped"] is False and h["countries"] == [] for h in rows)
    assert all(h["security_name"] for h in rows)


@pytest.mark.asyncio
async def test_put_exposure_creates_and_normalises(client: AsyncClient):
    r = await client.put("/world-rules/exposure", json=_exposure("NASDAQ:nvda"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["security_code"] == "NVDA"
    assert body["mapped"] is True
    assert [c["country_code"] for c in body["countries"]] == ["US", "TW", "XX"]  # weight desc
    assert body["as_of"] == "2026-11-25"
    assert body["needs_review"] is False


@pytest.mark.asyncio
async def test_put_exposure_replaces_previous(client: AsyncClient):
    await client.put("/world-rules/exposure", json=_exposure("BHP"))
    r = await client.put("/world-rules/exposure", json=_exposure(
        "BHP", items=[{"country_code": "CN", "weight": 0.6}, {"country_code": "AU", "weight": 0.4}],
        needs_review=True))
    body = r.json()
    assert [c["country_code"] for c in body["countries"]] == ["CN", "AU"]
    assert body["needs_review"] is True
    rows = (await client.get("/world-rules/exposure")).json()
    assert len([h for h in rows if h["security_code"] == "BHP"]) == 1


@pytest.mark.asyncio
async def test_put_exposure_weights_must_sum_to_one(client: AsyncClient):
    r = await client.put("/world-rules/exposure", json=_exposure(
        items=[{"country_code": "US", "weight": 0.5}, {"country_code": "AU", "weight": 0.3}]))
    assert r.status_code == 422
    assert "sum to 1.0" in r.text


@pytest.mark.asyncio
async def test_put_exposure_tolerates_rounding(client: AsyncClient):
    r = await client.put("/world-rules/exposure", json=_exposure(
        items=[{"country_code": "US", "weight": 0.333}, {"country_code": "AU", "weight": 0.333},
               {"country_code": "GB", "weight": 0.333}]))
    assert r.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("items", [
    [{"country_code": "US", "weight": 0.5}, {"country_code": "us", "weight": 0.5}],  # duplicate
    [{"country_code": "USA", "weight": 1.0}],                                         # bad code
    [{"country_code": "U1", "weight": 1.0}],                                          # non-alpha
    [{"country_code": "US", "weight": 0}],                                            # zero weight
    [{"country_code": "US", "weight": 1.5}],                                          # >1
    [],                                                                               # empty
])
async def test_put_exposure_rejects_bad_items(client: AsyncClient, items):
    r = await client.put("/world-rules/exposure", json=_exposure(items=items))
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_mapped_holding_shows_in_list(client: AsyncClient):
    await _upload_superhero(client)
    await client.put("/world-rules/exposure", json=_exposure(
        "IVV", items=[{"country_code": "US", "weight": 1.0}]))
    rows = {h["security_code"]: h for h in (await client.get("/world-rules/exposure")).json()}
    assert rows["IVV"]["mapped"] is True
    assert rows["VTS"]["mapped"] is False


# ── SWS ingest ────────────────────────────────────────────────

def _sws(date="2026-11-25", items=None):
    return {"snapshot_date": date, "items": items or [
        {"security_code": "NASDAQ:NVDA", "name": "NVIDIA", "listing_country": "us",
         "sector": "Technology", "sws_valuation_score": 1, "fair_value_gap_pct": -12.5},
        {"security_code": "ASX:IVV", "name": "iShares S&P 500", "listing_country": "AU"},
    ]}


@pytest.mark.asyncio
async def test_ingest_sws_inserts_and_normalises(client: AsyncClient):
    r = await client.post("/world-rules/ingest/sws", json=_sws())
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["inserted"], body["updated"]) == (2, 0)
    assert body["unmapped_exposure"] == ["IVV", "NVDA"]
    latest = {s["security_code"]: s for s in (await client.get("/world-rules/sws/latest")).json()}
    assert latest["NVDA"]["listing_country"] == "US"
    assert latest["NVDA"]["sws_valuation_score"] == 1
    assert latest["IVV"]["sws_valuation_score"] is None


@pytest.mark.asyncio
async def test_ingest_sws_upserts_same_date(client: AsyncClient):
    await client.post("/world-rules/ingest/sws", json=_sws())
    r = await client.post("/world-rules/ingest/sws", json=_sws(items=[
        {"security_code": "NVDA", "sws_valuation_score": 3, "fair_value_gap_pct": 5.0}]))
    assert (r.json()["inserted"], r.json()["updated"]) == (0, 1)
    latest = {s["security_code"]: s for s in (await client.get("/world-rules/sws/latest")).json()}
    assert latest["NVDA"]["sws_valuation_score"] == 3
    assert latest["NVDA"]["name"] is None  # upsert replaces values


@pytest.mark.asyncio
async def test_latest_sws_picks_newest_date(client: AsyncClient):
    await client.post("/world-rules/ingest/sws", json=_sws("2026-11-18", [
        {"security_code": "NVDA", "sws_valuation_score": 1}]))
    await client.post("/world-rules/ingest/sws", json=_sws("2026-11-25", [
        {"security_code": "NVDA", "sws_valuation_score": 4}]))
    rows = (await client.get("/world-rules/sws/latest")).json()
    assert len(rows) == 1
    assert rows[0]["snapshot_date"] == "2026-11-25" and rows[0]["sws_valuation_score"] == 4


@pytest.mark.asyncio
async def test_ingest_sws_reports_mapped_as_not_unmapped(client: AsyncClient):
    await client.put("/world-rules/exposure", json=_exposure("NVDA"))
    r = await client.post("/world-rules/ingest/sws", json=_sws())
    assert r.json()["unmapped_exposure"] == ["IVV"]


@pytest.mark.asyncio
@pytest.mark.parametrize("item", [
    {"security_code": "NVDA", "sws_valuation_score": 7},
    {"security_code": "NVDA", "sws_valuation_score": -1},
    {"security_code": "NVDA", "listing_country": "USA"},
])
async def test_ingest_sws_validation(client: AsyncClient, item):
    r = await client.post("/world-rules/ingest/sws", json=_sws(items=[item]))
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_ingest_sws_rejects_duplicate_in_payload(client: AsyncClient):
    r = await client.post("/world-rules/ingest/sws", json=_sws(items=[
        {"security_code": "NVDA"}, {"security_code": "NASDAQ:NVDA"}]))
    assert r.status_code == 422
    assert (await client.get("/world-rules/sws/latest")).json() == []  # nothing committed

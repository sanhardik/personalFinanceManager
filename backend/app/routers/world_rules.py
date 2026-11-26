"""
World Rules endpoints (Chunk 14B) - 10 Rules of Successful Nations analysis.

Routes (mounted under /api; NOT /rules, which is transaction categorisation):
  GET  /world-rules/definitions   - rule definitions incl. per-rule help text
  GET  /world-rules/exposure      - holdings with revenue-by-country exposure (unmapped flagged)
  PUT  /world-rules/exposure      - replace one security's country exposure
  POST /world-rules/ingest/sws    - upsert Simply Wall St snapshots (weekly Mac import)
  GET  /world-rules/sws/latest    - latest SWS snapshot per security
  POST /world-rules/macro/refresh - fetch World Bank indicators for exposed countries (14C)
  GET  /world-rules/countries     - per-country test results and rule statuses (14C)
  GET  /world-rules/flags         - per-holding flagged revenue share per rule (14C)
  GET  /world-rules/portfolio     - portfolio roll-up + holdings + SWS context (14D)
  GET  /world-rules/digest        - short daily text digest for email/Cowork (14F)
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import (
    CountryIndicator,
    CountryProfile,
    RuleCountryExposure,
    StockTrade,
    SwsSnapshot,
)
from app.schemas import (
    MacroRefreshRequest,
    ExposureCountry,
    ExposureHolding,
    ExposurePut,
    SwsIngest,
    SwsIngestResult,
    SwsSnapshotResponse,
)
from app.services import macro_fetcher
from app.services.digest import build_digest
from app.services.portfolio_rollup import rollup
from app.services.country_tests import country_flags, evaluate_country, is_flagged
from app.services.world_rules import load_definitions, normalise_code

router = APIRouter(prefix="/world-rules", tags=["world-rules"])


@router.get("/definitions")
async def get_definitions():
    """Return rule definitions (indicators, tests, help text) from rules.yaml."""
    try:
        d = load_definitions()
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="rules.yaml not found")
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    meta = d["meta"]
    return {
        "version": meta["version"],
        "result_levels": meta["result_levels"],
        "help": meta["help"],
        "evidence_by_rule": meta.get("evidence_by_rule", {}),
        "caveats": meta.get("caveats", []),
        "rules": d["rules"],
        "stock_overlay": d.get("stock_overlay", {}),
    }


async def _holding_names(db: AsyncSession) -> dict[str, str]:
    """security_code -> latest security_name, from Buy trades."""
    rows = await db.execute(
        select(StockTrade.security_code, StockTrade.security_name, StockTrade.trade_date)
        .where(StockTrade.trade_type == "Buy")
        .order_by(StockTrade.trade_date)
    )
    return {code: name for code, name, _ in rows.all()}  # later rows overwrite earlier


async def _exposure_rows(db: AsyncSession, code: str | None = None):
    q = select(RuleCountryExposure).order_by(
        RuleCountryExposure.security_code, RuleCountryExposure.weight.desc(),
        RuleCountryExposure.country_code,
    )
    if code:
        q = q.where(RuleCountryExposure.security_code == code)
    return (await db.execute(q)).scalars().all()


def _build(code: str, name: str | None, rows: list[RuleCountryExposure]) -> ExposureHolding:
    return ExposureHolding(
        security_code=code,
        security_name=name,
        mapped=bool(rows),
        needs_review=any(r.needs_review for r in rows),
        as_of=max((r.as_of for r in rows), default=None),
        countries=[ExposureCountry.model_validate(r) for r in rows],
    )


@router.get("/exposure", response_model=list[ExposureHolding])
async def list_exposure(db: AsyncSession = Depends(get_db)):
    """All holdings (from Buy trades) plus any mapped securities; unmapped have countries=[]."""
    names = await _holding_names(db)
    by_code: dict[str, list[RuleCountryExposure]] = {}
    for r in await _exposure_rows(db):
        by_code.setdefault(r.security_code, []).append(r)
    codes = sorted(set(names) | set(by_code))
    return [_build(c, names.get(c), by_code.get(c, [])) for c in codes]


@router.put("/exposure", response_model=ExposureHolding)
async def put_exposure(payload: ExposurePut, db: AsyncSession = Depends(get_db)):
    """Replace the full country exposure of one security."""
    code = normalise_code(payload.security_code)
    if not code:
        raise HTTPException(status_code=422, detail="security_code is empty")
    await db.execute(delete(RuleCountryExposure).where(RuleCountryExposure.security_code == code))
    for it in payload.items:
        db.add(RuleCountryExposure(
            security_code=code, country_code=it.country_code, weight=it.weight,
            source=it.source, note=it.note, as_of=payload.as_of,
            needs_review=payload.needs_review,
        ))
    await db.commit()
    names = await _holding_names(db)
    return _build(code, names.get(code), await _exposure_rows(db, code))


@router.post("/ingest/sws", response_model=SwsIngestResult)
async def ingest_sws(payload: SwsIngest, db: AsyncSession = Depends(get_db)):
    """Upsert SWS snapshots for one date. Reports securities with no exposure mapping yet."""
    inserted = updated = 0
    seen: set[str] = set()
    for it in payload.items:
        code = normalise_code(it.security_code)
        if code in seen:
            raise HTTPException(status_code=422, detail=f"duplicate security in payload: {code}")
        seen.add(code)
        existing = (await db.execute(
            select(SwsSnapshot).where(
                SwsSnapshot.security_code == code,
                SwsSnapshot.snapshot_date == payload.snapshot_date,
            )
        )).scalar_one_or_none()
        values = {
            "name": it.name,
            "listing_country": it.listing_country.upper() if it.listing_country else None,
            "sector": it.sector,
            "sws_valuation_score": it.sws_valuation_score,
            "fair_value_gap_pct": it.fair_value_gap_pct,
        }
        if existing:
            for k, v in values.items():
                setattr(existing, k, v)
            updated += 1
        else:
            db.add(SwsSnapshot(security_code=code, snapshot_date=payload.snapshot_date, **values))
            inserted += 1
    await db.commit()

    mapped = set((await db.execute(
        select(RuleCountryExposure.security_code).distinct()
    )).scalars().all())
    return SwsIngestResult(
        snapshot_date=payload.snapshot_date, inserted=inserted, updated=updated,
        unmapped_exposure=sorted(seen - mapped),
    )


@router.get("/sws/latest", response_model=list[SwsSnapshotResponse])
async def latest_sws(db: AsyncSession = Depends(get_db)):
    """Most recent SWS snapshot per security."""
    latest = (
        select(SwsSnapshot.security_code, func.max(SwsSnapshot.snapshot_date).label("d"))
        .group_by(SwsSnapshot.security_code)
        .subquery()
    )
    q = (
        select(SwsSnapshot)
        .join(latest, (SwsSnapshot.security_code == latest.c.security_code)
              & (SwsSnapshot.snapshot_date == latest.c.d))
        .order_by(SwsSnapshot.security_code)
    )
    return (await db.execute(q)).scalars().all()


# ---------------------------------------------------------------- Chunk 14C


def get_wb_client():
    """Dependency so tests can inject a fake World Bank client."""
    return macro_fetcher.WorldBankClient()


def _flat_tests(d: dict) -> list[dict]:
    return [
        {"id": t["id"], "rule_id": r["id"], "result": t["result"], "when": t["when"]}
        for r in d["rules"] for t in r["tests"]
    ]


@router.post("/macro/refresh")
async def refresh_macro(
    payload: MacroRefreshRequest | None = None,
    db: AsyncSession = Depends(get_db),
    client=Depends(get_wb_client),
):
    """Fetch World Bank data for every real country in the exposure table and store it."""
    payload = payload or MacroRefreshRequest()
    end = payload.end_year or date.today().year
    start = payload.start_year or end - 15
    all_codes = {c for (c,) in (await db.execute(select(RuleCountryExposure.country_code).distinct())).all()}
    countries = macro_fetcher.fetchable_countries(all_codes)
    skipped = sorted(all_codes - set(countries))
    if not countries:
        return {"countries": [], "skipped": skipped, "indicators_saved": 0,
                "profiles_saved": 0, "errors": []}

    rows, profiles, errors = await macro_fetcher.fetch_all(client, countries, start, end)

    # Replace only what was fetched successfully, so a failed indicator keeps its old data.
    fetched_keys = {(c, k) for c, k, _, _ in rows}
    for c, k in fetched_keys:
        await db.execute(delete(CountryIndicator).where(
            CountryIndicator.country_code == c, CountryIndicator.indicator_key == k))
    for c, k, y, v in rows:
        db.add(CountryIndicator(country_code=c, indicator_key=k, year=y, value=v,
                                source=macro_fetcher.SOURCE))
    for p in profiles:
        existing = await db.get(CountryProfile, p["country_code"])
        if existing:
            existing.name, existing.income_level = p["name"], p["income_level"]
        else:
            db.add(CountryProfile(**p))
    await db.commit()
    return {"countries": countries, "skipped": skipped, "indicators_saved": len(rows),
            "profiles_saved": len(profiles), "errors": errors}


async def _country_results(db: AsyncSession, as_of_year: int) -> dict[str, dict]:
    """country_code -> {name, income_level, results, flags, indicators(latest)}."""
    d = load_definitions()
    tests = _flat_tests(d)
    profiles = {p.country_code: p for p in (await db.execute(select(CountryProfile))).scalars()}
    series: dict[str, dict[str, dict[int, float]]] = {}
    for r in (await db.execute(select(CountryIndicator))).scalars():
        series.setdefault(r.country_code, {}).setdefault(r.indicator_key, {})[r.year] = r.value
    out = {}
    for code in sorted(set(series) | set(profiles)):
        prof = profiles.get(code)
        income = prof.income_level if prof else None
        results = evaluate_country(series.get(code, {}), income, as_of_year, tests)
        latest = {k: v[max(v)] for k, v in series.get(code, {}).items() if v}
        out[code] = {
            "country_code": code,
            "name": prof.name if prof else None,
            "income_level": income,
            "latest": latest,
            "tests": results,
            "flags": country_flags(results),
        }
    return out


@router.get("/countries")
async def list_countries(as_of_year: int | None = None, db: AsyncSession = Depends(get_db)):
    """Per-country test results (triggered / not_triggered / no_data) and rule statuses."""
    res = await _country_results(db, as_of_year or date.today().year)
    return list(res.values())


async def _compute_flags(db: AsyncSession, as_of_year: int | None) -> list[dict]:
    """
    Per holding and rule: share of revenue in countries flagged warning/fail by the book's tests.
    unscored_share = revenue in regions/unspecified (EU, AP, LA, ZZ...), countries without World
    Bank data, or countries with no evaluable test for that rule. rules_flagged = count of the
    10 rules with any flagged exposure. No composite score.
    """
    d = load_definitions()
    rule_ids = [r["id"] for r in d["rules"]]
    countries = await _country_results(db, as_of_year or date.today().year)
    by_code: dict[str, list[RuleCountryExposure]] = {}
    for r in await _exposure_rows(db):
        by_code.setdefault(r.security_code, []).append(r)

    out = []
    for code, rows in sorted(by_code.items()):
        rules = {}
        for rid in rule_ids:
            flagged = unscored = 0.0
            contributors = []
            for r in rows:
                st = (countries.get(r.country_code) or {}).get("flags", {}).get(rid, "no_data")
                if not macro_fetcher.is_real_country(r.country_code) or st == "no_data":
                    unscored += r.weight
                elif is_flagged(st):
                    flagged += r.weight
                    contributors.append({"country_code": r.country_code, "weight": r.weight, "status": st})
            rules[rid] = {
                "flagged_share": round(flagged, 4),
                "unscored_share": round(unscored, 4),
                "contributors": contributors,
            }
        out.append({
            "security_code": code,
            "rules_flagged": sum(1 for v in rules.values() if v["flagged_share"] > 0),
            "needs_review": any(r.needs_review for r in rows),
            "rules": rules,
        })
    return out


@router.get("/flags")
async def holding_flags(as_of_year: int | None = None, db: AsyncSession = Depends(get_db)):
    """Per holding and rule flagged revenue share (see _compute_flags)."""
    return await _compute_flags(db, as_of_year)


@router.get("/portfolio")
async def portfolio_summary(as_of_year: int | None = None, db: AsyncSession = Depends(get_db)):
    """
    Dashboard payload: portfolio roll-up per rule (equal-weighted; no value source yet),
    holdings with the most flagged rules, and latest SWS context (informational only).
    """
    holdings = await _compute_flags(db, as_of_year)
    summary = rollup(holdings)
    latest = (await db.execute(
        select(SwsSnapshot).order_by(SwsSnapshot.security_code, SwsSnapshot.snapshot_date.desc())
    )).scalars().all()
    sws: dict[str, SwsSnapshot] = {}
    for r in latest:
        sws.setdefault(r.security_code, r)
    for h in holdings:
        snap = sws.get(h["security_code"])
        h["sws"] = None if snap is None else {
            "snapshot_date": snap.snapshot_date.isoformat(),
            "valuation_score": snap.sws_valuation_score,
            "fair_value_gap_pct": snap.fair_value_gap_pct,
        }
    return {"summary": summary, "holdings": holdings}


@router.get("/digest")
async def daily_digest(as_of_year: int | None = None, db: AsyncSession = Depends(get_db)):
    """Short deterministic digest (markdown text) for the daily email / Cowork overlay."""
    holdings = await _compute_flags(db, as_of_year)
    names = {r["id"]: r["name"] for r in load_definitions()["rules"]}
    return build_digest({"summary": rollup(holdings), "holdings": holdings}, names,
                        date.today().isoformat())

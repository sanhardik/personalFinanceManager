"""
Macro data fetcher (Chunk 14C): World Bank indicators -> country_indicators.

Only indicators the book's tests need AND the World Bank publishes are fetched here.
Everything else (billionaire wealth, state bank share, energy subsidies, loan-to-deposit,
house prices, politics, media tone) has no free API and is reported as "no_data".

The HTTP call is isolated in `WorldBankClient` so tests inject fake payloads.
The World Bank API is not reachable from the Cowork sandbox; it runs on the Mac/Pi.
"""

from __future__ import annotations

import re

import httpx

BASE_URL = "https://api.worldbank.org/v2"
SOURCE = "worldbank"
MAX_COUNTRIES_PER_CALL = 50

# our key -> World Bank indicator code
INDICATORS: dict[str, str] = {
    "working_age_pop": "SP.POP.1564.TO",          # population aged 15-64, total
    "dependency_ratio": "SP.POP.DPND",            # age dependency ratio (% of working-age)
    "trade_pct_gdp": "NE.TRD.GNFS.ZS",            # trade (% of GDP)
    "investment_pct_gdp": "NE.GDI.FTOT.ZS",       # gross fixed capital formation (% of GDP)
    "cpi_yoy": "FP.CPI.TOTL.ZG",                  # inflation, consumer prices (annual %)
    "current_account_pct_gdp": "BN.CAB.XOKA.GD.ZS",  # current account balance (% of GDP)
    "private_credit_pct_gdp": "FS.AST.PRVT.GD.ZS",   # domestic credit to private sector (% of GDP)
    "gov_expense_pct_gdp": "GC.XPN.TOTL.GD.ZS",   # government expense (% of GDP)
    "deficit_pct_gdp": "GC.NLD.TOTL.GD.ZS",       # net lending/borrowing (% of GDP); negative = deficit
    "tax_pct_gdp": "GC.TAX.TOTL.GD.ZS",           # tax revenue (% of GDP)
}

_ISO2 = re.compile(r"^[A-Z]{2}$")
# Regional/unspecified buckets used in exposure files: not real countries.
PSEUDO_CODES = {"EU", "AP", "LA", "ZZ", "XX"}
# Exposure codes the World Bank does not publish data for.
NO_WB_COVERAGE = {"TW"}


def is_real_country(code: str) -> bool:
    return bool(_ISO2.match(code)) and code not in PSEUDO_CODES


def fetchable_countries(codes) -> list[str]:
    return sorted({c for c in codes if is_real_country(c) and c not in NO_WB_COVERAGE})


def parse_indicator_payload(payload) -> list[tuple[str, int, float]]:
    """World Bank JSON [meta, rows] -> [(ISO2, year, value)], skipping null values."""
    if not isinstance(payload, list) or not payload:
        raise ValueError("unexpected World Bank response")
    head = payload[0]
    if isinstance(head, dict) and head.get("message"):
        raise ValueError(f"World Bank error: {head['message']}")
    rows = payload[1] if len(payload) > 1 else None
    out: list[tuple[str, int, float]] = []
    for r in rows or []:
        if r.get("value") is None:
            continue
        code = ((r.get("country") or {}).get("id") or "").upper()
        try:
            year = int(r["date"])
        except (KeyError, ValueError, TypeError):
            continue
        if is_real_country(code):
            out.append((code, year, float(r["value"])))
    return out


def parse_profiles_payload(payload) -> list[dict]:
    """World Bank /country JSON -> [{country_code, name, income_level}]."""
    if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
        return []
    out = []
    for r in payload[1]:
        code = (r.get("iso2Code") or "").upper()
        if not is_real_country(code):
            continue
        out.append({
            "country_code": code,
            "name": r.get("name"),
            "income_level": (r.get("incomeLevel") or {}).get("id"),
        })
    return out


class WorldBankClient:
    """Thin async client. Tests replace this with a fake exposing the same two methods."""

    def __init__(self, http: httpx.AsyncClient | None = None, timeout: float = 30.0):
        self._http = http
        self._timeout = timeout

    async def _get(self, path: str, params: dict):
        params = {"format": "json", **params}
        if self._http is not None:
            r = await self._http.get(f"{BASE_URL}{path}", params=params)
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as c:
                r = await c.get(f"{BASE_URL}{path}", params=params)
        r.raise_for_status()
        return r.json()

    async def indicator(self, countries: list[str], wb_code: str, start: int, end: int):
        return await self._get(
            f"/country/{';'.join(countries)}/indicator/{wb_code}",
            {"date": f"{start}:{end}", "per_page": 20000},
        )

    async def profiles(self, countries: list[str]):
        return await self._get(f"/country/{';'.join(countries)}", {"per_page": 500})


def _chunks(items: list[str], n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]


async def fetch_all(client, countries: list[str], start_year: int, end_year: int):
    """
    Returns (indicator_rows, profiles, errors).
    indicator_rows: [(country, key, year, value)]; errors: [str] for failed calls
    (one bad indicator never aborts the rest).
    """
    rows: list[tuple[str, str, int, float]] = []
    profiles: list[dict] = []
    errors: list[str] = []
    for chunk in _chunks(countries, MAX_COUNTRIES_PER_CALL):
        try:
            profiles += parse_profiles_payload(await client.profiles(chunk))
        except Exception as e:  # network / parse: record and continue
            errors.append(f"profiles: {e}")
        for key, wb_code in INDICATORS.items():
            try:
                payload = await client.indicator(chunk, wb_code, start_year, end_year)
                rows += [(c, key, y, v) for c, y, v in parse_indicator_payload(payload)]
            except Exception as e:
                errors.append(f"{key}: {e}")
    return rows, profiles, errors

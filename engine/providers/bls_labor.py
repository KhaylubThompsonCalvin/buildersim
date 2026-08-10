"""BLS OEWS wage provider.

Series IDs are constructed, not searched:
    OE  U  M  <7-digit area>  000000  <6-digit SOC, no hyphen>  03
                                                                ^^ mean hourly wage

Datatype codes, verified against the live endpoint for SOC 47-2031 in area
0038900 (the annual figures are the hourly ones x 2080, which is how the
mapping was confirmed):

    01  employment                    9210
    03  MEAN HOURLY WAGE             37.47   <- what we want
    04  mean annual wage            77940    (= 37.47 x 2080)
    06  hourly 10th percentile       22.81
    07  hourly 25th percentile       28.53
    08  hourly median                35.44
    13  annual median               73710    (= 35.44 x 2080)

Using 13 yields an annual salary where an hourly rate is expected, inflating
labor cost by roughly 2000x. The check that catches this is
test_wage_is_an_hourly_rate_not_an_annual_salary.

The `fetch` callable is injected so the default test suite never touches the
network. `http_fetch` is the only function here that makes a request.
"""
from __future__ import annotations

import csv
import pathlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx

from engine.models.price import PriceContext, PriceRef

BLS_ENDPOINT = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
MEAN_HOURLY_WAGE = "03"
TIMEOUT_SECONDS = 10.0


def load_crosswalk(path: pathlib.Path) -> dict[str, str]:
    """Load a ZIP -> CBSA crosswalk. Columns: zip,cbsa."""
    crosswalk: dict[str, str] = {}
    with pathlib.Path(path).open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            zip_code = (row.get("zip") or "").strip()
            cbsa = (row.get("cbsa") or "").strip()
            if zip_code and cbsa:
                crosswalk[zip_code] = cbsa
    return crosswalk


def resolve_metro(zip_code: str, crosswalk: dict[str, str]) -> str | None:
    return crosswalk.get(zip_code.strip())


def http_fetch(series_id: str, api_key: str | None = None) -> dict:
    payload: dict = {"seriesid": [series_id]}
    if api_key:
        payload["registrationkey"] = api_key
    response = httpx.post(BLS_ENDPOINT, json=payload, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


class BlsLaborProvider:
    name = "bls"

    def __init__(
        self,
        fetch: Callable[[str], dict],
        crosswalk: dict[str, str],
        api_key: str | None = None,
    ) -> None:
        self._fetch = fetch
        self.crosswalk = crosswalk
        self.api_key = api_key

    @staticmethod
    def series_id(cbsa: str, soc: str) -> str:
        area = cbsa.zfill(7)
        occupation = soc.replace("-", "").zfill(6)
        return f"OEUM{area}000000{occupation}{MEAN_HOURLY_WAGE}"

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        return None

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        cbsa = ctx.metro or resolve_metro(ctx.site_zip, self.crosswalk)
        if not cbsa:
            return None
        try:
            payload = self._fetch(self.series_id(cbsa, soc))
        except Exception:
            return None
        if payload.get("status") != "REQUEST_SUCCEEDED":
            return None
        try:
            entry = payload["Results"]["series"][0]["data"][0]
            value = Decimal(entry["value"])
            year = int(entry["year"])
        except (KeyError, IndexError, ValueError, InvalidOperation):
            return None

        return PriceRef(
            value=value,
            unit="hr",
            source=f"bls:oews:{soc}:{cbsa}",
            as_of=date(year, 5, 1),
            confidence="confirmed",
            rule=(
                f"BLS OEWS mean hourly wage for SOC {soc} in area {cbsa}, "
                f"reference year {year}"
            ),
        )

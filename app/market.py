"""Stock prices and valuation.

Prices come from Tiingo (free key, personal use). Everything else is from SEC filings.
A P/E uses earnings of the last four quarters, not the last annual report, which
can be up to a year old.
"""
from __future__ import annotations

import asyncio
import json
import time
from bisect import bisect_left, bisect_right
from datetime import date, timedelta
from math import prod
from statistics import median, quantiles

import httpx

from .concepts import (CASH, CURRENT_DEBT, DA, EPS, FLOW, LONG_DEBT, SHARES, SHORT_DEBT,
                       SHORT_INVESTMENTS)
from .sec import CACHE, setting

BENCHMARK = "SPY"  # a fund that tracks the S&P 500
YEARS = 5
FORMS = {"10-K", "10-K/A", "10-KT", "10-Q", "10-Q/A"}

class MarketError(Exception):
    pass


class NoKey(MarketError):
    pass


# ---------- prices ----------

class Prices:
    def __init__(self):
        self._http: httpx.AsyncClient | None = None
        self._gate = asyncio.Semaphore(4)

    async def close(self):
        if self._http:
            await self._http.aclose()

    async def get(self, ticker: str, days: int, key: str | None = None) -> list[dict]:
        """Daily rows, oldest first: d date, c close, a adjusted close, v dividend, s split factor."""
        path = CACHE / f"price-{ticker}-{days}.json"
        if key is None and path.exists() and time.time() - path.stat().st_mtime < 12 * 3600:
            return json.loads(path.read_text())
        token = key or setting("TIINGO_API_KEY")
        if not token:
            raise NoKey("Add a free price key to see the stock price and P/E.")
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=40)
        start = (date.today() - timedelta(days=days)).isoformat()
        try:
            async with self._gate:
                res = await self._http.get(f"https://api.tiingo.com/tiingo/daily/{ticker}/prices", params={"startDate": start},
                                           headers={"Authorization": f"Token {token}"})
        except httpx.HTTPError as e:
            raise MarketError("Could not reach the price service. Try again shortly.") from e
        if res.status_code in (401, 403):
            raise NoKey("The price service didn't accept the key. Check that you copied all of it.")
        if res.status_code == 404:
            raise MarketError(f"The price service has no prices for {ticker}.")
        if res.status_code == 429:
            raise MarketError("The free price plan's hourly limit is used up. Prices already loaded still work. Try new companies in an hour.")
        if res.status_code != 200:
            raise MarketError(f"The price service returned an error ({res.status_code}). Try again shortly.")
        try:
            data = res.json()
        except ValueError as e:
            raise MarketError("The price service sent an unreadable answer. Try again shortly.") from e
        if not isinstance(data, list) or not data:
            raise MarketError(f"The price service has no recent prices for {ticker}.")
        rows = [{"d": r["date"][:10], "c": r["close"], "a": r.get("adjClose") or r["close"], "v": r.get("divCash") or 0,
                 "s": r.get("splitFactor") or 1} for r in data if r.get("close")]
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(rows, separators=(",", ":")))
        return rows


def splits_of(rows: list[dict]) -> list[tuple[str, float]]:
    return [(r["d"], r["s"]) for r in rows if r["s"] != 1]


def later_splits(splits, day: str) -> float:
    """Combined factor of the splits after a date, to put old per-share figures on today's basis."""
    return prod(f for d, f in splits if d > day)


# ---------- last four quarters ----------

def _d(s):
    return date.fromisoformat(s)


def _rows(facts, tag, unit):
    return [r for r in facts.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {}).get(unit, []) if r.get("form") in FORMS]


def _near(a, b, days=10):
    return abs((_d(a) - _d(b)).days) <= days


def _series(rows) -> list[dict]:
    """Last-four-quarters totals: last full year + this year so far - the same part of last year."""
    flows = [{**r, "n": (_d(r["end"]) - _d(r["start"])).days + 1} for r in rows if "start" in r]
    annual = sorted((r for r in flows if 340 <= r["n"] <= 385), key=lambda r: (r["end"], r["filed"]))
    out: dict[str, dict] = {}
    for r in annual:
        out.setdefault(r["end"], {"end": r["end"], "filed": r["filed"], "parts": [(r["val"], r["filed"], 1)]})
    for r in sorted((r for r in flows if 75 <= r["n"] <= 300), key=lambda r: r["filed"]):
        if r["end"] in out:
            continue
        year = [a for a in annual if a["filed"] <= r["filed"] and _near(r["start"], (_d(a["end"]) + timedelta(days=1)).isoformat())]
        if not year:
            continue
        year = year[-1]
        before = [p for p in flows if p["filed"] <= r["filed"] and _near(p["start"], year["start"]) and abs(p["n"] - r["n"]) <= 10]
        if not before:
            continue
        prior = next((p for p in before if p["accn"] == r["accn"]), before[-1])
        out[r["end"]] = {"end": r["end"], "filed": r["filed"],
                         "parts": [(year["val"], year["filed"], 1), (r["val"], r["filed"], 1), (prior["val"], prior["filed"], -1)]}
    return sorted(out.values(), key=lambda x: x["end"])


def ttm(facts: dict, tags: list[str], unit="USD", splits=()) -> list[dict]:
    """The tag with the newest figures wins, because companies switch tags."""
    best: list[dict] = []
    for tag in tags:
        s = _series(_rows(facts, tag, unit))
        if s and (not best or s[-1]["end"] > best[-1]["end"]):
            best = s
    per_share = unit != "USD"
    return [{"end": p["end"], "filed": p["filed"],
             "value": sum(sign * v / (later_splits(splits, filed) if per_share else 1) for v, filed, sign in p["parts"])} for p in best]


def _latest_balance(facts, tags, asof=None):
    best = None
    for tag in tags:
        for r in _rows(facts, tag, "USD"):
            if "start" not in r and (best is None or (r["end"], r["filed"]) > (best["end"], best["filed"])):
                best = r
    return best["val"] if best and (asof is None or _near(best["end"], asof, 20)) else None


def _shares(facts, splits):
    """Average diluted shares in the newest quarter."""
    best = None
    for tag in SHARES:
        for r in _rows(facts, tag, "shares"):
            if "start" in r:
                rank = (r["end"], -(_d(r["end"]) - _d(r["start"])).days, r["filed"])
                if best is None or rank > best[0]:
                    best = (rank, r["val"] * later_splits(splits, r["filed"]))
    return best[1] if best else None


def _debt(facts, asof):
    long, current = _latest_balance(facts, LONG_DEBT, asof), _latest_balance(facts, CURRENT_DEBT, asof)
    total = (long or 0) + (current or 0) if long is not None else _latest_balance(facts, ["LongTermDebt"], asof)
    short = _latest_balance(facts, SHORT_DEBT, asof)
    return None if total is None and short is None else (total or 0) + (short or 0)


VALUES = [
    {"key": "pe", "label": "P/E", "unit": "x", "better": None, "formula": "Share price / diluted earnings per share, last four quarters"},
    {"key": "ps", "label": "Price to sales", "unit": "x", "better": None, "formula": "Market value / revenue, last four quarters"},
    {"key": "pb", "label": "Price to book", "unit": "x", "better": None, "formula": "Market value / shareholders' equity"},
    {"key": "ev_ebitda", "label": "EV to EBITDA", "unit": "x", "better": None, "bank": False,
     "formula": "(Market value + debt - cash) / (operating income + depreciation and amortization), last four quarters"},
    {"key": "fcf_yield", "label": "Free cash flow yield", "unit": "pct", "better": None, "bank": False,
     "formula": "Free cash flow, last four quarters / market value"},
    {"key": "dividend_yield", "label": "Dividend yield", "unit": "pct", "better": None, "formula": "Dividends paid in the last 12 months / share price"},
]


def value(facts: dict, rows: list[dict]) -> dict:
    """Valuation ratios at the newest price."""
    splits, price, today = splits_of(rows), rows[-1]["c"], rows[-1]["d"]

    def last(tags, unit="USD"):
        s = ttm(facts, tags, unit, splits)
        # older than about seven months means a filing is missing
        return s[-1] if s and (_d(today) - _d(s[-1]["end"])).days < 215 else None

    eps, ni, rev = last(EPS, "USD/shares"), last(FLOW["net_income"]), last(FLOW["revenue"])
    cfo, capex, op, da = last(FLOW["cfo"]), last(FLOW["capex"]), last(FLOW["operating_income"]), last(DA)
    shares = _shares(facts, splits)
    # Per-share figures that don't tie to profit usually mean several share classes
    if eps and ni and shares and ni["value"] > 0 and not 0.65 < eps["value"] * shares / ni["value"] < 1.5:
        eps = shares = None
    out = {m["key"]: None for m in VALUES}
    asof = max((x["end"] for x in (eps, ni, rev) if x), default=None)
    info = {"price": price, "date": today, "eps": eps["value"] if eps else None, "asof": asof, "cap": None, "loss": bool(eps and eps["value"] <= 0)}
    if eps and eps["value"] > 0:
        out["pe"] = price / eps["value"]
    if shares and asof:
        cap = info["cap"] = price * shares
        equity = _latest_balance(facts, ["StockholdersEquity"], asof)
        if rev and rev["value"] > 0:
            out["ps"] = cap / rev["value"]
        if equity and equity > 0:
            out["pb"] = cap / equity
        if cfo and capex and cfo["end"] == capex["end"]:
            out["fcf_yield"] = (cfo["value"] - capex["value"]) / cap
        cash = _latest_balance(facts, CASH, asof)
        if op and da and cash is not None and op["end"] == da["end"] and op["value"] + da["value"] > 0:
            net = (_debt(facts, asof) or 0) - cash - (_latest_balance(facts, SHORT_INVESTMENTS, asof) or 0)
            out["ev_ebitda"] = (cap + net) / (op["value"] + da["value"])
            if out["ev_ebitda"] <= 0:
                out["ev_ebitda"] = None
    year_ago = (_d(today) - timedelta(days=365)).isoformat()
    paid = sum(r["v"] / later_splits(splits, r["d"]) for r in rows if r["d"] > year_ago)
    out["dividend_yield"] = paid / price
    return {**info, "ratios": out}


# ---------- history ----------

def _change(rows, days):
    start = (_d(rows[-1]["d"]) - timedelta(days=days)).isoformat()
    if rows[0]["d"] > (_d(start) + timedelta(days=7)).isoformat():
        return None
    i = max(0, bisect_right([r["d"] for r in rows], start) - 1)
    return rows[-1]["a"] / rows[i]["a"] - 1


def history(facts: dict, rows: list[dict], market: list[dict] | None, results: list[str]) -> dict:
    splits = splits_of(rows)
    days = [r["d"] for r in rows]
    close = [r["c"] / later_splits(splits, r["d"]) for r in rows]
    eps = sorted(ttm(facts, EPS, "USD/shares", splits), key=lambda p: p["filed"])
    filed = [p["filed"] for p in eps]
    pe = []
    for d, c in zip(days, close):
        i = bisect_right(filed, d) - 1  # only what investors could know that day
        e = max(eps[:i + 1], key=lambda p: p["end"]) if i >= 0 else None
        pe.append(round(c / e["value"], 2) if e and e["value"] > 0 and (_d(d) - _d(e["end"])).days < 215 else None)

    by_day = {r["d"]: r["a"] for r in market or []}
    against = []
    for r in rows:
        against.append(by_day.get(r["d"], against[-1] if against else None))
    known = [p for p in pe if p is not None]
    moves = []
    for day in sorted(set(results), reverse=True):
        i, j = bisect_left(days, day) - 1, bisect_right(days, day)
        if i < 0 or j >= len(days):
            continue
        move = rows[j]["a"] / rows[i]["a"] - 1
        m = against[j] / against[i] - 1 if against[i] and against[j] else None
        moves.append({"date": day, "move": move, "market": m})
    year = rows[max(0, bisect_left(days, (_d(days[-1]) - timedelta(days=365)).isoformat())):]
    top = max(range(len(close)), key=close.__getitem__)
    return {
        "days": days, "close": [round(c, 2) for c in close], "adj": [r["a"] for r in rows], "pe": pe, "market": against if market else None,
        "results": [m["date"] for m in moves], "moves": moves[:12],
        "pe_median": median(known) if len(known) > 250 else None,
        "pe_low": min(known, default=None), "pe_high": max(known, default=None),
        "low": min(r["c"] / later_splits(splits, r["d"]) for r in year), "high": max(r["c"] / later_splits(splits, r["d"]) for r in year),
        "peak": {"date": days[top], "fall": close[-1] / close[top] - 1},
        "returns": [{"label": label, "stock": _change(rows, n), "market": _change(market, n) if market else None}
                    for label, n in (("1 month", 30), ("6 months", 182), ("1 year", 365), ("3 years", 1095), ("5 years", 1825))],
    }


def spread(points: list[dict], key: str, mine) -> dict:
    vals = [p["ratios"][key] for p in points if p["ratios"][key] is not None]
    q = quantiles(vals, n=4, method="inclusive") if len(vals) >= 5 else None
    return {"count": len(vals), "median": median(vals) if vals else None, "low": q[0] if q else None, "high": q[2] if q else None,
            "above": sum(mine > v for v in vals) if q and mine is not None else None, "beats": None,
            "points": [{"ticker": p["ticker"], "value": p["ratios"][key]} for p in points if p["ratios"][key] is not None]}

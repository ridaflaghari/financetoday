"""Industry baskets and the peer comparison."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from statistics import median, quantiles

from .financials import Year
from .ratios import METRICS

MIN_PEERS = 5
START = 12          # companies in the automatic selection
MAX_GAP_DAYS = 183
FILE = Path(__file__).resolve().parent.parent / "data" / "baskets.json"


@lru_cache
def _baskets() -> dict:
    d = json.loads(FILE.read_text())
    members: list[list[int]] = [[] for _ in d["names"]]
    companies = {int(k): v for k, v in d["companies"].items()}
    for cik, (basket, tier, peers) in companies.items():
        members[basket].append(cik)
    # largest companies first
    for m in members:
        m.sort(key=lambda c: -companies[c][1])
    return {"names": d["names"], "companies": companies, "members": members}


def basket_names() -> list[dict]:
    b = _baskets()
    return sorted(({"id": i, "name": n, "count": len(b["members"][i])} for i, n in enumerate(b["names"])), key=lambda x: x["name"])


def basket_of(cik: int) -> dict | None:
    """The company's basket and its closest companies, best match first."""
    b = _baskets()
    row = b["companies"].get(cik)
    if not row:
        return None
    return {"id": row[0], "name": b["names"][row[0]], "count": len(b["members"][row[0]]), "peers": row[2]}


def members(basket: int, near: int | None = None) -> list[int]:
    """Everyone in a basket, nearest in size to `near` first when it is known."""
    b = _baskets()
    if not 0 <= basket < len(b["names"]):
        return []
    out = b["members"][basket]
    if near in b["companies"]:
        tier = b["companies"][near][1]
        out = sorted(out, key=lambda c: abs(b["companies"][c][1] - tier))
    return out


def match_year(years: list[Year], target: Year) -> int | None:
    """Index of the fiscal year that ends closest to the target's year end."""
    if not years:
        return None
    i = min(range(len(years)), key=lambda k: abs((years[k].end - target.end).days))
    return i if abs((years[i].end - target.end).days) <= MAX_GAP_DAYS else None


def compare(years: list[Year], ratios: list[dict], peers: list[dict]) -> dict:
    """peers: [{ticker, name, years, ratios}]. The company is never in its own benchmark."""
    out = {}
    for m in METRICS:
        now, before, points = [], [], []
        for p in peers:
            i = match_year(p["years"], years[-1])
            if i is None or p["ratios"][i][m.key] is None:
                continue
            value = p["ratios"][i][m.key]
            now.append(value)
            points.append({"ticker": p["ticker"], "value": value})
            if i and p["ratios"][i - 1][m.key] is not None:
                before.append((value, p["ratios"][i - 1][m.key]))

        history = []
        for y in years:
            vals = [p["ratios"][i][m.key] for p in peers
                    if (i := match_year(p["years"], y)) is not None and p["ratios"][i][m.key] is not None]
            history.append(median(vals) if len(vals) >= MIN_PEERS else None)

        mine = ratios[-1][m.key]
        row = {"count": len(now), "median": median(now) if now else None, "low": None, "high": None,
               "change": None, "beats": None, "above": None, "points": points, "history": history}
        if len(now) >= MIN_PEERS:
            q = quantiles(now, n=4, method="inclusive")
            row["low"], row["high"] = q[0], q[2]
            if mine is not None:
                row["above"] = sum(mine > v for v in now)
                if m.better:
                    row["beats"] = sum(mine > v if m.better == "high" else mine < v for v in now)
        if len(before) >= MIN_PEERS:
            # same companies in both years, so the change isn't caused by a changing list
            row["change"] = median(a for a, _ in before) - median(b for _, b in before)
        out[m.key] = row
    return out

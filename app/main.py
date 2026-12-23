from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import about, ai, market, notes, textdiff
from .concepts import LABELS
from .financials import NoAnnualData, build_years
from .insights import findings
from .peers import START, basket_names, basket_of, compare, match_year, members
from .ratios import compute, visible
from .sec import DEMO, ROOT, NotFound, SecClient, SecError, filing_url, save_setting, setting

sec = SecClient()
prices = market.Prices()
SHOWN = 6  # this year and the five before it


@asynccontextmanager
async def lifespan(_):
    yield
    await sec.close()
    await prices.close()


app = FastAPI(title="financetoday", lifespan=lifespan)


@app.middleware("http")
async def always_fresh(request, call_next):
    """Makes the browser check for a newer page, so an update shows straight away."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


TICKER = re.compile(r"^[A-Z0-9][A-Z0-9\-]{0,8}$")


def clean(ticker: str) -> str:
    t = ticker.strip().upper().replace(".", "-")
    if not TICKER.match(t):
        raise HTTPException(400, "That doesn't look like a ticker. Try something like LULU.")
    return t


def http_error(e: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(e, (NotFound, NoAnnualData)) else 502, str(e))


async def entry_for(ticker: str) -> dict:
    entry = (await sec.tickers()).get(ticker)
    if not entry:
        raise NotFound(f"{ticker} is not in the SEC's current ticker list." + (" Demo mode only includes LULU." if DEMO else ""))
    return entry


async def load(ticker: str) -> dict:
    entry = await entry_for(ticker)
    facts = await sec.facts(entry["cik"])
    years = build_years(facts)
    return {"ticker": ticker, "cik": entry["cik"], "name": facts.get("entityName") or entry["name"],
            "years": years, "ratios": compute(years)}


async def try_load(ticker: str) -> dict:
    try:
        return await load(ticker)
    except (SecError, NoAnnualData) as e:
        return {"ticker": ticker, "error": str(e)}


async def with_profile(ticker: str) -> tuple[dict, dict]:
    if DEMO:
        raise HTTPException(404, "This tab reads live filings, so it is off in demo mode.")
    try:
        entry = await entry_for(clean(ticker))
        return entry, await sec.profile(entry["cik"])
    except SecError as e:
        raise http_error(e)


@app.get("/api/search")
async def search(q: str = ""):
    """Finds companies by ticker or name."""
    q = q.strip().upper()
    if not q:
        return []
    try:
        names = await sec.tickers()
    except SecError as e:
        raise http_error(e)
    hits = []
    for i, (t, row) in enumerate(names.items()):
        name = row["name"].upper()
        rank = 0 if t == q else 1 if t.startswith(q) else 2 if name.startswith(q) else 3 if f" {q}" in name else None
        if rank is not None:
            hits.append((rank, i, {"ticker": t, "name": row["name"]}))
    seen, out = set(), []
    for _, _, h in sorted(hits, key=lambda x: x[:2]):
        if names[h["ticker"]]["cik"] not in seen:
            seen.add(names[h["ticker"]]["cik"])
            out.append(h)
        if len(out) == 8:
            break
    return out


@app.get("/api/company/{ticker}")
async def company(ticker: str):
    ticker = clean(ticker)
    try:
        c = await load(ticker)
    except (SecError, NoAnnualData) as e:
        raise http_error(e)
    try:
        profile = await sec.profile(c["cik"])
    except SecError:
        profile = {"docs": {}}
    basket = None if DEMO else basket_of(c["cik"])
    bank = bool(basket and basket["name"] == "Banks") or 6020 <= int(profile.get("sic") or 0) < 6100
    docs, years, ratios = profile["docs"], c["years"], c["ratios"]
    shown = range(max(0, len(years) - SHOWN), len(years))
    metrics = visible(ratios, bank)
    keys = {m.key for m in metrics}
    newest = years[-1].items.get("net_income") or years[-1].items.get("revenue")
    form = next((t["form"] for t in profile.get("annual", []) if newest and t["accn"] == newest.accn), "10-K")
    return {
        "ticker": ticker, "name": c["name"], "demo": DEMO, "ai": ai.enabled(), "prices": bool(setting("TIINGO_API_KEY")), "bank": bank, "currency": years[-1].currency,
        "industry": profile.get("sicDescription"), "summary": about.summary_for(c["cik"]),
        "field": {"id": basket["id"], "name": basket["name"], **about.industries()[basket["name"]]} if basket else None,
        "basket": {k: basket[k] for k in ("id", "name", "count")} if basket else None,
        "baskets": [] if DEMO else basket_names(),
        "filing": {"url": filing_url(c["cik"], newest.accn, docs), "filed": newest.filed, "form": form} if newest else None,
        "years": [{"label": years[i].label, "end": years[i].end.isoformat(), "days": years[i].days,
                   "items": {k: {"value": f.value, "tag": f.tag, "derived": f.derived,
                                 "url": filing_url(c["cik"], f.accn, docs)}
                             for k, f in years[i].items.items()}} for i in shown],
        "metrics": [{"key": m.key, "group": m.group, "label": m.label, "unit": m.unit, "better": m.better,
                     "formula": m.formula, "inputs": m.inputs, "note": m.note,
                     "values": [ratios[i][m.key] for i in shown]} for m in metrics],
        "labels": LABELS, "findings": [f for f in findings(years, ratios) if f["metric"] is None or f["metric"] in keys],
    }


@app.get("/api/about/{ticker}")
async def about_company(ticker: str):
    entry, profile = await with_profile(ticker)
    out = {"hq": profile.get("hq"), "exchange": profile.get("exchange"), "period": None, "about": [], "facts": [], "footprint": [], "mix": {}}
    tenk = next((t for t in profile["annual"] if t["form"].startswith("10-K")), None)
    if tenk:
        try:
            out.update((await sec.sections(entry["cik"], tenk))["about"], period=tenk["end"])
        except SecError as e:
            raise http_error(e)
    return out


@app.get("/api/industries")
def all_industries():
    info = about.industries()
    return [{**b, "sector": info[b["name"]]["sector"]} for b in basket_names()]


@app.get("/api/industry/{basket}")
async def industry(basket: int):
    b = next((x for x in basket_names() if x["id"] == basket), None)
    if not b:
        raise HTTPException(404, "There is no industry with that number.")
    try:
        names, listed = await sec.by_cik(), await sec.tickers()
    except SecError as e:
        raise http_error(e)
    rows = [{"ticker": names[k], "name": listed[names[k]]["name"]} for k in members(basket) if k in names]
    return {**b, **about.industries()[b["name"]], "companies": rows[:60], "listed": len(rows)}


@app.get("/api/peers/{ticker}")
async def peers(ticker: str, tickers: str | None = None, basket: int | None = None):
    """Industry comparison. Without `tickers`, picks the companies from the basket."""
    ticker = clean(ticker)
    try:
        c = await load(ticker)
        names = await sec.by_cik()
    except (SecError, NoAnnualData) as e:
        raise http_error(e)
    skipped: list[dict] = []
    if tickers is not None:
        wanted = [clean(t) for t in tickers.split(",") if t.strip()]
        wanted = [t for t in dict.fromkeys(wanted) if t != ticker][:40]
        found = await asyncio.gather(*(try_load(t) for t in wanted))
        good = [p for p in found if "error" not in p]
        skipped = [p for p in found if "error" in p]
    else:
        if DEMO:
            queue = [f"PEER{i}" for i in range(1, 10)]
        else:
            own = basket_of(c["cik"])
            ciks = members(basket, c["cik"]) if basket is not None and not (own and own["id"] == basket) else (own or {}).get("peers", [])
            queue = [names[k] for k in ciks if k in names and k != c["cik"]][:36]
        good = []
        # some basket members have no usable annual data, so keep going until there are enough
        while queue and len(good) < START:
            batch, queue = queue[:START - len(good) + 2], queue[START - len(good) + 2:]
            for p in await asyncio.gather(*(try_load(t) for t in batch)):
                if "error" not in p and len(good) < START and match_year(p["years"], c["years"][-1]) is not None:
                    good.append(p)
    result = await asyncio.to_thread(compare, c["years"], c["ratios"], good)
    for row in result.values():
        row["history"] = row["history"][-SHOWN:]
    return {"used": [{"ticker": p["ticker"], "name": p["name"]} for p in good], "skipped": skipped, "metrics": result}


async def stock_data(ticker: str) -> tuple[dict, dict, dict]:
    entry, profile = await with_profile(ticker)
    form = profile["annual"][0]["form"] if profile["annual"] else ""
    if form and not form.startswith("10-K"):
        raise HTTPException(404, "Foreign companies' US shares often stand for a different number of home shares, so a P/E here could be wrong. It is left out on purpose.")
    try:
        return entry, profile, await sec.facts(entry["cik"])
    except SecError as e:
        raise http_error(e)


@app.get("/api/stock/{ticker}")
async def stock(ticker: str):
    ticker = clean(ticker)
    entry, profile, facts = await stock_data(ticker)
    days = market.YEARS * 366 + 10
    try:
        rows = await prices.get(ticker, days)
    except market.MarketError as e:
        raise HTTPException(402 if isinstance(e, market.NoKey) else 502, str(e))
    try:
        spy = await prices.get(market.BENCHMARK, days)
    except market.MarketError:
        spy = None
    results = [e["filed"] for e in profile["events"] if "2.02" in e["items"]]
    return {"now": market.value(facts, rows), "values": market.VALUES,
            "history": await asyncio.to_thread(market.history, facts, rows, spy, results)}


@app.get("/api/stock-peers/{ticker}")
async def stock_peers(ticker: str, tickers: str = ""):
    """Valuation of up to eight peers. The free price plan limits requests per hour."""
    ticker = clean(ticker)
    _, _, facts = await stock_data(ticker)
    names = [clean(t) for t in tickers.split(",") if t.strip()][:8]
    note = None

    async def one(t):
        nonlocal note
        try:
            f = await sec.facts((await entry_for(t))["cik"])
            return {"ticker": t, **market.value(f, await prices.get(t, 380))}
        except market.MarketError as e:
            note = str(e) if "limit" in str(e) else note
        except SecError:
            pass
        return None
    try:
        mine = market.value(facts, await prices.get(ticker, market.YEARS * 366 + 10))
    except market.MarketError as e:
        raise HTTPException(402 if isinstance(e, market.NoKey) else 502, str(e))
    found = [p for p in await asyncio.gather(*(one(t) for t in names)) if p]
    return {"note": note, "used": [p["ticker"] for p in found],
            "metrics": {m["key"]: market.spread(found, m["key"], mine["ratios"][m["key"]]) for m in market.VALUES}}


@app.post("/api/price-key")
async def price_key(request: Request, key: str = Body(embed=True)):
    """Saves the user's price key in their settings file. Works only on the computer running the app."""
    origin = request.headers.get("origin", "")
    if (request.client and request.client.host not in ("127.0.0.1", "::1", "testclient")) or \
            (origin and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin)):
        raise HTTPException(403, "Keys can only be added on the computer running the app.")
    key = key.strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{16,80}", key):
        raise HTTPException(400, "That doesn't look like a Tiingo key. Copy the whole key, without spaces.")
    try:
        await prices.get(market.BENCHMARK, 30, key)
    except market.NoKey as e:
        raise HTTPException(400, str(e))
    except market.MarketError as e:
        raise HTTPException(502, str(e))
    save_setting("TIINGO_API_KEY", key)
    return {"ok": True}


@app.get("/api/wording/{ticker}")
async def wording(ticker: str):
    entry, profile = await with_profile(ticker)
    tenks = [t for t in profile["annual"] if t["form"].startswith("10-K")]
    if len(tenks) < 2:
        raise HTTPException(404, "This comparison needs two 10-K filings. Foreign companies file a different form, and new listings may have only one.")
    now, ly = tenks[:2]
    try:
        new, old = await asyncio.gather(sec.sections(entry["cik"], now), sec.sections(entry["cik"], ly))
    except SecError as e:
        raise http_error(e)
    urls = [filing_url(entry["cik"], t["accn"], {t["accn"]: t["doc"]}) for t in (now, ly)]
    result = await asyncio.to_thread(textdiff.compare_filings, new, old, *urls)
    return {"now": {"end": now["end"], "url": urls[0]}, "ly": {"end": ly["end"], "url": urls[1]}, **result}


async def latest_mdna(cik: int, profile: dict) -> tuple[list[dict], str | None, str | None]:
    tenk = next((t for t in profile["annual"] if t["form"].startswith("10-K")), None)
    if not tenk:
        return [], None, None
    text = await sec.sections(cik, tenk)
    return text["mdna"], filing_url(cik, tenk["accn"], {tenk["accn"]: tenk["doc"]}), tenk["end"]


async def latest_release(cik: int, profile: dict) -> dict:
    filing = next((e for e in profile["events"] if "2.02" in e["items"]), None)
    if not filing:
        return {"url": None, "guidance": [], "quotes": [], "date": None}
    try:
        return {**await sec.release(cik, filing), "date": filing["filed"]}
    except SecError:
        return {"url": None, "guidance": [], "quotes": [], "date": filing["filed"]}


@app.get("/api/management/{ticker}")
async def management(ticker: str):
    entry, profile = await with_profile(ticker)
    cik = entry["cik"]
    since = (date.today() - timedelta(days=730)).isoformat()
    wanted = [e for e in profile["events"] if e["filed"] >= since and any(notes.ITEMS.get(i, (0, False))[1] for i in e["items"])]
    # leadership filings first, so a busy filer's changes are never cut off
    wanted = sorted(wanted, key=lambda e: ("5.02" not in e["items"]))[:30]

    async def one(e):
        try:
            return await sec.events(cik, e)
        except SecError:
            return []
    try:
        (paras, url, end), release, *found = await asyncio.gather(
            latest_mdna(cik, profile), latest_release(cik, profile), *(one(e) for e in wanted))
    except SecError as e:
        raise http_error(e)
    events = sorted((x for group in found for x in group), key=lambda x: x["date"], reverse=True)
    return {
        "period": end, "domestic": bool(profile["events"]),
        "explanations": notes.explanations(paras, url) if url else [],
        "release": {"date": release["date"], "url": release["url"]}, "quotes": release["quotes"],
        "people": [e for e in events if e["code"] == "5.02" and e["kinds"] != ["Pay"]],
        "announcements": [e for e in events if e["code"] != "5.02"][:20],
    }


@app.get("/api/outlook/{ticker}")
async def outlook(ticker: str):
    entry, profile = await with_profile(ticker)
    try:
        (paras, url, end), release = await asyncio.gather(latest_mdna(entry["cik"], profile), latest_release(entry["cik"], profile))
    except SecError as e:
        raise http_error(e)
    return {"period": end, "release": {"date": release["date"], "url": release["url"]}, "guidance": release["guidance"],
            "statements": notes.looking_ahead(paras, url) if url else []}


@app.post("/api/summary/{part}/{ticker}")
async def summary(part: str, ticker: str):
    if part not in ai.ASK:
        raise HTTPException(404, "Unknown summary.")
    if not ai.enabled():
        raise HTTPException(400, "Written summaries need an AI key. The README explains how to add one.")
    d = await (management if part == "management" else outlook)(ticker)
    groups = d["explanations"] if part == "management" else d["statements"]
    passages = [p for g in groups for p in g["points"]]
    passages += (d["quotes"] + d["people"][:6] + d["announcements"][:8]) if part == "management" else d["guidance"]
    if not passages:
        raise HTTPException(404, "There is no text to summarise for this company.")
    try:
        return {"points": await ai.summarise(part, clean(ticker), passages)}
    except ai.AiError as e:
        raise HTTPException(502, str(e))


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

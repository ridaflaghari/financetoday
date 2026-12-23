"""SEC EDGAR client: free, no key, but it asks for a contact and limits request speed."""
from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import os
import re
import time
from pathlib import Path

import httpx

from . import notes, textdiff
from .concepts import ALL_TAGS
from .financials import TAXONOMIES

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
SETTINGS = Path.home() / ".10k-lens" / "settings.env"  # outside the app folder, so updates keep it
DEMO = os.getenv("DEMO") == "1"
DAY = 86400
TAGS_ID = hashlib.sha1(",".join(sorted(ALL_TAGS)).encode()).hexdigest()[:8]  # new tags refresh old cache files
GAP = 0.13  # seconds between requests, under the SEC's 10 per second


def setting(name: str) -> str:
    """A setting from the environment, the user's settings file, or a .env file in this folder."""
    value = os.getenv(name, "")
    for path in (SETTINGS, ROOT / ".env"):
        if not value and path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if line.startswith(name + "="):
                    value = line.split("=", 1)[1].strip().strip('"')
    return value


def save_setting(name: str, value: str) -> None:
    lines = SETTINGS.read_text(encoding="utf-8-sig").splitlines() if SETTINGS.exists() else []
    lines = [x for x in lines if not x.startswith(name + "=")] + [f"{name}={value}"]
    SETTINGS.parent.mkdir(exist_ok=True)
    SETTINGS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    SETTINGS.chmod(0o600)


def contact() -> str:
    """Name and email for the SEC."""
    return setting("SEC_USER_AGENT")


class SecError(Exception):
    pass


class NotFound(SecError):
    pass


class SecClient:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._last = 0.0
        self._names: tuple[float, dict] | None = None
        self._http: httpx.AsyncClient | None = None
        self._locks: dict[str, asyncio.Lock] = {}

    async def close(self):
        if self._http:
            await self._http.aclose()

    async def _get(self, url: str, text: bool = False):
        agent = contact()
        if "@" not in agent:
            raise SecError("Your name and email are not set yet. Run start.bat (or python start.py) and it will ask for them. The SEC asks every tool to identify itself.")
        if self._http is None:
            self._http = httpx.AsyncClient(headers={"User-Agent": agent}, timeout=60)
        for attempt in range(3):
            async with self._lock:
                wait = GAP - (time.monotonic() - self._last)
                if wait > 0:
                    await asyncio.sleep(wait)
                self._last = time.monotonic()
            try:
                res = await self._http.get(url)
            except httpx.HTTPError as e:
                if attempt == 2:
                    raise SecError("Could not reach the SEC. Check your connection and try again.") from e
                await asyncio.sleep(1 + attempt)
                continue
            if res.status_code == 404:
                raise NotFound("The SEC has no data at this address.")
            if res.status_code in (429, 500, 502, 503) and attempt < 2:
                await asyncio.sleep(2 + attempt * 2)
                continue
            if res.status_code == 403:
                raise SecError("The SEC refused the request. Check SEC_USER_AGENT, or wait 10 minutes if you sent many requests.")
            if res.status_code != 200:
                raise SecError(f"The SEC returned an error ({res.status_code}). Try again shortly.")
            return res.text if text else res.json()
        raise SecError("The SEC is busy. Try again shortly.")

    async def _cached(self, name: str, url: str, trim, max_age=DAY) -> dict:
        if DEMO:
            path = ROOT / "demo" / "data" / f"{name}.json"
            if not path.exists():
                raise NotFound("Demo mode only includes LULU.")
            return json.loads(path.read_text())
        path = CACHE / (f"{name}-{TAGS_ID}.json" if name.startswith("facts") else f"{name}.json")
        if path.exists() and time.time() - path.stat().st_mtime < max_age:
            return json.loads(path.read_text())
        data = trim(await self._get(url))
        CACHE.mkdir(exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(path)
        return data

    async def tickers(self) -> dict[str, dict]:
        if self._names is None or time.time() - self._names[0] > DAY:
            self._names = (time.time(), await self._tickers())
        return self._names[1]

    async def by_cik(self) -> dict[int, str]:
        """The main ticker for each company. The SEC lists it first."""
        out: dict[int, str] = {}
        for t, row in (await self.tickers()).items():
            out.setdefault(row["cik"], t)
        return out

    async def _tickers(self) -> dict[str, dict]:
        return await self._cached("tickers", "https://www.sec.gov/files/company_tickers.json",
                                  lambda d: {r["ticker"]: {"cik": r["cik_str"], "name": r["title"]} for r in d.values()})

    async def facts(self, cik: int) -> dict:
        def trim(d):  # full files run to several MB; keep only the tags used
            return {"entityName": d.get("entityName"),
                    "facts": {x: {t: body for t, body in d.get("facts", {}).get(x, {}).items() if t in ALL_TAGS}
                              for x in TAXONOMIES if x in d.get("facts", {})}}
        return await self._cached(f"facts-{cik}", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", trim)

    async def similar_tags(self, cik: int, words: tuple[str, ...], end: str) -> list[tuple[str, float]]:
        """Tags a company used for one year end whose name contains any of `words`."""
        raw = await self._get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
        out = []
        for taxonomy, tags in raw.get("facts", {}).items():
            for tag, body in tags.items():
                if any(w in tag for w in words):
                    vals = [r["val"] for r in body.get("units", {}).get("USD", [])
                            if r["end"] == end and r.get("form", "").startswith("10-K")]
                    if vals:
                        out.append((f"{taxonomy}:{tag}", max(vals, key=abs)))
        return sorted(out)

    async def _text(self, name: str, url: str, read) -> dict | list:
        """Reads a filing document. Filings never change, so this cache never expires."""
        path = CACHE / f"{name}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        html = await self._get(url, text=True)
        data = await asyncio.to_thread(read, html)
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return data

    async def sections(self, cik: int, tenk: dict) -> dict:
        """Risk Factors, MD&A and the company profile from one 10-K."""
        from . import about  # imported here because about.py also reads sections
        url = filing_url(cik, tenk["accn"], {tenk["accn"]: tenk["doc"]})

        def read(html):
            data = textdiff.extract_sections(html)
            try:
                data["about"] = about.read(html, url)
            except (ValueError, KeyError, IndexError):  # an odd layout must not cost the other sections
                data["about"] = {"about": [], "facts": [], "footprint": [], "mix": {}}
            return data
        async with self._locks.setdefault(tenk["accn"], asyncio.Lock()):  # two tabs may ask at once
            return await self._text(f"text{textdiff.VERSION}-{tenk['accn']}", url, read)

    async def events(self, cik: int, filing: dict) -> list[dict]:
        url = filing_url(cik, filing["accn"], {filing["accn"]: filing["doc"]})
        return await self._text(f"event{notes.VERSION}-{filing['accn']}", url, functools.partial(notes.read_event, filing, url=url))

    async def release(self, cik: int, filing: dict) -> dict:
        """Guidance and quotes from the earnings release attached to an 8-K."""
        folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{filing['accn'].replace('-', '')}"
        listing = await self._get(f"{folder}/index.json")
        names = [i["name"] for i in listing.get("directory", {}).get("item", []) if re.search(r"\.html?$", i["name"], re.I)]
        names = [n for n in names if n != filing["doc"] and not re.search(r"index|^R\d+\.htm", n, re.I)]
        first = [n for n in names if re.search(r"(?:ex|exhibit)[-_.a-z]*99[-_.x]*0?1?(?!\d)", n, re.I)] or \
                [n for n in names if re.search(r"ex.*99|press|release|earn", n, re.I)] or names
        if not first:
            return {"url": None, "guidance": [], "quotes": []}
        url = f"{folder}/{first[0]}"
        return await self._text(f"release{notes.VERSION}-{filing['accn']}", url,
                                lambda html: {"url": url, "guidance": notes.guidance(html, url), "quotes": notes.quotes(html, url)})

    @staticmethod
    def _place(d: dict) -> str | None:
        a = (d.get("addresses") or {}).get("business") or {}
        city, area = a.get("city"), a.get("stateOrCountryDescription") or a.get("stateOrCountry")
        return ", ".join(x for x in (city.title() if city else None, area if area and len(area) <= 3 else (area or "").title()) if x) or None

    async def profile(self, cik: int) -> dict:
        """Company details and its recent annual reports and announcements."""
        name = f"profile-{cik}" if DEMO else f"profile4-{cik}"
        path = CACHE / f"{name}.json"
        if DEMO or (path.exists() and time.time() - path.stat().st_mtime < DAY):
            return await self._cached(name, "", None)
        d = await self._get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        keys = ("accessionNumber", "form", "primaryDocument", "filingDate", "reportDate", "items")
        annual, events, docs = [], [], {}

        def collect(block):
            for a, form, doc, filed, end, items in zip(*(block.get(k, []) for k in keys)):
                row = {"accn": a, "doc": doc, "filed": filed, "end": end}
                if form in ("10-K", "10-KT", "20-F", "40-F") and doc:
                    annual.append({**row, "form": form})
                    docs[a] = doc
                elif form == "8-K" and doc:
                    events.append({**row, "items": [i.strip() for i in items.split(",") if i.strip()]})

        collect(d.get("filings", {}).get("recent", {}))
        # Large banks file thousands of forms a year, so the 10-Ks can sit in older pages
        for page in d.get("filings", {}).get("files", [])[:8]:
            if len(annual) >= 2:
                break
            collect(await self._get(f"https://data.sec.gov/submissions/{page['name']}"))
        annual.sort(key=lambda t: t["filed"], reverse=True)
        events.sort(key=lambda t: t["filed"], reverse=True)
        out = {"name": d.get("name"), "sic": d.get("sic"), "sicDescription": d.get("sicDescription"), "docs": docs,
               "hq": self._place(d), "exchange": next((x for x in d.get("exchanges") or [] if x), None),
               "annual": annual[:3], "events": events[:80]}
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(out), encoding="utf-8")
        return out


def filing_url(cik: int, accn: str | None, docs: dict) -> str | None:
    if not accn:
        return None
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}"
    return f"{base}/{docs[accn]}" if docs.get(accn) else f"{base}/{accn}-index.htm"

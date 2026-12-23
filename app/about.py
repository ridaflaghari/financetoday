"""The company profile: what it does, how big its footprint is, where sales come from.

Text comes from Item 1 (Business) and Item 2 (Properties) of the 10-K. The sales
split comes from the tags inside the filing, which are not in the SEC's data feed.
"""
from __future__ import annotations

import gzip
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .notes import _clip, sentences
from .textdiff import _is_item, _link, _span, to_blocks

DATA = Path(__file__).resolve().parent.parent / "data"


# ---------- sales by region, product and segment ----------

REVENUE = re.compile(r"us-gaap:(?:Revenues|RevenueFromContractWithCustomer(?:Ex|In)cludingAssessedTax|SalesRevenueNet|RevenuesNetOfInterestExpense)$")
AXES = {"StatementGeographicalAxis": "region", "ProductOrServiceAxis": "product", "StatementBusinessSegmentsAxis": "segment"}
COUNTRY = {"US": "United States", "CN": "China", "GB": "United Kingdom", "JP": "Japan", "DE": "Germany", "CA": "Canada", "FR": "France", "IN": "India",
           "MX": "Mexico", "KR": "South Korea", "TW": "Taiwan", "BR": "Brazil", "AU": "Australia", "IT": "Italy", "ES": "Spain", "CH": "Switzerland",
           "NL": "Netherlands", "IE": "Ireland", "SG": "Singapore", "HK": "Hong Kong", "IL": "Israel", "SE": "Sweden", "RU": "Russia", "BE": "Belgium",
           "PR": "Puerto Rico", "AR": "Argentina", "CL": "Chile", "CO": "Colombia", "PE": "Peru", "TR": "Turkey", "MY": "Malaysia", "TH": "Thailand",
           "VN": "Vietnam", "ID": "Indonesia", "PH": "Philippines", "SA": "Saudi Arabia", "AE": "United Arab Emirates", "ZA": "South Africa",
           "NO": "Norway", "DK": "Denmark", "PL": "Poland", "NZ": "New Zealand", "AT": "Austria", "BM": "Bermuda", "LU": "Luxembourg"}
NAMES = {"NonUs": "Outside the United States", "EMEA": "Europe, Middle East and Africa", "ProductAndServiceOther": "Other", "AllOtherSegments": "Other",
         "ServiceOther": "Services and other", "ProductOther": "Other products", "Product": "Products", "Service": "Services", "Corporate": "Corporate"}
SKIP = re.compile(r"eliminat|reconcil|intersegment|aggregationbefore|reportablesegment\b", re.I)


def _name(member: str) -> str:
    prefix, _, m = member.partition(":")
    if prefix == "country":
        return COUNTRY.get(m, m)
    m = re.sub(r"(?:Reportable|Operating)?(?:Segments?)?Member$", "", m)
    if m in NAMES:
        return NAMES[m]
    m = m.replace("A.Pacific", "AsiaPacific").replace("ThreeSixFive", "365").replace("LinkedIn", "Linkedin").replace("USCanada", "USAndCanada")
    m = re.sub(r"\.", "", m)
    m = re.sub(r"([a-z\d])([A-Z])|([A-Z])([A-Z][a-z])", lambda x: f"{x.group(1) or x.group(3)} {x.group(2) or x.group(4)}", m)
    m = re.sub(r"\b(And|Of|The|For|To|In)\b", lambda x: x.group(0).lower(), m)
    m = re.sub(r"(?<=[a-z])and (?=[A-Z])", " and ", m)
    # brand spellings that camel case breaks
    return re.sub(r"\bi (Phone|Pad|Mac)\b", r"i\1", re.sub(r"\bI (Phone|Pad)\b", r"i\1", re.sub(r"\bYou Tube\b", "YouTube", m.replace("Linkedin", "LinkedIn")))).strip() or member


def _facts(html: str):
    ctx = {}
    for m in re.finditer(r"<(?:xbrli:)?context\b[^>]*?\bid=\"([^\"]+)\"[^>]*>(.*?)</(?:xbrli:)?context>", html, re.S | re.I):
        body = m.group(2)
        start, end = (re.search(rf"{k}>\s*([\d-]+)", body, re.I) for k in ("startDate", "endDate"))
        if start and end:
            dims = re.findall(r"explicitMember[^>]*dimension=\"([^\"]+)\"[^>]*>\s*([^<\s]+)", body, re.I)
            ctx[m.group(1)] = (start.group(1), end.group(1), tuple(sorted((d.split(":")[-1], v) for d, v in dims)))
    out = {}
    for m in re.finditer(r"<ix:nonFraction\b([^>]*)>(.*?)</ix:nonFraction>", html, re.S | re.I):
        attr = dict(re.findall(r"([\w:]+)=\"([^\"]*)\"", m.group(1)))
        if REVENUE.match(attr.get("name", "")) and attr.get("contextRef") in ctx:
            digits = re.sub(r"<[^>]+>|[^\d.]", "", m.group(2))
            if digits and digits != ".":
                value = float(digits) * 10 ** int(attr.get("scale") or 0) * (-1 if attr.get("sign") == "-" else 1)
                out[ctx[attr["contextRef"]]] = value
    return out


def _split(parts: dict[str, float], total: float) -> tuple[list[str], float] | None:
    """The members that together make up total sales.

    Filings mix levels, such as Americas and United States, so adding everything
    counts some sales twice. This finds the largest set that adds up to the total.
    """
    items = sorted(((k, v) for k, v in parts.items() if v > 0 and not SKIP.search(k)), key=lambda x: -x[1])[:15]
    if len(items) < 2:
        return None
    best = None
    for mask in range(3, 1 << len(items)):
        if mask & (mask - 1) == 0:
            continue
        s = sum(items[i][1] for i in range(len(items)) if mask >> i & 1)
        err = abs(s / total - 1)
        # A near miss counts only when no member is left out. Otherwise two unrelated
        # members can add up to the total by chance.
        if err <= 0.003 or (err <= 0.03 and mask == (1 << len(items)) - 1):
            rank = (err <= 0.003, mask.bit_count(), -err)
            if best is None or rank > best[0]:
                best = (rank, [items[i][0] for i in range(len(items)) if mask >> i & 1], s)
    return (best[1], best[2]) if best else None


def sales_mix(html: str) -> dict:
    from datetime import date
    facts = {k: v for k, v in _facts(html).items() if 340 <= (date.fromisoformat(k[1]) - date.fromisoformat(k[0])).days <= 385}
    totals = {(s, e): v for (s, e, d), v in facts.items() if not d}
    if not totals:
        return {}
    now = max(totals, key=lambda p: p[1])
    ly = next((p for p in sorted(totals, key=lambda p: p[1], reverse=True) if 350 <= (date.fromisoformat(now[1]) - date.fromisoformat(p[1])).days <= 380), None)
    out = {}
    for axis, kind in AXES.items():
        groups: dict[tuple, dict] = defaultdict(dict)
        for (s, e, dims), v in facts.items():
            own = [m for a, m in dims if a == axis]
            rest = tuple(d for d in dims if d[0] != axis)
            if (s, e) == now and own and len(rest) <= 1 and not any(SKIP.search(m) for _, m in rest):
                groups[rest][own[0]] = v
        best = None
        for rest, parts in groups.items():
            found = _split(parts, totals[now])
            if found and (best is None or len(found[0]) > len(best[1])):
                best = (rest, found[0], found[1], parts)
        if best:
            rest, names, base, parts = best
            rows = []
            for m in names:
                before = facts.get((*ly, tuple(sorted((*rest, (axis, m)))))) if ly else None
                label = "Rest of the world" if m == "us-gaap:NonUsMember" and len(names) > 2 else _name(m)
                rows.append({"name": label, "value": parts[m], "share": parts[m] / base, "change": parts[m] / before - 1 if before and before > 0 else None})
            out[kind] = sorted(rows, key=lambda r: -r["value"])
        elif kind == "region":
            us = groups.get((), {}).get("country:US")
            if us and us < totals[now]:
                before, was = (facts.get((*ly, ((axis, "country:US"),))), totals[ly]) if ly else (None, None)
                other = totals[now] - us
                out[kind] = [{"name": "United States", "value": us, "share": us / totals[now], "change": us / before - 1 if before else None},
                             {"name": "Outside the United States", "value": other, "share": other / totals[now],
                              "change": other / (was - before) - 1 if before and was > before else None}]
                out[kind].sort(key=lambda r: -r["value"])
    # a segment split that repeats the product split adds nothing
    if out.get("segment") and out.get("product") and [round(r["value"]) for r in out["segment"]] == [round(r["value"]) for r in out["product"]]:
        out.pop("segment")
    return {**out, "end": now[1]}


# ---------- summary and footprint ----------

WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
N = r"(\d{1,3}(?:,\d{3})+|\d+|" + "|".join(list(WORDS)[2:]) + r")"
ABOUT = re.compile(r"\b(?:is|are) (?:an?|the|one of|engaged|primarily|principally|among)\b|\b(?:designs?|develops?|operates?|provides?|offers?|manufactures?|sells?|markets?|owns?)\b", re.I)
NOT_ABOUT = re.compile(r"\b(?:refers? to|unless|terms? \"|incorporated by reference|forward-looking|fiscal year (?:ends?|ended)|website|annual report|securities and exchange|trademark|item \d|52|53-week|"
                       r"headquarter\w*|principal executive offices|was (?:incorporated|founded|organized|formed)|table of contents|dollar amounts|risk factors|actual results|for example)\b", re.I)
PLACES = r"stores|restaurants|branches|hotels|warehouses|clubs|clinics|hospitals|dealerships|dealers|theat(?:er|re)s|cafes|coffeehouses|centers|shops|locations|fitness centers|communities|apartment communities|properties|manufacturing (?:facilities|plants|sites)|plants|distribution (?:centers|facilities)|showrooms|salons|banking centers|data centers|terminals|refineries"
FACTS = [
    ("Locations", re.compile(rf"\b(?:operated?|had|have|has|owned?|own|leased?|total(?:ing|ed)?|of|with|through|approximately|over|than|includ\w+|were)\s+(?:a total of |approximately |more than |over |nearly |about |our )*{N}\s+((?:[\w\-]+[ ,]+){{0,4}}?(?:{PLACES}))\b", re.I)),
    ("Countries", re.compile(rf"\b(?:in|across|to|throughout|serv\w+|with\w*)\s+(?:approximately |more than |over |nearly |about |around |up to )*{N}\s+((?:\w+ ){{0,2}}?(?:countries(?: and territories)?|markets worldwide|international markets))\b", re.I)),
    ("Employees", re.compile(rf"(?:\b(?:approximately|had|have|employ\w*|about|over|than|nearly|of|totaled)\s+){N}(?: thousand)?\s+((?:[\w\-,]+ ){{0,6}}?(?:employees|associates|team members|teammates|partners|people|colleagues|persons))\b", re.I)),
]
FOUNDED = re.compile(r"\b(?:founded|established|incorporated|organized|formed|began|opened (?:our|its) first)\b[^.]{0,80}?\b(1[789]\d\d|20[012]\d)\b", re.I)
FOOTPRINT = re.compile(r"\b(?:is|are|was|were|as)\s(?:also )?(?:the |a |an |one of |among )[^.;]{0,60}\b(?:largest|leading|leader|number one|no\. 1)\b"
                       r"|\bmarket share of\b|\b\d+(?:\.\d+)?% (?:share )?of the [\w. ]{0,40}market\b|\b(?:number one|#1|no\. 1)\b", re.I)
SELF = re.compile(r"\b(?:we|our company|the company|the firm|our (?:brands?|bank|business\w*|network|stores?)|inc\.|corporation|[A-Z][\w&]+ (?:is|are|was))\b")
CUSTOMER = re.compile(r"\b(?:customers?|walmart|amazon|distributors?|mckesson)\b[^.]{0,120}?\b(?:accounted for|represented|comprised)\b[^.]{0,60}?\b\d+(?:\.\d+)?%", re.I)


def _number(t):
    return WORDS.get(t.lower()) if t.lower() in WORDS else int(t.replace(",", ""))


def business(blocks: list[dict]) -> tuple[list[dict], list[dict]]:
    """Paragraphs of Item 1 and Item 2."""
    item1, w1 = _span(blocks, lambda i: _is_item(blocks, i, "1") or _is_item(blocks, i, r"1\s*(?:and|&)\s*2"), lambda i: _is_item(blocks, i, "1a"))
    item2, w2 = _span(blocks, lambda i: _is_item(blocks, i, "2"), lambda i: _is_item(blocks, i, "3"))
    return (blocks[item1[0]:item1[1]] if item1 and w1 > 200 else []), (blocks[item2[0]:item2[1]] if item2 and w2 > 20 else [])


def profile(html: str, url: str) -> dict:
    one, two = business(to_blocks(html))
    lines = [(s, b) for b in one + two if len(b["t"].split()) >= 5 for s in sentences(b["t"])]
    prose = [s for s, b in lines if not b["h"] and not b["row"]]

    # the description: the first stretch of sentences that says what the company does
    about: list[str] = []
    for s in prose[:70]:
        n = len(s.split())
        if about and len(" ".join(about).split()) > 75:
            break
        if 8 <= n <= 75 and not NOT_ABOUT.search(s) and (about or ABOUT.search(s)):
            about.append(s)
        elif about and len(about) >= 2:
            break
    out = {"about": [{"text": s, "url": _link(url, s)} for s in about[:4]], "facts": [], "footprint": []}

    for label, rx in FACTS:
        found = []
        for i, s in enumerate(prose):
            for m in rx.finditer(s):
                v, what_raw = _number(m.group(1)), m.group(2)
                if not v or (label == "Locations" and (v < 5 or 1900 < v < 2040 and "," not in m.group(1))) or (label == "Employees" and (v < 20 or re.match(r"of\b", what_raw, re.I))) or (label == "Countries" and v > 260):
                    continue
                what = re.sub(r"\s+", " ", m.group(2)).strip(" ,")
                if re.match(r"and \d", what):  # "69,700 and 79,100 employees" gives two years
                    what = what.split()[-1]
                bonus = 1.5 if re.search(r"\b(?:total|worldwide|globally|we (?:operated|had|employed|have))\b", s, re.I) else 1
                found.append((v * bonus, -i, v, what, s))
        if found:
            _, _, v, what, s = max(found)
            out["facts"].append({"label": label, "value": f"{v:,}", "what": what.lower(), "text": _clip(s, 45), "url": _link(url, s)})
    for s in prose[:260]:
        m = FOUNDED.search(s)
        if m and not re.search(r"acquired|plan\b|program", s, re.I):
            out["facts"].append({"label": "Founded", "value": m.group(1), "what": re.search(r"founded|established|incorporated|organized|formed|began|opened", m.group(0), re.I).group(0).lower(),
                                 "text": _clip(s, 45), "url": _link(url, s)})
            break
    seen = set(about[:4])
    for rx, cap in ((FOOTPRINT, 3), (CUSTOMER, 2)):
        for s in prose:
            if cap and s not in seen and 8 <= len(s.split()) <= 55 and rx.search(s) and (rx is CUSTOMER or SELF.search(s)) and not re.search(r"factory|vendor|supplier accounted|strategy|to be (?:the|a)|component of|category of|portion of|compet\w+ (?:may|could|include)|could|may (?:not|be)|forward-looking|no (?:single |one |individual )?customer", s, re.I):
                seen.add(s)
                cap -= 1
                out["footprint"].append({"text": s, "url": _link(url, s)})
    return out


def read(html: str, url: str) -> dict:
    return {**profile(html, url), "mix": sales_mix(html)}


# ---------- industry ----------

@lru_cache
def industries() -> dict:
    return json.loads((DATA / "industries.json").read_text(encoding="utf-8"))


@lru_cache
def _summaries() -> dict:
    with gzip.open(DATA / "summaries.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


def summary_for(cik: int) -> str | None:
    """A short description for companies whose filing can't be read, such as foreign filers."""
    return _summaries().get(str(cik))

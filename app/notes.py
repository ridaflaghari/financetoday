"""Finds what management says: explanations, leadership changes, announcements, outlook.

Everything here is selected from the filings word for word. Nothing is written
or guessed, so each item can link back to its source.
"""
from __future__ import annotations

import re

from .textdiff import _link, to_blocks

VERSION = 1

ITEMS = {
    "1.01": ("New major agreement", True), "1.02": ("Major agreement ended", True), "1.03": ("Bankruptcy", True),
    "1.05": ("Cybersecurity incident", True), "2.01": ("Acquisition or sale completed", True),
    "2.02": ("Results released", False), "2.03": ("New debt", True), "2.04": ("Debt due early", True),
    "2.05": ("Restructuring", True), "2.06": ("Impairment", True), "3.01": ("Listing notice", True),
    "4.01": ("Auditor change", True), "4.02": ("Past financials no longer reliable", True), "5.01": ("Change of control", True),
    "5.02": ("Leadership or pay", True), "5.03": ("Bylaws changed", False), "5.07": ("Shareholder vote", False),
    "7.01": ("Public announcement", True), "8.01": ("Other announcement", True),
}
SERIOUS = {"1.03", "1.05", "2.04", "2.06", "3.01", "4.01", "4.02"}

ABBR = re.compile(r"\b(U\.S|U\.K|Inc|Corp|Co|Ltd|No|Nos|vs|Mr|Mrs|Ms|Dr|Jr|Sr|St|approx|e\.g|i\.e|[A-Z])\.$")


def sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in re.finditer(r"[.!?][\"\u201d)]*\s+(?=[\"\u201cA-Z\u2022])", text):
        if ABBR.search(text[start:m.start() + 1]):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    out.append(text[start:].strip())
    return [s for s in out if s]


def _clip(text, words=70):
    w = text.split()
    return text if len(w) <= words else " ".join(w[:words]) + " \u2026"


BOILER = re.compile(r"forward-looking|safe harbor|actual results|no assurance|incorporated (?:herein )?by reference|private securities litigation|"
                    r"undertakes? no (?:duty|obligation)|such as .{0,40}(?:expect|anticipat)|words like|deemed .?filed|risks? and uncertaint|"
                    r"should be read (?:in conjunction|together)|pursuant to the requirements|shall not be|is attached|furnished as|non-gaap|conference call|webcast|capitalized terms", re.I)
# starts by pointing at a sentence the reader cannot see
DANGLING = re.compile(r"^(?:this|these|those|such|it|they|however|specifically|in addition to the above)\b", re.I)


def _first(areas: dict, text: str) -> str | None:
    """The subject mentioned earliest in the text."""
    hits = [(m.start(), k) for k, rx in areas.items() if (m := re.search(rx, text, re.I))]
    return min(hits)[1] if hits else None


# ---------- 8-K announcements ----------

LEAD = {
    "Departure": r"resign\w*|retir\w*|depart\w*|step(?:s|ped|ping)? down|terminat\w*|ceased? to|cease serving|not (?:to )?stand for re-?election|will leave|separat\w+",
    "Appointment": r"appoint\w*|elected|named (?!executive)|succeed\w*|will join|hired|promot\w*|assume\w* the role",
}
ROLE = re.compile(r"(?:interim |co-)*(?:(?:executive |senior )*vice president|president|chief [a-z]+(?: [a-z&]+){0,2} officer|ceo|cfo|coo|general counsel|"
                  r"principal (?:executive|financial|accounting) officer|(?:member|chair\w*) of the board|board of directors|director)s?", re.I)


def item_text(html: str) -> dict[str, list[str]]:
    """Paragraphs of an 8-K under each item number."""
    out: dict[str, list[str]] = {}
    current = None
    for b in to_blocks(html):
        m = re.match(r"item\s*(\d\.\d\d)\.?\s*(.*)", b["t"], re.I)
        if m:
            current = m.group(1)
            out.setdefault(current, [])
            rest = m.group(2)
            if len(rest.split()) > 25:  # heading and text in one paragraph
                out[current].append(rest)
            continue
        if re.match(r"signatures?\b", b["t"], re.I) and len(b["t"]) < 60:
            current = None
        if current and not b["h"] and len(b["t"].split()) >= 8:
            out[current].append(b["t"])
    return out


def read_event(filing: dict, html: str, url: str) -> list[dict]:
    """One entry per item worth showing in an 8-K."""
    text, out = item_text(html), []
    for code in filing["items"]:
        label, wanted = ITEMS.get(code, (None, False))
        paras = text.get(code) or []
        if not wanted or not paras:
            continue
        sents = [s for p in paras for s in sentences(p) if len(s.split()) >= 6]
        good = [s for s in sents if not BOILER.search(s)] or sents
        event = {"date": filing["filed"], "code": code, "label": label, "serious": code in SERIOUS}
        if code == "5.02":
            kinds = [k for k, rx in LEAD.items() if re.search(rf"\b(?:{rx})\b", " ".join(good), re.I)]
            moves = [s for s in good if any(re.search(rf"\b(?:{rx})\b", s, re.I) for rx in LEAD.values()) and ROLE.search(s)]
            if moves:
                roles = []
                for s in moves:
                    for r in ROLE.findall(s):
                        r = re.sub(r"\s+", " ", r).strip()
                        r = r.upper() if len(r) == 3 else r[0].upper() + r[1:]
                        if r.lower() not in [x.lower() for x in roles]:
                            roles.append(r)
                roles = [r for r in roles if r.lower() != "board of directors"]
                officers = [r for r in roles if not r.lower().startswith("director")]
                roles = officers or roles
                good = moves
                event.update(kinds=kinds or ["Change"], roles=roles[:3])
            else:
                event.update(kinds=["Pay"], roles=[], label="Pay or award change")
        event["text"] = _clip(" ".join(good[:3 if code == "5.02" else 2]), 95)
        event["url"] = _link(url, good[0])
        out.append(event)
    return out


# ---------- MD&A: why the numbers moved ----------

CAUSE = re.compile(r"\b(?:due to|driven by|primarily|as a result of|resulted from|resulting from|because of|reflect(?:s|ed|ing)|attributable to|offset by|led by)\b", re.I)
MOVE = re.compile(r"\b(?:increas\w*|decreas\w*|declin\w*|grew|growth|rose|fell|higher|lower|improv\w*|expan(?:ded|sion)|contract(?:ed|ion)|up|down)\b", re.I)
FIGURE = re.compile(r"\d[\d,.]*\s?(?:%|percent|basis points|bps|million|billion)|[$\u20ac\u00a3]\s?\d", re.I)
THEMES = {
    "Sales": r"\b(?:net revenues?|net sales|revenues?|sales|comparable|traffic|volumes?|net interest income|subscri\w+)\b",
    "Margins and product costs": r"\b(?:gross margin|gross profit|cost of (?:goods|sales|revenue|products)|markdowns?|tariffs?|freight|pricing)\b",
    "Operating costs": r"\b(?:sg&a|selling, general|operating expenses?|administrative|marketing|advertising|research and development|headcount|compensation|noninterest expense)\b",
    "Cash, debt and stock": r"\b(?:cash (?:provided|used|flows?)|operating activities|inventor(?:y|ies)|capital expenditures?|debt|repurchas\w+|borrowings?|liquidity)\b",
    "Tax and interest": r"\b(?:tax rate|income tax\w*|interest (?:expense|income))\b",
}


def explanations(paras: list[dict], url: str, per_theme=4) -> list[dict]:
    """Sentences where management says why a number moved, grouped by subject."""
    found: dict[str, list] = {k: [] for k in THEMES}
    seen = set()
    for order, p in enumerate(paras):
        for s in sentences(p["t"]):
            n = len(s.split())
            if not 9 <= n <= 75 or not CAUSE.search(s) or not MOVE.search(s) or BOILER.search(s) or DANGLING.match(s):
                continue
            key = re.sub(r"\W+", "", s.lower())[:80]
            if key in seen:
                continue
            seen.add(key)
            # the subject is usually named early in the sentence, or in the heading above it
            plain = re.sub(r"as a percent(?:age)? of (?:net |total )?(?:sales|revenues?),?", "", s, flags=re.I)
            theme = _first(THEMES, " ".join(plain.split()[:max(8, n // 3)])) or _first(THEMES, p["h"])
            if not theme:
                continue
            total = bool(re.match(r"(?:our |total |consolidated |the (?:increase|decrease) in (?:total )?)*(?:net revenue|net sales|gross (?:margin|profit)|revenue|sales|operating expenses|selling)", s, re.I))
            score = 2 * len(FIGURE.findall(s)[:2]) + 2 * total + (1 if n <= 45 else 0) - order / 400
            found[theme].append((score, order, s, p["h"]))
    out = []
    for theme, rows in found.items():
        best, openings = [], set()
        for r in sorted(rows, reverse=True):
            opening = " ".join(re.findall(r"[a-z]+", r[2].lower())[:4])  # segments often repeat one sentence
            if opening not in openings and len(best) < per_theme:
                openings.add(opening)
                best.append(r)
        best.sort(key=lambda r: r[1])
        if best:
            out.append({"theme": theme, "points": [{"text": s, "heading": h if len(h.split()) <= 14 else "", "url": _link(url, s)} for _, _, s, h in best]})
    return out


def quotes(html: str, url: str, limit=4) -> list[dict]:
    """What executives are quoted as saying in the earnings release."""
    out = []
    for b in to_blocks(html):
        t = b["t"]
        if not re.search(r"\b(?:said|stated|commented|added|continued|noted)\b", t) or not re.search(r"[\"\u201c]", t):
            continue
        parts = re.findall(r"[\"\u201c]([^\"\u201c\u201d]{40,})[\"\u201d]?", t)
        who = re.search(r"(?:said|stated|commented|added|continued|noted)\s+([A-Z][\w.\-' ]+?(?:,\s[^.\"\u201c]{3,90}?)?)[.,]?\s*(?:[\"\u201c]|$)", t) \
            or re.search(r"([A-Z][\w.\-']+(?: [A-Z][\w.\-']+){1,3},[^\"\u201c]{3,90}?),?\s(?:said|stated|commented|added|noted)", t)
        if parts:
            out.append({"text": _clip(" ".join(p.strip() for p in parts), 110), "who": who.group(1).strip(" ,.") if who else "",
                        "url": _link(url, parts[0])})
    return out[:limit]


# ---------- outlook ----------

AHEAD = re.compile(r"\b(?:we|company|management|corporation|firm|board)\b[^.;]{0,40}\b(?:(?:currently |now |continue to )?(?:expects?|anticipates?|plans?|intends?|targets?|projects?|forecasts?|estimates?))\b"
                   r"|\b(?:is|are) (?:expected|anticipated|projected|planned) to\b|\b(?:outlook|guidance)\b", re.I)
WHEN = re.compile(r"\b(?:fiscal (?:year )?20\d\d|(?:full[- ]year|for|in|by|during|through|the end of) (?:fiscal )?20\d\d|next (?:year|twelve months|12 months|fiscal|few years|several)|"
                  r"(?:first|second|third|fourth) (?:quarter|half)|coming (?:year|months|quarters)|remainder of|long[- ]term|near[- ]term)\b", re.I)
AREAS = {
    "Sales and demand": r"\b(?:revenues?|sales|demand|growth|traffic|volumes?|comparable|market share)\b",
    "Profit and costs": r"\b(?:margins?|earnings|profit\w*|eps|expenses?|costs?|tariffs?|inflation|savings|tax rate)\b",
    "Investment": r"\b(?:capital expenditures?|capex|invest\w*|open\w*|new stores?|remodel\w*|facilit\w+|capacity|launch\w*|technolog\w+|build)\b",
    "Cash and shareholders": r"\b(?:dividends?|repurchas\w+|buybacks?|debt|cash flows?|liquidity|refinanc\w+|matur\w+)\b",
    "Reshaping the business": r"\b(?:restructur\w*|clos(?:e|ing|ure)\w*|acqui\w+|divest\w+|separation|transition)\b",
}


def _area(s):
    m = AHEAD.search(s)
    return _first(AREAS, s[m.start():] if m else s) or _first(AREAS, s) or "Other"


def guidance(html: str, url: str, limit=14) -> list[dict]:
    """The outlook section of an earnings release: the lines under its heading."""
    blocks, out, on = to_blocks(html), [], False
    for b in blocks:
        t, short = b["t"], len(b["t"].split()) <= 14
        if short and re.search(r"\b(?:outlook|guidance|looking ahead|expectations for)\b", t, re.I) and (b["h"] or len(t.split()) <= 8) and not re.search(r"[.]$", t):
            on = True
            continue
        if on and short and b["h"] and not b["row"] and not re.search(r"\b(?:fiscal|quarter|year|20\d\d|assum\w+)\b", t, re.I):
            on = False
        if on and re.search(r"conference call|webcast|about [A-Z]|non-gaap (?:financial )?measures|forward-looking", t, re.I):
            on = False
        if on and not BOILER.search(t) and (FIGURE.search(t) or AHEAD.search(t)) and re.search(r"[A-Za-z]{4,}", t):
            t = re.sub(r"\s+([%)])", r"\1", re.sub(r"([$(])\s+", r"\1", t))
            out.append({"text": _clip(t, 90), "url": _link(url, b["t"])})
    return out[:limit]


def looking_ahead(paras: list[dict], url: str, per_area=4) -> list[dict]:
    """Forward-looking statements in the MD&A, grouped by subject."""
    found: dict[str, list] = {}
    seen = set()
    for order, p in enumerate(paras):
        for s in sentences(p["t"]):
            n = len(s.split())
            if not 8 <= n <= 70 or not AHEAD.search(s) or BOILER.search(s):
                continue
            if re.search(r"critical accounting|estimates? (?:and|are|of) (?:assumptions|the fair value|based)|accounting standard|unrecognized|hypothetical|must estimate|plan assets|takes into account|basis[- ]point (?:increase|decrease|change) in|best estimate|goodwill|fair value|actuarial|pension|\bASU\b|did not|was expected|\bhad (?:an?|no)\b", s, re.I):
                continue
            key = re.sub(r"\W+", "", s.lower())[:80]
            if key in seen:
                continue
            seen.add(key)
            score = 3 * bool(WHEN.search(s)) + 2 * bool(FIGURE.search(s)) + bool(re.search(r"\b(?:we|company) (?:currently )?(?:expect|plan|intend|anticipate)", s, re.I)) - order / 400 - 1.5 * bool(DANGLING.match(s))
            if score >= 0.6:
                found.setdefault(_area(s), []).append((score, order, s))
    out = []
    for area in [*AREAS, "Other"]:
        best = sorted(sorted(found.get(area, []), reverse=True)[:per_area], key=lambda r: r[1])
        if best:
            out.append({"theme": area, "points": [{"text": s, "url": _link(url, s)} for _, _, s in best]})
    return out

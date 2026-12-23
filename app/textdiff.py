"""Compares the wording of two 10-Ks. No AI: every result is text from the filing.

1. Turn the filing's HTML into paragraphs.
2. Cut out Risk Factors (Item 1A) and MD&A (Item 7).
3. Match each paragraph with its closest one from last year, wherever it moved.
4. Label it unchanged, figures updated, reworded, new or removed.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from html.parser import HTMLParser
from urllib.parse import quote

VERSION = 2
MATCH = 0.5       # below this similarity, two paragraphs are treated as unrelated
MAX_ITEMS = 60

BLOCK = {"p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "br", "hr", "ul", "ol"}
VOID = {"br", "hr", "img", "input", "meta", "link", "col", "area", "base", "wbr"}
BOLD_TAGS = {"b", "strong", "i", "em", "h1", "h2", "h3", "h4"}
BOLD = re.compile(r"font-weight:\s*(bold|[6-9]00)|font-style:\s*italic", re.I)
HIDDEN = re.compile(r"display:\s*none", re.I)


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[tuple[str, bool, bool]] = []  # text, is heading, is table row
        self.stack: list[tuple[str, bool, bool]] = []  # tag, bold, hidden
        self.buf: list[str] = []
        self.bold_chars = self.chars = self.tables = 0

    def _state(self):
        return (self.stack[-1][1], self.stack[-1][2]) if self.stack else (False, False)

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text:
            heavy = self.chars and self.bold_chars / self.chars > 0.9
            self.out.append((text, bool(heavy), self.tables > 0))
        self.buf, self.bold_chars, self.chars = [], 0, 0

    def handle_starttag(self, tag, attrs):
        if tag in BLOCK:
            self.flush()
        elif tag in ("td", "th"):
            self.buf.append(" ")
        if tag in VOID:
            return
        style = dict(attrs).get("style") or ""
        bold, hidden = self._state()
        weight_off = re.search(r"font-weight:\s*(normal|400)", style, re.I) and "italic" not in style
        self.stack.append((tag, (bold and not weight_off) or tag in BOLD_TAGS or bool(BOLD.search(style)),
                           hidden or tag in ("script", "style", "head", "ix:header") or bool(HIDDEN.search(style))))
        self.tables += tag == "table"

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self.flush()
        for i in range(len(self.stack) - 1, max(-1, len(self.stack) - 40), -1):
            if self.stack[i][0] == tag:
                self.tables -= sum(t[0] == "table" for t in self.stack[i:])
                del self.stack[i:]
                break

    def handle_data(self, data):
        bold, hidden = self._state()
        if hidden:
            return
        self.buf.append(data)
        n = len(data.strip())
        self.chars += n
        self.bold_chars += n if bold else 0


JUNK = re.compile(r"^(\d{1,3}|[ivx]+|table of contents|index|f-\d+|page \d+)$|form 10-k\s*\|?\s*\d+$", re.I)


def to_blocks(html: str) -> list[dict]:
    r = _Reader()
    r.feed(html)
    r.flush()
    seen = Counter(t for t, _, _ in r.out if len(t) < 120)
    blocks: list[dict] = []
    for text, heading, row in r.out:
        if JUNK.match(text) or (seen[text] > 12 and not re.match(r"item\s", text, re.I)):
            continue  # page numbers and running headers
        prev = blocks[-1] if blocks else None
        # join a paragraph that a page break or line break cut in two
        if (prev and not row and not heading and not prev["h"] and len(prev["t"]) > 40
                and prev["t"][-1] not in ".:;!?\u201d\")" and text[0].islower()):
            prev["t"] += " " + text
        elif prev and prev["t"] in ("\u2022", "\u25cf", "\u25aa", "\u00b7", "-", "\u2013", "\u25e6"):
            prev.update(t=text, h=heading, row=False)
        else:
            blocks.append({"t": text, "h": heading, "row": row})
    return blocks


SECTIONS = {
    "risk": ("Risk Factors", r"1a", r"(1b|1c|2)"),
    "mdna": ("MD&A", r"7", r"(7a|8)"),
}
TITLES = {
    "risk": (r"risk factors", r"(unresolved staff comments|cybersecurity|properties)"),
    "mdna": (r"management.s discussion and analysis",
             r"(quantitative and qualitative disclosures? about market risk|financial statements and supplementary data)"),
}


def _is_item(blocks, i, code):
    m = re.match(rf"(part\s+i+[,.\s]*)?item\s*{code}\s*(?:[.:\u2014\u2013|-]|\s|$)", blocks[i]["t"], re.I)
    return bool(m) and len(blocks[i]["t"]) < 170


def _span(blocks, start_ok, end_ok):
    """The longest stretch from a start heading to the next end heading.
    The table of contents matches too, but its stretch is only a few words."""
    ends = [i for i in range(len(blocks)) if end_ok(i)]
    best, size = None, 0
    for i in range(len(blocks)):
        if start_ok(i):
            end = next((e for e in ends if e > i), None)
            if end:
                words = sum(len(b["t"].split()) for b in blocks[i + 1:end])
                if words > size:
                    best, size = (i + 1, end), words
    return best, size


def extract_sections(html: str) -> dict:
    blocks = to_blocks(html)
    out = {}
    for key, (_, start, end) in SECTIONS.items():
        span, words = _span(blocks, lambda i: _is_item(blocks, i, start), lambda i: _is_item(blocks, i, end))
        if words < 400:  # some companies drop the item numbers and use only titles
            t0, t1 = TITLES[key]

            def titled(i, pattern):
                return len(blocks[i]["t"]) < 130 and bool(re.match(pattern, blocks[i]["t"], re.I))
            span2, words2 = _span(blocks, lambda i: titled(i, t0), lambda i: titled(i, t1))
            if words2 > words:
                span, words = span2, words2
        out[key] = _paragraphs(blocks[span[0]:span[1]]) if span and words >= 400 else []
    return out


def _paragraphs(blocks) -> list[dict]:
    out, heading = [], ""
    for b in blocks:
        t = re.sub(r"^[\u2022\u25cf\u25aa\u00b7\u25e6]\s*", "", b["t"])
        words = t.split()
        letters = sum(c.isalpha() for c in t) / max(1, len(t))
        if b["row"] and (letters < 0.68 or len(words) < 12):
            continue  # figures in tables are covered by the ratios
        if b["h"] and len(words) <= 70:
            if len(words) >= 2:
                heading = t
            if len(words) < 12:
                continue
        if len(words) < 8:
            continue
        out.append({"t": t, "h": heading if heading != t else "", "title": bool(b["h"])})
    return out


# ---------- comparison ----------

NUMBER = re.compile(r"\$?\d[\d,.]*\s?(%|million|billion|thousand)?", re.I)
MONTH = r"(january|february|march|april|may|june|july|august|september|october|november|december)"
STOP = set("a an and are as at be been by for from has have in is it its may of on or our that the their these this to us was we were which will with could would such any other not also can if".split())


def _key(t):
    return re.sub(r"[^a-z0-9%$.]+", " ", t.lower()).strip()


def _mask(t):
    """Same text with figures, years and month names blanked out."""
    t = re.sub(MONTH, "#", t.lower())
    return re.sub(r"[^a-z#]+", " ", NUMBER.sub("#", t)).strip()


def _vector(t):
    return Counter(w for w in re.findall(r"[a-z]{2,}", t.lower()) if w not in STOP)


def _match(new, old):
    """Pairs of (new index, old index, similarity), best matches first."""
    pairs, used_n, used_o = [], set(), set()
    for norm, score in ((_key, 1.0), (_mask, 0.999)):
        where = defaultdict(list)
        for j, p in enumerate(old):
            if j not in used_o:
                where[norm(p["t"])].append(j)
        for i, p in enumerate(new):
            if i not in used_n and where[norm(p["t"])]:
                j = where[norm(p["t"])].pop(0)
                pairs.append((i, j, score))
                used_n.add(i)
                used_o.add(j)

    rest_n = [i for i in range(len(new)) if i not in used_n]
    rest_o = [j for j in range(len(old)) if j not in used_o]
    # words found in most paragraphs say little about which two belong together
    docs = Counter(w for p in new + old for w in _vector(p["t"]))
    total = len(new) + len(old)

    def weigh(p):
        v = {w: (1 + math.log(c)) * math.log(1 + total / docs[w]) for w, c in _vector(p["t"]).items()}
        size = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / size for w, x in v.items()}

    index = defaultdict(list)
    for j in rest_o:
        for w, x in weigh(old[j]).items():
            index[w].append((j, x))
    scored = []
    for i in rest_n:
        sims = defaultdict(float)
        for w, x in weigh(new[i]).items():
            for j, y in index[w]:
                sims[j] += x * y
        scored += [(s, i, j) for j, s in sims.items() if s >= MATCH]
    for s, i, j in sorted(scored, reverse=True):
        if i not in used_n and j not in used_o:
            pairs.append((i, j, s))
            used_n.add(i)
            used_o.add(j)
    return pairs, used_n, used_o


def word_diff(old: str, new: str) -> list[list[str]]:
    a, b = old.split(), new.split()
    out: list[list[str]] = []

    def push(kind, words):
        if words:
            if out and out[-1][0] == kind:
                out[-1][1] += " " + " ".join(words)
            else:
                out.append([kind, " ".join(words)])
    ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    cut, add = [], []
    for op, i1, i2, j1, j2 in ops:
        # a stray word or two between edits reads better as part of the edit
        if op == "equal" and (i2 - i1 > 2 or not (cut or add) or i2 == len(a)):
            push("cut", cut)
            push("add", add)
            cut, add = [], []
            push("same", a[i1:i2])
        else:
            cut += a[i1:i2]
            add += b[j1:j2]
    push("cut", cut)
    push("add", add)
    return out


TOPICS = {
    "Tariffs and trade": r"tariffs?|trade (?:war|polic\w+|restrictions?|tensions?)|import dut\w+",
    "Artificial intelligence": r"artificial intelligence|\bAI\b|machine learning",
    "Cybersecurity": r"cyber\w*|ransomware|data breach\w*",
    "Impairment": r"impair\w*",
    "Markdowns and excess stock": r"markdowns?|excess inventor\w+|promotional activit\w+|inventory (?:write|obsolescence|provision)\w*",
    "Supply chain": r"supply chains?|sourcing",
    "China": r"china|chinese|prc",
    "Inflation and costs": r"inflation\w*",
    "Consumer demand": r"consumer (?:demand|spending|confidence|discretionary)|discretionary spending",
    "Lawsuits": r"lawsuits?|litigation|class actions?",
    "Restructuring": r"restructur\w*|layoffs?|workforce reduction\w*|severance",
    "Leadership change": r"(?:new|interim|former|transition\w*|successor|search for)[\w\s,]{0,30}(?:chief executive|ceo|chief financial|cfo)|leadership transition\w*",
    "Activist investors": r"activist\w*|proxy (?:contest|fight)",
}
ALARMS = {
    "Material weakness": r"material weakness\w*",
    "Going concern": r"going concern|substantial doubt",
}
COMPILED = {k: re.compile(rf"\b(?:{v})\b" if k != "Artificial intelligence" else v,
                          0 if k == "Artificial intelligence" else re.I) for k, v in {**ALARMS, **TOPICS}.items()}
COMPILED["Artificial intelligence"] = re.compile(r"[Aa]rtificial [Ii]ntelligence|\bAI\b|[Mm]achine [Ll]earning")


def _topics(t):
    return [k for k, rx in COMPILED.items() if rx.search(t)]


def _link(url, text):
    """Opens the filing at this passage in browsers that support text links."""
    words = text.split()
    enc = lambda ws: quote(" ".join(ws), safe="").replace("-", "%2D")
    frag = enc(words) if len(words) <= 12 else f"{enc(words[:6])},{enc(words[-5:])}"
    return f"{url}#:~:text={frag}"


def _score(words, topics, title):
    alarm = 3 if any(t in ALARMS for t in topics) else 0
    return math.log1p(words) * (1 + 0.35 * min(len(topics), 3) + alarm + (0.6 if title else 0))


def compare_section(new, old, url_new, url_old) -> dict:
    pairs, used_n, used_o = _match(new, old)
    counts = Counter(unchanged=0, figures=0, reworded=0, new=0, removed=0)
    items, same_words = [], 0
    for i, j, s in pairs:
        n, o = new[i], old[j]
        if s == 1.0:
            counts["unchanged"] += 1
            same_words += len(n["t"].split())
            continue
        diff = word_diff(o["t"], n["t"])
        moved = sum(len(t.split()) for k, t in diff if k != "same")
        same_words += sum(len(t.split()) for k, t in diff if k == "same")
        kind = "figures" if s == 0.999 else "reworded"
        counts[kind] += 1
        if kind == "reworded" and moved < 4:
            continue  # counted, but too small to be worth reading
        changed = " ".join(t for k, t in diff if k != "same")
        topics = _topics(changed)
        items.append({"kind": kind, "heading": n["h"], "diff": diff, "topics": topics,
                      "url": _link(url_new, n["t"]), "score": _score(moved, topics, n["title"])})
    for source, used, kind, url in ((new, used_n, "new", url_new), (old, used_o, "removed", url_old)):
        for i, p in enumerate(source):
            if i not in used:
                counts[kind] += 1
                topics = _topics(p["t"])
                items.append({"kind": kind, "heading": p["h"], "text": p["t"], "topics": topics, "title": p["title"],
                              "url": _link(url, p["t"]), "score": _score(len(p["t"].split()), topics, p["title"])})
    items.sort(key=lambda x: -x["score"])
    kept, per = [], Counter()
    for it in items:
        if per[it["kind"]] < MAX_ITEMS:
            per[it["kind"]] += 1
            it.pop("score")
            kept.append(it)
    words = [sum(len(p["t"].split()) for p in s) for s in (new, old)]
    return {"found": True, "words": words[0], "words_ly": words[1], "counts": dict(counts),
            "same": same_words / max(1, words[0]), "items": kept}


def compare_filings(new: dict, old: dict, url_new: str, url_old: str) -> dict:
    sections, texts = [], [[], []]
    for key, (title, *_rest) in SECTIONS.items():
        a, b = new.get(key) or [], old.get(key) or []
        if not a or not b:
            sections.append({"key": key, "title": title, "found": False})
            continue
        sections.append({"key": key, "title": title, **compare_section(a, b, url_new, url_old)})
        for bucket, paras in zip(texts, (a, b)):
            bucket += [p["t"] for p in paras]
    joined = ["\n".join(t) for t in texts]
    topics = []
    for name, rx in COMPILED.items():
        now, ly = (len(rx.findall(t)) for t in joined)
        if now or ly:
            topics.append({"topic": name, "now": now, "ly": ly, "alarm": name in ALARMS})
    topics.sort(key=lambda t: (not t["alarm"], -abs(t["now"] - t["ly"])))
    return {"sections": sections, "topics": topics}

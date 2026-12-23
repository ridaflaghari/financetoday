"""Turns raw SEC company facts into clean fiscal years.

Three traps in the raw data are handled here:
  * a 10-K repeats prior years, so each period appears several times
  * the `fy` field is the year of the FILING, not of the number beside it
  * 10-Ks also contain quarterly figures under the same tag
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from .concepts import BALANCE, EXTRAS, FLOW, SUMS

ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A"}
TAXONOMIES = ("us-gaap", "ifrs-full")
MIN_DAYS, MAX_DAYS = 340, 385


class NoAnnualData(Exception):
    pass


@dataclass
class Fact:
    value: float
    tag: str
    accn: str | None = None
    filed: str | None = None
    first_value: float | None = None  # as originally reported
    derived: bool = False


@dataclass
class Year:
    label: str
    start: date
    end: date
    items: dict[str, Fact] = field(default_factory=dict)
    currency: str = "USD"

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def has_53_weeks(self) -> bool:
        return self.days >= 370

    def get(self, name: str) -> float | None:
        fact = self.items.get(name)
        return fact.value if fact else None


def _rows(facts: dict, tag: str) -> list[dict]:
    out = []
    for tax in TAXONOMIES:
        units = facts.get("facts", {}).get(tax, {}).get(tag, {}).get("units", {})
        out += [r for r in units.get(facts.get("currency", "USD"), []) if r.get("form") in ANNUAL_FORMS]
    return out


def _currency(facts: dict) -> str:
    """The currency of the newest annual report.

    Foreign companies often add a US dollar figure for one year as a courtesy,
    so the currency covering the most figures in that report is the real one.
    """
    seen = []
    for tax in TAXONOMIES:
        for tag in FLOW["revenue"] + FLOW["net_income"] + BALANCE["assets"]:
            for unit, rows in facts.get("facts", {}).get(tax, {}).get(tag, {}).get("units", {}).items():
                seen += [(r["filed"], unit) for r in rows if r.get("form") in ANNUAL_FORMS]
    if not seen:
        return "USD"
    newest = max(seen)[0]
    count = Counter(u for filed, u in seen if filed == newest)
    total = Counter(u for _, u in seen)
    return max(count, key=lambda u: (count[u], total[u]))


def _days(row: dict) -> int:
    return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days + 1


def _is_annual(row: dict) -> bool:
    return "start" in row and MIN_DAYS <= _days(row) <= MAX_DAYS


def _pick(facts: dict, tags: list[str], end: str, flow: bool) -> Fact | None:
    for tag in tags:
        rows = [r for r in _rows(facts, tag)
                if r["end"] == end and (_is_annual(r) if flow else "start" not in r)]
        if rows:
            rows.sort(key=lambda r: r["filed"])
            last = rows[-1]  # the latest filing carries any revision
            return Fact(float(last["val"]), tag, last["accn"], last["filed"], float(rows[0]["val"]))
    return None


def _add(a: Fact, b: Fact) -> Fact:
    first = a.first_value + b.first_value if None not in (a.first_value, b.first_value) else None
    return Fact(a.value + b.value, f"{a.tag} plus {b.tag}", a.accn, a.filed, first, derived=True)


def _lookup(facts: dict, name: str, tags: list[str], end: str, flow: bool) -> Fact | None:
    fact = _pick(facts, tags, end, flow)
    if fact is None and name in SUMS:
        parts = [_pick(facts, [t], end, flow) for t in SUMS[name]]
        return _add(*parts) if all(parts) else None
    if fact and fact.tag in EXTRAS:
        extra = _pick(facts, [EXTRAS[fact.tag]], end, flow)
        return _add(fact, extra) if extra else fact
    return fact


def _fiscal_label(rows: list[dict], end: str) -> str:
    """Use `fy` only from the filing in which this period was the newest one."""
    first = min((r for r in rows if r["end"] == end), key=lambda r: r["filed"])
    newest = max(r["end"] for r in rows if r["accn"] == first["accn"])
    end_year = int(end[:4])
    fy = first.get("fy")
    if newest == end and fy in (end_year, end_year - 1):
        return f"FY{fy}"
    # No reliable year on file: periods ending in January or early February
    # belong to the prior calendar year, which is the retail convention.
    return f"FY{end_year - 1 if end[5:] <= '02-10' else end_year}"


def build_years(facts: dict, count: int = 7) -> list[Year]:
    """Newest-last fiscal years. One more than displayed, for averages and growth."""
    facts = {**facts, "currency": _currency(facts)}
    rows = [r for name in ("net_income", "revenue") for tag in FLOW[name]
            for r in _rows(facts, tag) if _is_annual(r)]
    if not rows:
        raise NoAnnualData("No annual report figures found in the SEC's data. Funds, shell companies and very new listings often have none.")

    starts = {}
    for r in sorted(rows, key=lambda r: r["filed"]):
        starts[r["end"]] = r["start"]

    ends: list[str] = []
    for end in sorted(starts, reverse=True):
        # skip odd trailing-twelve-month periods that overlap a fiscal year
        if not ends or (date.fromisoformat(ends[-1]) - date.fromisoformat(end)).days >= 300:
            ends.append(end)
        if len(ends) == count:
            break

    years = []
    for end in reversed(ends):
        year = Year(_fiscal_label(rows, end), date.fromisoformat(starts[end]), date.fromisoformat(end), currency=facts["currency"])
        for group, flow in ((FLOW, True), (BALANCE, False)):
            for name, tags in group.items():
                fact = _lookup(facts, name, tags, end, flow)
                if fact:
                    year.items[name] = fact
        _derive(year)
        years.append(year)
    _derive_operating_income(years)
    return years


def _derive(year: Year) -> None:
    """Fill gross profit or COGS from the other when only one is tagged."""
    nii, fees = year.items.get("net_interest_income"), year.items.get("noninterest_income")
    if nii and fees and "revenue" not in year.items:
        year.items["revenue"] = Fact(nii.value + fees.value, "Net interest income plus fee and other income",
                                     nii.accn, nii.filed, derived=True)
    rev, cogs, gp = (year.items.get(k) for k in ("revenue", "cogs", "gross_profit"))
    if rev and gp:
        # COGS always follows gross profit so the two can never disagree
        year.items["cogs"] = Fact(rev.value - gp.value, "Revenue less gross profit", gp.accn, gp.filed, derived=True)
    elif rev and cogs:
        year.items["gross_profit"] = Fact(rev.value - cogs.value, "Revenue less cost of goods sold",
                                          cogs.accn, cogs.filed, derived=True)


def _derive_operating_income(years: list[Year]) -> None:
    """Some companies, Nike among them, never report an operating income line.

    Gross profit less SG&A is the closest match. It is used only when the
    company reports no operating income in any year shown, so one company's
    trend never mixes two definitions.
    """
    if any("operating_income" in y.items for y in years):
        return
    for y in years:
        gp, sga = y.items.get("gross_profit"), y.items.get("sga")
        if gp and sga:
            y.items["operating_income"] = Fact(gp.value - sga.value, "Gross profit less SG&A",
                                               sga.accn, sga.filed, derived=True)


def restatements(years: list[Year], threshold: float = 0.005) -> list[tuple[Year, str, Fact]]:
    out = []
    for year in years:
        for name, f in year.items.items():
            if f.first_value and abs(f.value - f.first_value) / abs(f.first_value) > threshold:
                out.append((year, name, f))
    return out

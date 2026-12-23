"""Every number on the page is calculated here, in plain code. No AI does math."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from .financials import Year


def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _avg(cur: Year, prev: Year | None, name: str):
    if prev is None or cur.get(name) is None or prev.get(name) is None:
        return None
    return (cur.get(name) + prev.get(name)) / 2


def _growth(cur, prev, name):
    if prev is None or cur.get(name) is None or not prev.get(name) or prev.get(name) < 0:
        return None
    return cur.get(name) / prev.get(name) - 1


def _roe(cur, prev):
    # Buybacks can push equity below zero, which makes the ratio meaningless
    if prev is None or (cur.get("equity") or 0) <= 0 or (prev.get("equity") or 0) <= 0:
        return None
    return _div(cur.get("net_income"), _avg(cur, prev, "equity"))


def _inventory_days(cur, prev):
    r = _div(cur.get("inventory"), cur.get("cogs"))
    return r * cur.days if r is not None else None


def _leverage(cur, prev):
    a, e = cur.get("assets"), cur.get("equity")
    return (a - e) / e if a is not None and e and e > 0 else None


def _conversion(cur, prev):
    ni = cur.get("net_income")
    return _div(cur.get("cfo"), ni) if ni and ni > 0 else None


def _fcf_margin(cur, prev):
    if cur.get("cfo") is None or cur.get("capex") is None:
        return None
    return _div(cur.get("cfo") - cur.get("capex"), cur.get("revenue"))


def _margin(name):
    return lambda cur, prev: _div(cur.get(name), cur.get("revenue"))


@dataclass(frozen=True)
class Metric:
    key: str
    group: str
    label: str
    unit: str            # pct | days | x
    better: str | None   # high | low | None when neither is clearly better
    formula: str
    inputs: tuple[str, ...]
    fn: Callable
    note: str = ""
    bank: bool = False   # shown only for banks


METRICS = [
    Metric("revenue_growth", "Growth", "Revenue growth", "pct", "high",
           "Revenue / last year's revenue - 1", ("revenue",), lambda c, p: _growth(c, p, "revenue")),
    Metric("gross_margin", "Profitability", "Gross margin", "pct", "high",
           "Gross profit / revenue", ("gross_profit", "revenue"), _margin("gross_profit"),
           "Some retailers include store rent and buying costs in cost of goods sold, which lowers their gross margin against peers that don't."),
    Metric("sga_ratio", "Profitability", "SG&A share of revenue", "pct", "low",
           "SG&A / revenue", ("sga", "revenue"), _margin("sga")),
    Metric("operating_margin", "Profitability", "Operating margin", "pct", "high",
           "Operating income / revenue", ("operating_income", "revenue"), _margin("operating_income")),
    Metric("net_margin", "Profitability", "Net margin", "pct", "high",
           "Net income / revenue", ("net_income", "revenue"), _margin("net_income")),
    Metric("roe", "Returns", "Return on equity", "pct", "high",
           "Net income / average equity", ("net_income", "equity"), _roe,
           "Average of opening and closing equity. Not shown when equity is negative."),
    Metric("roa", "Returns", "Return on assets", "pct", "high",
           "Net income / average assets", ("net_income", "assets"),
           lambda c, p: _div(c.get("net_income"), _avg(c, p, "assets"))),
    Metric("inventory_days", "Efficiency", "Inventory days", "days", "low",
           "Year-end inventory / cost of goods sold x days in the fiscal year", ("inventory", "cogs"), _inventory_days,
           "Uses year-end inventory, so a build-up shows straight away. Days follow the real fiscal calendar (364, 365 or 371)."),
    Metric("asset_turnover", "Efficiency", "Asset turnover", "x", "high",
           "Revenue / average assets", ("revenue", "assets"),
           lambda c, p: _div(c.get("revenue"), _avg(c, p, "assets"))),
    Metric("current_ratio", "Balance sheet", "Current ratio", "x", None,
           "Current assets / current liabilities", ("current_assets", "current_liabilities"),
           lambda c, p: _div(c.get("current_assets"), c.get("current_liabilities"))),
    Metric("liabilities_to_equity", "Balance sheet", "Liabilities to equity", "x", None,
           "(Total assets - equity) / equity", ("assets", "equity"), _leverage,
           "Covers all liabilities, including store leases, not only debt."),
    Metric("cash_conversion", "Cash", "Cash conversion", "x", "high",
           "Operating cash flow / net income", ("cfo", "net_income"), _conversion,
           "Not shown in loss-making years."),
    Metric("fcf_margin", "Cash", "Free cash flow margin", "pct", "high",
           "(Operating cash flow - capital expenditure) / revenue", ("cfo", "capex", "revenue"), _fcf_margin),
]
METRICS += [
    Metric("nii_growth", "Growth", "Net interest income growth", "pct", "high", "Net interest income / last year's - 1",
           ("net_interest_income",), lambda c, p: _growth(c, p, "net_interest_income"), bank=True),
    Metric("efficiency", "Profitability", "Efficiency ratio", "pct", "low", "Operating costs / (net interest income + fee and other income)",
           ("noninterest_expense", "net_interest_income", "noninterest_income"),
           lambda c, p: None if None in (c.get("net_interest_income"), c.get("noninterest_income"))
           else _div(c.get("noninterest_expense"), c.get("net_interest_income") + c.get("noninterest_income")),
           "What a bank spends to earn each dollar of income. Lower is better.", bank=True),
    Metric("equity_to_assets", "Balance sheet", "Equity to assets", "pct", "high", "Equity / total assets", ("equity", "assets"),
           lambda c, p: _div(c.get("equity"), c.get("assets")), "A simple measure of the cushion against losses. Not a regulatory capital ratio.", bank=True),
    Metric("loans_to_deposits", "Balance sheet", "Loans to deposits", "pct", None, "Loans / deposits", ("loans", "deposits"),
           lambda c, p: _div(c.get("loans"), c.get("deposits")), bank=True),
    Metric("provision_rate", "Balance sheet", "Loan loss provision rate", "pct", "low", "Provision for loan losses / loans", ("provision", "loans"),
           lambda c, p: _div(c.get("provision"), c.get("loans")), bank=True),
]
BY_KEY = {m.key: m for m in METRICS}
GROUP_ORDER = ["Growth", "Profitability", "Returns", "Efficiency", "Balance sheet", "Cash"]
NOT_FOR_BANKS = {"gross_margin", "sga_ratio", "operating_margin", "inventory_days", "asset_turnover", "current_ratio",
                 "liabilities_to_equity", "cash_conversion", "fcf_margin"}


def visible(ratios: list[dict], bank: bool) -> list[Metric]:
    """Ratios that make sense for this company and have at least one value."""
    out = [m for m in METRICS if (m.key not in NOT_FOR_BANKS if bank else not m.bank)
           and any(r[m.key] is not None for r in ratios[-6:])]
    return sorted(out, key=lambda m: GROUP_ORDER.index(m.group))


def compute(years: list[Year]) -> list[dict[str, float | None]]:
    """One dict of metrics per year, aligned with `years`."""
    return [{m.key: m.fn(y, years[i - 1] if i else None) for m in METRICS} for i, y in enumerate(years)]


def dupont(years: list[Year]) -> dict | None:
    """Split the change in ROE into margin, turnover and leverage.

    Log decomposition is used because the three parts add up exactly to the
    total change, with no unexplained remainder.
    """
    if len(years) < 3:
        return None

    def parts(cur, prev):
        roe = _roe(cur, prev)
        if roe is None or roe <= 0:
            return None
        margin = _div(cur.get("net_income"), cur.get("revenue"))
        turnover = _div(cur.get("revenue"), _avg(cur, prev, "assets"))
        leverage = _div(_avg(cur, prev, "assets"), _avg(cur, prev, "equity"))
        return None if None in (margin, turnover, leverage) else (roe, margin, turnover, leverage)

    now, before = parts(years[-1], years[-2]), parts(years[-2], years[-3])
    if not now or not before:
        return None
    total = now[0] - before[0]
    log_total = math.log(now[0] / before[0])
    scale = total / log_total if abs(log_total) > 1e-9 else now[0]
    effects = [scale * math.log(n / b) for n, b in zip(now[1:], before[1:])]
    return {"roe": now[0], "roe_ly": before[0], "change": total,
            "margin": effects[0], "turnover": effects[1], "leverage": effects[2]}

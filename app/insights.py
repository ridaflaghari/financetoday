"""Rules that turn the numbers into findings, the way an analyst would check them."""
from __future__ import annotations

from .concepts import LABELS
from .financials import Year, restatements
from .ratios import dupont


def pct(v, signed=False):
    return f"{v * 100:{'+' if signed else ''}.1f}%"


def pts(v):
    return f"{abs(v) * 100:.1f} pts"


SYMBOL = {"USD": "$", "EUR": "\u20ac", "GBP": "\u00a3", "JPY": "\u00a5"}


def money(v, currency="USD"):
    a, s = abs(v), "-" if v < 0 else ""
    sym = SYMBOL.get(currency, currency + " ")
    size, unit = (1e12, "T") if a >= 1e12 else (1e9, "B") if a >= 1e9 else (1e6, "M")
    return f"{s}{sym}{a / size:,.{0 if unit == 'M' and a >= 1e7 else 2}f}{unit}"


def _change(cur: Year, prev: Year, name: str):
    a, b = cur.get(name), prev.get(name)
    return a / b - 1 if a is not None and b and b > 0 else None


def findings(years: list[Year], ratios: list[dict]) -> list[dict]:
    if len(years) < 2:
        return []
    cur, prev, r, ly = years[-1], years[-2], ratios[-1], ratios[-2]
    out: list[dict] = []

    def usd(v):
        return money(v, cur.currency)

    def add(kind, metric, title, detail):
        out.append({"kind": kind, "metric": metric, "title": title, "detail": detail})

    sales, inv, ni = (_change(cur, prev, k) for k in ("revenue", "inventory", "net_income"))

    if sales is not None and inv is not None and inv - sales > 0.05:
        detail = f"Inventory grew {pct(inv)} to {usd(cur.get('inventory'))}, while sales changed {pct(sales, True)}."
        if r["inventory_days"] and ly["inventory_days"]:
            detail += f" Inventory days went from {ly['inventory_days']:.1f} to {r['inventory_days']:.1f}. Check the filing for markdown or write-down language."
        add("concern", "inventory_days", "Inventory is growing faster than sales", detail)
    elif sales is not None and inv is not None and sales - inv > 0.05:
        add("improvement", "inventory_days", "Inventory grew slower than sales",
            f"Sales changed {pct(sales, True)} and inventory {pct(inv, True)}, so less cash is tied up in stock.")

    for key, name in (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin")):
        if r[key] is None or ly[key] is None or abs(r[key] - ly[key]) < 0.01:
            continue
        d = r[key] - ly[key]
        detail = f"{name} went from {pct(ly[key])} to {pct(r[key])}. On this year's sales, that is worth about {usd(abs(d) * cur.get('revenue'))}."
        if key == "operating_margin" and None not in (r["gross_margin"], ly["gross_margin"], r["sga_ratio"], ly["sga_ratio"]):
            gm, sg = r["gross_margin"] - ly["gross_margin"], r["sga_ratio"] - ly["sga_ratio"]
            detail += (f" Gross margin {'added' if gm >= 0 else 'took away'} {pts(gm)} and SG&A "
                       f"{'took away' if sg > 0 else 'added'} {pts(sg)}.")
        add("concern" if d < 0 else "improvement", key, f"{name} {'fell' if d < 0 else 'rose'} {pts(d)}", detail)

    d = dupont(years)
    if d and abs(d["change"]) >= 0.01:
        names = {"margin": "net margin", "turnover": "asset turnover", "leverage": "leverage"}
        lead = max(names, key=lambda k: abs(d[k]))
        split = ", ".join(f"{names[k]} {d[k] * 100:+.1f}" for k in names)
        add("concern" if d["change"] < 0 else "improvement", "roe",
            f"Return on equity {'fell' if d['change'] < 0 else 'rose'}, mostly from {names[lead]}",
            f"It went from {pct(d['roe_ly'])} to {pct(d['roe'])}. In points: {split}.")

    cfo, cfo_ly = cur.get("cfo"), prev.get("cfo")
    if None not in (cfo, cfo_ly) and cfo_ly > 0:
        c = cfo / cfo_ly - 1
        if ni is not None and c - ni < -0.10:
            add("concern", "cash_conversion", "Cash flow is falling behind profit",
                f"Operating cash flow changed {pct(c, True)} against {pct(ni, True)} for net income. "
                f"Each 1.00 of profit brought in {cfo / cur.get('net_income'):.2f} of cash, against {cfo_ly / prev.get('net_income'):.2f} last year.")
        elif ni is not None and c - ni > 0.10:
            add("improvement", "cash_conversion", "Cash flow grew faster than profit",
                f"Operating cash flow changed {pct(c, True)} against {pct(ni, True)} for net income.")

    if sales is not None and cur.has_53_weeks != prev.has_53_weeks:
        adj = (cur.get("revenue") / cur.days) / (prev.get("revenue") / prev.days) - 1
        longer = "This year" if cur.has_53_weeks else "Last year"
        add("context", "revenue_growth", f"{longer} had an extra week",
            f"Reported growth is {pct(sales)}. Per day of trading it is about {pct(adj)}. This is an even-spread estimate, not the company's own figure.")

    for year, name, f in restatements(years[-3:])[:2]:
        add("context", None, f"{LABELS[name]} for {year.label} was revised",
            f"First reported as {usd(f.first_value)}, now {usd(f.value)}. This page uses the latest figure.")

    order = {"concern": 0, "improvement": 1, "context": 2}
    return sorted(out, key=lambda x: order[x["kind"]])

"""Shows which line items each company is missing, so tag gaps are easy to fix.

    python -m app.check            a sample across industries
    python -m app.check NKE GAP    only these
    python -m app.check --text NKE test the Risk Factors and MD&A comparison

It also fills the cache, so the first page load is fast.
"""
import asyncio
import sys

from .concepts import BALANCE, FLOW
from .financials import NoAnnualData
from .main import load, sec
from .sec import DEMO, SecError

SAMPLE = "LULU NKE GAP JPM NVDA KO WMT MCD UBER PFE DAL PGR O HD TSLA NFLX TSM SHOP XOM NEE CAT DUK".split()
BANK_ITEMS = {"net_interest_income", "noninterest_income", "noninterest_expense", "provision", "deposits", "loans"}

# What to search for in a company's own tags when a line item is missing
HINTS = {"capex": ("PaymentsTo", "PaymentsFor", "CapitalExpend"), "operating_income": ("OperatingIncome",),
         "sga": ("SellingGeneral", "GeneralAndAdmin", "SellingAnd"), "cogs": ("CostOf",), "inventory": ("Inventory",)}


async def run_text(tickers):
    from fastapi import HTTPException
    from .main import wording
    for t in tickers:
        try:
            r = await wording(t)
        except HTTPException as e:
            print(f"{t:6} SKIPPED  {e.detail}")
            continue
        for s in r["sections"]:
            c = s.get("counts")
            print(f"{t:6} {s['title']:13} " + (f"{s['words_ly']:>6} to {s['words']:>6} words, {c['new']} new, {c['removed']} removed, {c['reworded']} reworded"
                                              if s["found"] else "not found in the main document"))
    await sec.close()


async def run(tickers):
    for t in tickers:
        try:
            c = await load(t)
        except (SecError, NoAnnualData) as e:
            print(f"{t:6} SKIPPED  {e}")
            continue
        y = c["years"][-1]
        bank = "net_interest_income" in y.items and "deposits" in y.items
        core = {"revenue", "net_income", "assets", "equity", "cfo"}
        need = core | BANK_ITEMS if bank else set(FLOW) | set(BALANCE)
        missing = [k for k in (*FLOW, *BALANCE) if k in need and k not in y.items and (bank or k not in BANK_ITEMS)]
        print(f"{t:6} {y.label} to {y.end}  {'complete' if not missing else 'missing: ' + ', '.join(missing)}")
        for k in missing:
            if k in HINTS and not DEMO:
                for tag, val in await sec.similar_tags(c["cik"], HINTS[k], y.end.isoformat()):
                    print(f"         possible {k}: {tag} = {val / 1e6:,.1f}M")
    await sec.close()


if __name__ == "__main__":
    names = [a.upper() for a in sys.argv[1:] if not a.startswith("--")] or SAMPLE
    asyncio.run(run_text(names) if "--text" in sys.argv else run(names))

import json
import os
from pathlib import Path

os.environ["DEMO"] = "1"
import pytest
from fastapi.testclient import TestClient

from app.financials import NoAnnualData, build_years, restatements
from app.insights import findings
from app.main import app
from app.peers import compare
from app.ratios import compute, dupont

DATA = Path(__file__).parent.parent / "demo" / "data"


def flow(start, end, val, accn, filed, fy, form="10-K"):
    return dict(start=start, end=end, val=val, accn=accn, filed=filed, fy=fy, form=form)


def facts(**tags):
    return {"facts": {"us-gaap": {t: {"units": {"USD": rows}} for t, rows in tags.items()}}}


@pytest.fixture(scope="module")
def lulu():
    years = build_years(json.loads((DATA / "facts-1397187.json").read_text()))
    return years, compute(years)


def test_ratios_match_hand_calculation(lulu):
    r = lulu[1][-1]
    assert r["gross_margin"] == pytest.approx(6284132 / 11102600)
    assert r["revenue_growth"] == pytest.approx(11102600 / 10588126 - 1)
    assert r["roe"] == pytest.approx(1579183 / ((4961840 + 4324047) / 2))
    assert r["inventory_days"] == pytest.approx(1700753 / (11102600 - 6284132) * 364)
    assert r["fcf_margin"] == pytest.approx((1602477 - 680802) / 11102600)
    assert r["liabilities_to_equity"] == pytest.approx((8456743 - 4961840) / 4961840)


def test_fiscal_year_label_and_53rd_week(lulu):
    years = lulu[0]
    assert [y.label for y in years] == [f"FY{y}" for y in range(2019, 2026)]
    assert years[-2].has_53_weeks and not years[-1].has_53_weeks


def test_dupont_parts_add_up(lulu):
    d = dupont(lulu[0])
    assert d["margin"] + d["turnover"] + d["leverage"] == pytest.approx(d["change"])


def test_findings_catch_the_main_story(lulu):
    titles = [f["title"] for f in findings(*lulu)]
    assert "Inventory is growing faster than sales" in titles
    assert "Cash flow is falling behind profit" in titles
    assert "Last year had an extra week" in titles


def test_quarters_are_ignored_and_revision_wins():
    # Real lululemon rows: FY2011 gross profit was first reported as 569,270, then revised
    gp = [flow("2011-01-31", "2012-01-29", 569270000, "a", "2012-03-22", 2011),
          flow("2011-10-31", "2012-01-29", 209018000, "a", "2012-03-22", 2011),
          flow("2011-01-31", "2012-01-29", 569351000, "b", "2013-03-21", 2012)]
    ni = [flow("2011-01-31", "2012-01-29", 1, "a", "2012-03-22", 2011)]
    y = build_years(facts(GrossProfit=gp, NetIncomeLoss=ni))[-1]
    assert y.get("gross_profit") == 569351000
    assert y.items["gross_profit"].first_value == 569270000
    assert y.label == "FY2011"
    assert [f[1] for f in restatements([y], 0.0001)] == ["gross_profit"]


def test_tag_switch_between_years():
    f = facts(NetIncomeLoss=[flow("2022-01-01", "2022-12-31", 5, "a", "2023-02-01", 2022),
                             flow("2023-01-01", "2023-12-31", 6, "b", "2024-02-01", 2023)],
              SalesRevenueNet=[flow("2022-01-01", "2022-12-31", 100, "a", "2023-02-01", 2022)],
              Revenues=[flow("2023-01-01", "2023-12-31", 110, "b", "2024-02-01", 2023)])
    assert compute(build_years(f))[-1]["revenue_growth"] == pytest.approx(0.10)


def test_missing_and_meaningless_values_are_none():
    rows = [flow("2022-01-01", "2022-12-31", -5, "a", "2023-02-01", 2022), flow("2023-01-01", "2023-12-31", -6, "b", "2024-02-01", 2023)]
    f = facts(NetIncomeLoss=rows, StockholdersEquity=[{k: v for k, v in r.items() if k != "start"} for r in rows])
    r = compute(build_years(f))[-1]
    assert r["roe"] is None and r["cash_conversion"] is None and r["gross_margin"] is None


def test_no_annual_filings():
    with pytest.raises(NoAnnualData):
        build_years(facts(Revenues=[flow("2023-01-01", "2023-12-31", 1, "a", "2024-02-01", 2023, form="10-Q")]))


def test_thin_peer_group_gives_no_ranking(lulu):
    peer = {"ticker": "X", "years": lulu[0], "ratios": lulu[1]}
    row = compare(*lulu, [peer] * 3)["gross_margin"]
    assert row["count"] == 3 and row["low"] is None and row["beats"] is None


def test_api():
    with TestClient(app) as c:
        assert c.get("/api/company/lulu").json()["years"][-1]["label"] == "FY2025"
        assert len(c.get("/api/peers/LULU").json()["used"]) == 9
        r = c.get("/api/peers/LULU?tickers=PEER1,ZZZZ").json()
        assert [p["ticker"] for p in r["skipped"]] == ["ZZZZ"]
        assert c.get("/api/company/ZZZZ").status_code == 404
        assert c.get("/api/company/%3Cb%3E").status_code == 400


def test_operating_income_is_calculated_only_when_never_reported():
    base = json.loads((DATA / "facts-1397187.json").read_text())
    rows = base["facts"]["us-gaap"].pop("OperatingIncomeLoss")
    y = build_years(base)[-1]
    assert y.items["operating_income"].derived
    assert y.get("operating_income") == (6284132 - 4066556) * 1000
    rows["units"]["USD"] = [r for r in rows["units"]["USD"] if r["end"] < "2026"]
    base["facts"]["us-gaap"]["OperatingIncomeLoss"] = rows
    assert "operating_income" not in build_years(base)[-1].items


def test_split_line_items():
    s, e, a = "2023-01-01", "2023-12-31", ("a", "2024-02-01", 2023)
    ni = [flow(s, e, 1, *a)]
    whole = facts(NetIncomeLoss=ni, SellingExpense=[flow(s, e, 70, *a)], GeneralAndAdministrativeExpense=[flow(s, e, 30, *a)])
    assert build_years(whole)[-1].get("sga") == 100
    half = facts(NetIncomeLoss=ni, GeneralAndAdministrativeExpense=[flow(s, e, 30, *a)])
    assert build_years(half)[-1].get("sga") is None
    vf = facts(NetIncomeLoss=ni, PaymentsForCapitalImprovements=[flow(s, e, 114, *a)], PaymentsToAcquireSoftware=[flow(s, e, 51, *a)])
    assert build_years(vf)[-1].get("capex") == 165


def ifrs(**tags):
    return {"facts": {"ifrs-full": {t: {"units": u} for t, u in tags.items()}}}


def test_foreign_filer_uses_its_own_currency():
    # Same shape as TSMC: three years in TWD, plus one year in USD as a courtesy
    twd = [flow(f"{y}-01-01", f"{y}-12-31", v, "a", "2025-04-17", 2024, form="20-F") for y, v in ((2022, 2264), (2023, 2162), (2024, 2894))]
    usd = [flow("2024-01-01", "2024-12-31", 88, "a", "2025-04-17", 2024, form="20-F")]
    years = build_years(ifrs(Revenue={"TWD": twd, "USD": usd}, ProfitLoss={"TWD": twd, "USD": usd}))
    assert years[-1].currency == "TWD" and years[-1].get("revenue") == 2894
    assert compute(years)[-1]["revenue_growth"] == pytest.approx(2894 / 2162 - 1)


def test_bank_ratios():
    from app.ratios import visible
    s, e, a = "2023-01-01", "2023-12-31", ("a", "2024-02-01", 2023)
    bal = lambda v: [{k: x for k, x in flow(s, e, v, *a).items() if k != "start"}]
    y = build_years(facts(NetIncomeLoss=[flow(s, e, 20, *a)], InterestIncomeExpenseNet=[flow(s, e, 60, *a)], NoninterestIncome=[flow(s, e, 40, *a)],
                          NoninterestExpense=[flow(s, e, 55, *a)], Deposits=bal(500), LoansAndLeasesReceivableNetReportedAmount=bal(400),
                          Assets=bal(1000), StockholdersEquity=bal(100)))
    r = compute(y)
    assert y[-1].get("revenue") == 100 and r[-1]["efficiency"] == 0.55 and r[-1]["loans_to_deposits"] == 0.8
    keys = {m.key for m in visible(r, bank=True)}
    assert "efficiency" in keys and "inventory_days" not in keys
    assert "efficiency" not in {m.key for m in visible(r, bank=False)}


def test_every_company_has_a_basket():
    from app.peers import basket_names, basket_of, members
    assert len(basket_names()) > 70
    lulu, jpm = basket_of(1397187), basket_of(19617)
    assert lulu["name"] == "Apparel brands" and 320187 in lulu["peers"]  # Nike
    assert jpm["name"] == "Banks" and 70858 in jpm["peers"]  # Bank of America
    assert 19617 in members(jpm["id"]) and basket_of(1) is None


def test_browser_never_keeps_an_old_page():
    with TestClient(app) as c:
        assert c.get("/").headers["cache-control"] == "no-cache"
        assert c.get("/static/app.js?v=5").headers["cache-control"] == "no-cache"

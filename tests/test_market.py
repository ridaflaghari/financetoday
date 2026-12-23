import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, market, sec


def q(start, end, val, form, filed, accn):
    return dict(start=start, end=end, val=val, form=form, filed=filed, accn=accn)


# Real lululemon diluted EPS from the SEC
LULU = [q("2024-01-29", "2025-02-02", 14.64, "10-K", "2025-03-27", "k24"), q("2025-02-03", "2025-05-04", 2.6, "10-Q", "2025-06-05", "q1"),
        q("2025-02-03", "2025-08-03", 5.7, "10-Q", "2025-09-04", "q2"), q("2025-05-05", "2025-08-03", 3.1, "10-Q", "2025-09-04", "q2"),
        q("2025-02-03", "2026-02-01", 13.26, "10-K", "2026-03-17", "k25"), q("2026-02-02", "2026-05-03", 1.69, "10-Q", "2026-06-04", "q1b"),
        q("2025-02-03", "2025-05-04", 2.6, "10-Q", "2026-06-04", "q1b"), q("2026-02-02", "2026-08-02", 4.59, "10-Q", "2026-09-03", "q2b"),
        q("2025-02-03", "2025-08-03", 5.7, "10-Q", "2026-09-03", "q2b"), q("2026-05-04", "2026-08-02", 2.92, "10-Q", "2026-09-03", "q2b")]
FACTS = {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": LULU}}}}}


def test_last_four_quarters():
    got = {p["end"]: round(p["value"], 2) for p in market.ttm(FACTS, market.EPS, "USD/shares")}
    assert got["2026-02-01"] == 13.26
    assert got["2026-05-03"] == round(13.26 + 1.69 - 2.6, 2)
    assert got["2026-08-02"] == round(13.26 + 4.59 - 5.7, 2) == 12.15


def test_split_after_a_filing_adjusts_old_earnings():
    got = market.ttm(FACTS, market.EPS, "USD/shares", splits=[("2026-07-01", 2)])
    # the annual and Q1 figures were filed before a 2-for-1 split, the newest ones after it
    assert round(got[-1]["value"], 4) == round(13.26 / 2 + 4.59 - 5.7, 4)


def price_rows(n=1300, split=None):
    from datetime import date, timedelta
    end, out, d = date(2026, 12, 22), [], date(2026, 12, 22)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return [{"d": x, "c": 200 + i * 0.1, "a": 200 + i * 0.1, "v": 1 if i % 63 == 0 else 0, "s": split[1] if split and x == split[0] else 1}
            for i, x in enumerate(reversed(out))]


def test_pe_uses_only_earnings_known_that_day():
    rows = price_rows()
    h = market.history(FACTS, rows, rows, ["2026-09-03"])
    at = dict(zip(h["days"], h["pe"]))
    price = {r["d"]: r["c"] for r in rows}
    assert at["2026-09-02"] == round(price["2026-09-02"] / 12.35, 2)  # June filing
    assert at["2026-09-03"] == round(price["2026-09-03"] / 12.15, 2)  # new figures that day
    assert h["moves"][0]["market"] == pytest.approx(h["moves"][0]["move"])


def test_valuation_and_share_class_guard():
    def flow(v):
        return {"units": {"USD": [q("2025-02-03", "2026-02-01", v, "10-K", "2026-03-17", "k")]}}
    f = {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": [q("2025-02-03", "2026-02-01", 10, "10-K", "2026-03-17", "k")]}},
                               "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [q("2025-02-03", "2026-02-01", 100, "10-K", "2026-03-17", "k")]}},
                               "NetIncomeLoss": flow(1000), "Revenues": flow(5000)}}}
    rows = [{**r, "c": 200} for r in price_rows(260) if r["d"] < "2026-04-01"] or [{"d": "2026-03-31", "c": 200, "a": 200, "v": 0, "s": 1}]
    v = market.value(f, rows)
    assert v["ratios"]["pe"] == 20 and v["cap"] == 20000 and v["ratios"]["ps"] == 4
    bal = lambda v: {"units": {"USD": [{k: x for k, x in q("", "2026-02-01", v, "10-K", "2026-03-17", "k").items() if k != "start"}]}}
    f["facts"]["us-gaap"].update(OperatingIncomeLoss=flow(1500), DepreciationAndAmortization=flow(500), StockholdersEquity=bal(4000), LongTermDebtNoncurrent=bal(900),
                                 LongTermDebtCurrent=bal(100), CashAndCashEquivalentsAtCarryingValue=bal(3000), NetCashProvidedByUsedInOperatingActivities=flow(1300),
                                 PaymentsToAcquirePropertyPlantAndEquipment=flow(300))
    r = market.value(f, rows)["ratios"]
    assert r["pb"] == 5 and r["fcf_yield"] == 0.05 and r["ev_ebitda"] == (20000 + 1000 - 3000) / 2000
    f["facts"]["us-gaap"]["EarningsPerShareDiluted"]["units"]["USD/shares"][0]["val"] = 15000  # like Berkshire's A shares
    assert market.value(f, rows)["ratios"]["pe"] is None


def test_price_key_is_checked_then_saved(monkeypatch, tmp_path):
    monkeypatch.setattr(sec, "SETTINGS", tmp_path / "s" / "settings.env")
    (tmp_path / "s").mkdir()
    monkeypatch.setattr(market, "CACHE", tmp_path / "c")
    good = "a" * 40
    (tmp_path / "s" / "settings.env").write_text("SEC_USER_AGENT=A a@b.c\n")

    def handler(req):
        ok = req.headers["authorization"] == f"Token {good}"
        return httpx.Response(200, json=[{"date": "2026-12-22T00:00:00.000Z", "close": 600, "adjClose": 600, "divCash": 0, "splitFactor": 1}]) if ok else httpx.Response(403)
    monkeypatch.setattr(main.prices, "_http", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    c = TestClient(main.app)
    assert c.post("/api/price-key", json={"key": "b" * 40}).status_code == 400
    assert c.post("/api/price-key", json={"key": good}, headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/price-key", json={"key": good}).json() == {"ok": True}
    assert (tmp_path / "s" / "settings.env").read_text() == f"SEC_USER_AGENT=A a@b.c\nTIINGO_API_KEY={good}\n"

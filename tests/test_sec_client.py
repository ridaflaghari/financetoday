"""Exercises the live code path with simulated SEC responses (no network)."""
import asyncio

import httpx
import pytest

from app import sec
from app.sec import NotFound, SecClient, SecError, filing_url

RAW = {
    "/files/company_tickers.json": {"0": {"cik_str": 1397187, "ticker": "LULU", "title": "lululemon athletica inc."}},
    "/api/xbrl/companyfacts/CIK0001397187.json": {"entityName": "lululemon", "facts": {"dei": {}, "us-gaap": {
        "Assets": {"units": {"USD": []}}, "SomethingUnused": {"units": {}}}}},
    "/submissions/CIK0001397187.json": {"name": "lululemon", "sic": "2300", "sicDescription": "Apparel", "filings": {"recent": {
        "accessionNumber": ["0001-26-1", "0001-26-2"], "form": ["10-K", "8-K"], "primaryDocument": ["lulu.htm", "x.htm"],
        "filingDate": ["2026-03-17", "2026-06-01"], "reportDate": ["2026-02-01", "2026-06-01"], "items": ["", "5.02,9.01"]}, "files": []}},
}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(sec, "DEMO", False)
    monkeypatch.setattr(sec, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(sec, "GAP", 0)
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.com")
    c = SecClient()
    c.calls = []

    def handler(req):
        c.calls.append(req.url.path)
        body = RAW.get(req.url.path)
        return httpx.Response(200, json=body) if body else httpx.Response(404)
    c._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return c


def test_live_shapes_trim_and_cache(client):
    async def go():
        assert (await client.tickers())["LULU"]["cik"] == 1397187
        assert list((await client.facts(1397187))["facts"]["us-gaap"]) == ["Assets"]
        await client.facts(1397187)
        assert (await client.profile(1397187))["docs"] == {"0001-26-1": "lulu.htm"}
        assert (await client.profile(1397187))["events"][0]["items"] == ["5.02", "9.01"]
        with pytest.raises(NotFound):
            await client.facts(5)
    asyncio.run(go())
    assert client.calls.count("/api/xbrl/companyfacts/CIK0001397187.json") == 1


def test_contact_is_required(client, monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT")
    monkeypatch.setattr(sec, "ROOT", sec.CACHE)
    monkeypatch.setattr(sec, "SETTINGS", sec.CACHE / "none")
    with pytest.raises(SecError, match="name and email"):
        asyncio.run(client.tickers())


def test_filing_links():
    assert filing_url(7, "0001-26-1", {"0001-26-1": "a.htm"}).endswith("/7/0001261/a.htm")
    assert filing_url(7, "0001-26-1", {}).endswith("/7/0001261/0001-26-1-index.htm")


def test_contact_from_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(sec, "ROOT", tmp_path)
    monkeypatch.setattr(sec, "SETTINGS", tmp_path / "none")
    assert sec.contact() == ""
    (tmp_path / ".env").write_text("SEC_USER_AGENT=Ann Lee ann@example.com\n")
    assert sec.contact() == "Ann Lee ann@example.com"


def test_similar_tags(client, monkeypatch):
    row = {"end": "2026-03-28", "val": 5, "form": "10-K"}
    monkeypatch.setitem(RAW, "/api/xbrl/companyfacts/CIK0000000009.json",
                        {"facts": {"us-gaap": {"PaymentsToAcquireThings": {"units": {"USD": [row]}}, "Assets": {"units": {"USD": [row]}}}}})
    assert asyncio.run(client.similar_tags(9, ("PaymentsTo",), "2026-03-28")) == [("us-gaap:PaymentsToAcquireThings", 5)]

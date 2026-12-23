"""All company text here is invented."""
from fastapi.testclient import TestClient

from app import about
from app.main import app


def ctx(i, dims=(), year=2025):
    d = "".join(f'<xbrldi:explicitMember dimension="{a}">{m}</xbrldi:explicitMember>' for a, m in dims)
    return (f'<xbrli:context id="{i}"><xbrli:entity><xbrli:segment>{d}</xbrli:segment></xbrli:entity><xbrli:period>'
            f'<xbrli:startDate>{year}-01-01</xbrli:startDate><xbrli:endDate>{year}-12-31</xbrli:endDate></xbrli:period></xbrli:context>')


def num(i, v):
    return f'<ix:nonFraction name="us-gaap:Revenues" contextRef="{i}" scale="6" unitRef="usd">{v}</ix:nonFraction>'


GEO, PROD, SEG = "srt:StatementGeographicalAxis", "srt:ProductOrServiceAxis", "us-gaap:StatementBusinessSegmentsAxis"


def filing(rows):
    c, n = ctx("t") + ctx("p", year=2024), num("t", "1,000") + num("p", "900")
    for k, (dims, v) in enumerate(rows):
        c, n = c + ctx(f"c{k}", dims), n + num(f"c{k}", v)
    return f"<html>{c}{n}</html>"


def test_overlapping_regions_are_not_counted_twice():
    mix = about.sales_mix(filing([([(GEO, "srt:AmericasMember")], 700), ([(GEO, "country:US")], 600), ([(GEO, "srt:EuropeMember")], 300)]))
    assert [(r["name"], r["share"]) for r in mix["region"]] == [("Americas", 0.7), ("Europe", 0.3)]


def test_us_only_gives_a_remainder():
    mix = about.sales_mix(filing([([(GEO, "country:US")], 600)]))
    assert [r["name"] for r in mix["region"]] == ["United States", "Outside the United States"]


def test_split_that_does_not_add_up_is_left_out():
    # 740 + 268 is close to 1,000 by chance, but another segment is missing from it
    mix = about.sales_mix(filing([([(SEG, f"x:{n}SegmentMember")], v) for n, v in (("One", 740), ("Two", 268), ("Three", 330))]))
    assert "segment" not in mix


def test_member_names():
    assert about._name("x:LatinAmericaSegmentMember") == "Latin America"
    assert about._name("aapl:IPhoneMember") == "iPhone"
    assert about._name("country:CN") == "China"


FILLER = "".join(f"<p>We review our plans for region number {w} with care and adjust them when conditions change during the year.</p>" for w in
                 "alpha bravo carbon delta echo fable gamma hotel india jolly kilo lemon mango nylon".split())
TEXT = f"""<p><b>Item 1. Business</b></p><p>Example Co. is a leading seller of garden tools in North America. We design and sell tools through stores and online.</p>
<p>We were founded in 1984 by two friends. At year end we operated 312 stores and sold products in 24 countries.</p>
<p>As of January 31, 2026, we had approximately 9,400 employees. Over 1,200 of our employees took part in training.</p>
<p>Our largest customer accounted for 14% of net sales.</p>{FILLER}<p><b>Item 1A. Risk Factors</b></p>"""


def test_profile_facts():
    p = about.profile(TEXT, "http://x")
    facts = {f["label"]: f["value"] for f in p["facts"]}
    assert facts == {"Locations": "312", "Countries": "24", "Employees": "9,400", "Founded": "1984"}
    assert p["about"][0]["text"].startswith("Example Co. is a leading seller")
    assert any("14%" in f["text"] for f in p["footprint"])


def test_every_industry_is_described():
    with TestClient(app) as c:
        rows = c.get("/api/industries").json()
        assert len(rows) == 78 and all(r["sector"] for r in rows)
        d = c.get(f"/api/industry/{rows[0]['id']}").json()
        assert d["what"] and d["drivers"] and d["watch"]
        assert c.get("/api/industry/999").status_code == 404
    assert "semiconductors" in about.summary_for(1046179)

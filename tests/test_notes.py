"""All filing text here is invented."""
from app import ai, notes

FORM = """<p>Item 5.02 Departure of Directors or Certain Officers</p>
<p>On May 4, 2026, Jo Park resigned as Chief Financial Officer of Example Corp. (the Company), effective June 1, 2026.</p>
<p>The Board of Directors appointed Lee Chan as interim Chief Financial Officer. Mr. Chan joined the Company in 2019 from another retailer.</p>
<p>Item 9.01 Exhibits</p><p>SIGNATURES</p>"""


def test_leadership_change():
    e = notes.read_event({"filed": "2026-05-05", "items": ["5.02", "9.01"]}, FORM, "http://x")
    assert len(e) == 1 and e[0]["kinds"] == ["Departure", "Appointment"]
    assert "Chief Financial Officer" in e[0]["roles"] and "2019" not in e[0]["text"]


def test_pay_only_filing_is_not_a_leadership_change():
    html = "<p>Item 5.02 Compensatory Arrangements</p><p>The committee approved cash awards for the named executive officers under the annual bonus plan.</p>"
    assert notes.read_event({"filed": "x", "items": ["5.02"]}, html, "u")[0]["kinds"] == ["Pay"]


def test_explanations_need_a_cause():
    paras = [{"t": "Net sales increased 6% to $4.1 billion, primarily due to higher traffic in our U.S. stores. Net sales were $4.1 billion in the year.", "h": "Results"},
             {"t": "As a percent of net sales, gross margin decreased 120 basis points due to higher tariffs on imported goods this year.", "h": ""}]
    got = {g["theme"]: [p["text"] for p in g["points"]] for g in notes.explanations(paras, "u")}
    assert len(got["Sales"]) == 1 and "U.S. stores" in got["Sales"][0]
    assert "tariffs" in got["Margins and product costs"][0]


def test_looking_ahead_skips_boilerplate():
    paras = [{"t": "We expect to open 25 stores in fiscal 2027 and invest $200 million. Forward-looking statements use words such as expect and anticipate in fiscal 2027.", "h": ""}]
    got = notes.looking_ahead(paras, "u")
    assert [g["theme"] for g in got] == ["Investment"] and len(got[0]["points"]) == 1


def test_guidance_and_quotes():
    html = """<p>"We finished the year with momentum in every region of the business," said Ana Ruiz, Chief Executive Officer.</p>
    <p><b>Fiscal 2027 Outlook</b></p><table><tr><td>Net revenue</td><td>$4.2 billion to $4.3 billion</td></tr></table>
    <p>The Company expects diluted earnings per share of $3.10 to $3.25.</p><p><b>Conference Call</b></p><p>A call will be held at 5 pm with 2 speakers.</p>"""
    assert [g["text"][:11] for g in notes.guidance(html, "u")] == ["Net revenue", "The Company"]
    assert notes.quotes(html, "u")[0]["who"] == "Ana Ruiz, Chief Executive Officer"


def test_ai_points_without_a_real_quote_are_dropped():
    passages = [{"text": "Net sales increased 6% due to higher traffic in our stores.", "url": "http://a"}]
    reply = '```json\n[{"point": "Sales rose 6%.", "quote": "net sales increased 6% due to higher traffic"}, {"point": "Sales will double.", "quote": "sales are expected to double next year"}]\n```'
    assert ai.check(reply, passages) == [{"text": "Sales rose 6%.", "url": "http://a"}]
    assert ai.check("no json here", passages) == []

"""All filing text here is invented."""
from app.textdiff import compare_filings, extract_sections, word_diff

FILL = "Our stores and website depend on many outside partners, and a failure by partner number {} could hurt results in ways we cannot predict today."


def filing(risks, mdna, toc=True):
    body = "".join(f"<div><span>{r}</span></div>" for r in risks)
    pad = "".join(f"<p>{FILL.format(w)}</p>" for w in "alpha bravo carbon delta echo fable gamma hotel india jolly kilo lemon mango nylon oscar panda quilt radio sugar tango".split())
    contents = "<table><tr><td>Item 1A.</td><td>Risk Factors</td></tr><tr><td>Item 1B.</td><td>Unresolved Staff Comments</td></tr></table>" if toc else ""
    return (f"<html><body><ix:header><p>hidden words</p></ix:header>{contents}"
            f"<p><b>Item 1A. Risk Factors</b></p>{body}{pad}<p><b>Item 1B. Unresolved Staff Comments</b></p>"
            f"<p><b>Item 7. Management's Discussion</b></p>{''.join(f'<p>{m}</p>' for m in mdna)}{pad}<p><b>Item 8. Financial Statements</b></p></body></html>")


OLD = filing(["We buy most fabric from two mills, and losing either mill could delay deliveries to customers.",
              "Our lease on the main warehouse ends soon and moving equipment would be slow and costly for everyone."],
             ["Sales grew 12% in fiscal 2024 because more customers visited our stores during the holiday season."])
NEW = filing(["New tariffs on imported goods raised our costs this year and may keep raising them next year.",
              "We buy most fabric from three mills in China, and losing any mill could delay deliveries to customers."],
             ["Sales grew 4% in fiscal 2025 because more customers visited our stores during the holiday season."])


def result():
    return compare_filings(extract_sections(NEW), extract_sections(OLD), "http://n", "http://o")


def test_sections_skip_contents_and_hidden_text():
    s = extract_sections(NEW)
    assert s["risk"][0]["t"].startswith("New tariffs") and len(s["risk"]) == 22
    assert "hidden" not in " ".join(p["t"] for p in s["risk"] + s["mdna"])


def test_labels():
    risk, mdna = result()["sections"]
    assert risk["counts"] == {"unchanged": 20, "figures": 0, "reworded": 1, "new": 1, "removed": 1}
    assert mdna["counts"]["figures"] == 1 and mdna["counts"]["unchanged"] == 20
    new = next(i for i in risk["items"] if i["kind"] == "new")
    assert new["topics"] == ["Tariffs and trade"] and new["url"].startswith("http://n#:~:text=New%20tariffs")


def test_moved_paragraph_is_not_a_change():
    a = extract_sections(OLD)
    b = {**a, "risk": a["risk"][::-1]}
    assert compare_filings(b, a, "n", "o")["sections"][0]["counts"]["unchanged"] == len(a["risk"])


def test_topic_counts():
    t = {x["topic"]: (x["ly"], x["now"]) for x in result()["topics"]}
    assert t["Tariffs and trade"] == (0, 1) and t["China"] == (0, 1)


def test_diff_rebuilds_both_versions():
    old, new = "we may close five stores in the west", "we will close nine stores in the east next year"
    d = word_diff(old, new)
    assert " ".join(t for k, t in d if k != "add") == old
    assert " ".join(t for k, t in d if k != "cut") == new


def test_missing_section():
    r = compare_filings({"risk": [], "mdna": []}, extract_sections(OLD), "n", "o")
    assert [s["found"] for s in r["sections"]] == [False, False]

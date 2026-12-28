import json
import re
from pathlib import Path

import pytest

from stillstand import geo, merge, ner_opus, register, site
from stillstand.parse import opening, roman

ROOT = Path(__file__).resolve().parents[1]
DOCS = ner_opus.jsonl(ROOT / "data" / "docs.jsonl")
NAMES = {r["id"]: r["names"] for r in ner_opus.jsonl(ROOT / "data" / "names.jsonl")}


@pytest.mark.parametrize("s,n", [("Xxv", 25), ("iiij", 4), ("xviij", 18), ("ix", 9)])
def test_roman(s, n):
    assert roman(s) == n


def test_opening():
    assert opening("Xxv. jan[uarii] 1681.")[:2] == (25, 1)
    assert opening("Warend citiert schlosser Feer") is None


def test_all_files_are_there():
    assert len(DOCS) == 921 == len({d["id"] for d in DOCS}) and len({d["parish"] for d in DOCS}) == 36
    assert all(d["url"].startswith("https://") for d in DOCS)
    assert all(-1 <= p["s"] < len(d["meetings"]) for d in DOCS for p in d["paras"])


def test_answer_without_end_is_thrown_away_and_names_must_stand_in_the_text():
    b = {"key": "k", "digest": "d", "paras": [(4, "Hanß Meyer und Hanß Meyer")]}
    row = "1\tPER\tHanß Meyer\tMeier, Hans\tm"
    assert ner_opus.parse(row, b) is None
    r = ner_opus.parse(f"{row}\n{row}\n1\tPER\tUli Frey\tFrei, Ulrich\nEND", b)
    assert [(n["p"], n["a"], n["b"]) for n in r["names"]] == [(4, 0, 10), (4, 15, 25)] and len(r["lost"]) == 1


def test_names_fit_the_text():
    text = {d["id"]: d["paras"] for d in DOCS}
    assert sum(map(len, NAMES.values())) > 40000
    for d, ns in NAMES.items():
        for n in ns:
            assert 0 <= n["a"] < n["b"] <= len(text[d][n["p"]]["t"]) and n["t"] in ("PER", "LOC", "ORG") and n["by"] in ("beide", "opus", "tagger")


def test_every_protocol_was_read_by_opus():
    done = {(r["key"], r["digest"]) for r in ner_opus.jsonl(ROOT / "ner" / "opus.jsonl")}
    assert all((b["key"], b["digest"]) in done for b in ner_opus.batches(DOCS))


def test_bare_name_goes_to_the_only_fitting_person():
    ns = [{"t": "PER", "n": n, "sex": "m"} for n in ("Meier, Hans", "Meier, ", "Frei, Uli", ", Uli", "Huber, ")]
    register.resolve(ns)
    assert [n.get("of") for n in ns] == ["Meier, Hans", "Meier, Hans", "Frei, Uli", "Frei, Uli", None]
    ns = [{"t": "PER", "n": n, "sex": "m"} for n in ("Meier, Hans", "Meier, Uli", "Meier, ")]
    register.resolve(ns)
    assert "of" not in ns[2]


def test_a_farm_is_taken_only_near_the_parish():
    c = lambda name, o, canton, lat: {"name": name, "o": o, "canton": canton, "lat": lat, "lon": 8.5, "id": None}
    assert geo.pick("Hof", [c("Hof", "gazetteer", "ZH", 47.9)], [(47.3, 8.5)]) is None
    assert geo.pick("Hof", [c("Hof", "gazetteer", "ZH", 47.31), c("Hof", "gazetteer", "ZH", 47.9)], [(47.3, 8.5)])[1] == "Siedlung"
    assert geo.pick("Hof", [c("Hof", "gazetteer", "ZH", 47.31), c("Hof", "gazetteer", "ZH", 47.35)], [(47.3, 8.5)]) is None


def test_paragraph_as_html():
    t = "<Hanß Meyer> kam [an] & gieng"
    h = site.text({"t": t, "pb": []}, [({"a": 1, "b": 11, "t": "PER", "n": "Meier, Hans"}, "x")])
    assert re.sub(r"<[^>]+>", "", h) == "Hanß Meyer kam [an] &amp; gieng" and h.count("<a ") == h.count("</a>") == 1


# ------------------------------------------------------------------ the built site

def test_site_is_complete():
    S = ROOT / "site"
    assert {p.stem for p in (S / "p").glob("*.html")} == {d["id"] for d in DOCS}
    for kind, f in (("personen", "personen"), ("orte", "orte")):
        reg = json.loads((ROOT / "data" / f"{f}.json").read_text())
        idx = json.loads((S / "r" / kind / "idx.json").read_text())
        assert {r[0] for r in idx} == set(reg)
        shards = {p.stem: set(json.loads(p.read_text())) for p in (S / "r" / kind).glob("*.json") if p.stem != "idx"}
        assert all(r[0] in shards[r[7]] for r in idx)


def test_links_from_the_protocols_reach_the_registers():
    have = {k: {r[0] for r in json.loads((ROOT / "site" / "r" / k / "idx.json").read_text())} for k in ("personen", "orte")}
    seen = 0
    for p in (ROOT / "site" / "p").glob("*.html"):
        for k, i in re.findall(r'href="\.\./r/(personen|orte)\.html#([^"]+)"', p.read_text()):
            assert i in have[k], (p.name, k, i)
            seen += 1
    assert seen > 30000


def test_text_of_the_site_is_the_text_of_the_source():
    for d in DOCS[::40]:
        h = (ROOT / "site" / "p" / f"{d['id']}.html").read_text()
        for i, p in enumerate(d["paras"]):
            m = re.search(rf'<p id="a{i}">(.*?)</p>', h, re.S)
            got = re.sub(r"<[^>]+>", "", re.sub(r'<span class="pg">.*?</span> ', "", m[1]))
            assert got == site.e(re.sub(r"[<>]", "", p["t"]))


def test_a_short_mention_is_not_put_inside_the_full_name():
    from stillstand.ner_opus import locate
    t = "Caspar Huber klagt, der Huber habe Hansen gesehen; das Ehegericht zu Zürich."
    first = (0, 12)
    assert locate(t, "Huber", 12, [first]) == 24
    assert locate(t, "Huber", 12, [first, (24, 29)]) == 7, "no free place left: inside the full name"
    org = (t.index("Ehegericht"), len(t) - 1)
    assert locate(t, "Zürich", org[1], [org]) == t.index("Zürich") and locate(t, "Meyer", 0, []) == -1

"""TEI of the Staatsarchiv → data/docs.jsonl, one record per annual protocol.

    python -m stillstand.parse <folder with eStPZH_XML> [<folder with the single files of the same Zenodo record>]

The transcription is not changed; only white space is reduced. A paragraph is {"t": text, "pb": [[offset, page]], "s": number of
the meeting}. «<…>» are marginal notes, «[…]» additions of the transcribers, as in the source. Meetings are found by rule: a
paragraph (after a marginal note) that opens with a date starts a new one. Its day and month are read where they are plain.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "data" / "docs.jsonl"
T = "{http://www.tei-c.org/ns/1.0}"
MONTHS = [
    (1, r"j[ae]n+(?:uar|er|uarii|ner)?\w*|jen+er\w*"), (2, r"feb\w*|horn\w*"), (3, r"m[aeä]r[tz]+\w*|mart\w*"), (4, r"apr\w*"),
    (5, r"ma[iyj]\w*|mey\w*"), (6, r"jun\w*|brach\w*"), (7, r"jul\w*|he[uüw]+m\w*"), (8, r"aug\w*|augst\w*"), (9, r"sept\w*|7br\w*|herb[st]*m\w*"),
    (10, r"oct\w*|okt\w*|8br\w*|we?in+m\w*"), (11, r"nov\w*|9br\w*|winterm\w*"), (12, r"dec\w*|dez\w*|10br\w*|xbr\w*|christm\w*")]
MONTH = "|".join(f"(?P<m{n}>{rx})" for n, rx in MONTHS)
WEEKDAY = r"(?:sonn?|mon|m[eä]n|zin|dien|mitt?|don|frey|sam|sab|dom|lun|mart|merc|jov|ven)\w*"
LEAD = rf"(?:(?:1[67]\d\d|\d\d(?=[\s,]+den)|h|actum|stillstand|stilstand|ehegaumer|anno|a[nno]*|ao|den|der|die|am|uff?|auff?|vff|an|dem|tags?|diem?|domin\w*|{WEEKDAY})[\s,.:]+)"
DATE = re.compile(rf"^(?:(?:still?st\w*|stillstahnd\w*|actum)\b[^.\d]{{0,60}}?\bden\s+|(?:{LEAD}){{0,6}})(?P<d>[0-3]?\d|[xvij]{{1,7}}(?=[.\s]))(?:\.|ten|den|sten|st|te|t|n)?\s*(?:tag\s+|dess?\s+|die\s+)*(?:{MONTH}|(?P<same>dit?t?o|eiusdem|ejusdem|huius|hujus|di[sß]+\b))?", re.I)


NAMED = re.compile(rf"^(?:in |im )?(?:{MONTH})[.:,]?\s+(?=den\b)", re.I)          # «Hornung. Den 5. tag …»


def plain(s: str) -> str:
    """Without marginal notes and brackets, for reading the date."""
    s = re.sub(r"<[^<>]*>", " ", s)
    return re.sub(r"\s+", " ", re.sub(r"[\[\]]", "", s)).strip()


def roman(s: str) -> int:
    """«Xxv», «iiij», «xviij»."""
    v = [{"i": 1, "j": 1, "v": 5, "x": 10}[c] for c in s.lower()]
    return sum(-a if a < b else a for a, b in zip(v, [*v[1:], 0]))


def opening(text: str) -> tuple[int, int | None, bool] | None:
    """(day, month or None, True where the text says «the same month») when the paragraph opens with a date."""
    head = (plain(text) or plain(text.replace("<", " ").replace(">", " ")))[:120]
    named = NAMED.match(head)
    m = DATE.match(head[named.end():] if named else head)
    if not m:
        return None
    day = int(m["d"]) if m["d"].isdigit() else roman(m["d"])
    if not 1 <= day <= 31:
        return None
    month = next((n for x in (m, named) if x for n, _ in MONTHS if x[f"m{n}"]), None)
    if month is None and (not m["d"].isdigit() or not m["same"]) and not re.match(r"den\b|stil", head, re.I):
        return None
    return day, month, bool(m["same"])


def sortkey(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def slug(name: str) -> str:
    s = unicodedata.normalize("NFC", name).removesuffix(".xml").removesuffix("_t")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ERKGA_", ""), ("_Stillstand", ""), ("_JP", "")):
        s = s.replace(a, b)
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()


def paragraph(p: ET.Element) -> tuple[str, list]:
    out, pbs = "", []

    def add(s):
        nonlocal out
        s = re.sub(r"\s+", " ", s or "")
        out += s.lstrip() if not out or out.endswith(" ") else s
    add(p.text)
    for c in p:
        if c.tag == T + "pb":
            pbs.append([len(out), c.get("n")])
        else:
            add("".join(c.itertext()))
        add(c.tail)
    end = len(out.rstrip())
    return out.rstrip(), [[min(a, end), n] for a, n in pbs]


def read(path: Path) -> dict:
    r = ET.parse(path).getroot()
    b = r.find(f".//{T}sourceDesc/{T}bibl")
    title, d = b.find(T + "title").text, b.find(T + "date")
    m = re.match(r"(.+?) \(([^)]+)\)(?::\s*)?(.*)", title)
    parish, organ, kind = m.groups()
    ys = sorted(int(y) for y in re.findall(r"\b1[67]\d\d\b", " ".join([*d.attrib.values(), d.text or ""])))
    ref, fig = b.find(T + "ref"), b.find(f"{T}figure/{T}graphic")
    resp = r.find(f".//{T}respStmt/{T}resp")
    paras, meetings, cur, month, year = [], [], -1, None, ys[0] if ys else None
    for p in r.findall(f".//{T}body/{T}p"):
        t, pb = paragraph(p)
        if not t:
            if pb:                                     # a page mark alone belongs to the next paragraph
                paras.append({"t": "", "pb": pb, "s": cur})
            continue
        if o := opening(t):
            day, mon, same = o
            before = meetings[-1]["day"] if meetings else 0
            month = mon or (month if same or day >= before else None)      # «Den 5.» after the 20th: the month is not said
            cur += 1
            y = next((int(x) for x in re.findall(r"\b(1[67]\d\d)\b", plain(t)[:70]) if ys and ys[0] - 1 <= int(x) <= ys[-1] + 1), year)
            meetings.append({"day": day, "month": month, "year": y, "sure": bool(mon)})
        paras.append({"t": t, "pb": pb, "s": cur})
    return {"id": slug(path.name), "file": path.name, "parish": parish, "organ": organ, "kind": kind or "Akten",
            "year": ys[0] if ys else None, "year_to": ys[-1] if ys and ys[-1] != ys[0] else None,
            "shelfmark": b.find(T + "ident").text, "url": ref.get("target") if ref is not None else None,
            "pdf": fig.get("url") if fig is not None else None, "transcript": "".join(resp.itertext()) if resp is not None else None,
            "meetings": meetings, "paras": paras}


def main() -> None:
    files = {unicodedata.normalize("NFC", f.name): f for d in sys.argv[1:] for f in sorted(Path(d).glob("*.xml"))}
    docs = [read(f) for _, f in sorted(files.items())]
    docs.sort(key=lambda d: (sortkey(d["parish"]), d["shelfmark"].split("(")[0], d["year"] or 0, d["id"]))
    assert len({d["id"] for d in docs}) == len(docs), [k for k, v in Counter(d["id"] for d in docs).items() if v > 1]
    DOCS.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in docs), encoding="utf-8")
    print(f"{len(docs)} protocols, {len({d['parish'] for d in docs})} parishes, {sum(len(d['meetings']) for d in docs)} meetings, "
          f"{sum(len(p['t']) for d in docs for p in d['paras'])} characters, without a year {sum(not d['year'] for d in docs)}")


if __name__ == "__main__":
    main()

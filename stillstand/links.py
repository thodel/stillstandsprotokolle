"""What a register entry is linked to → data/links.json {"personen": {id: [html]}, "stand": {…}}

    python -m stillstand.links [<checkout of vernetzte-vormoderne>]

Marriages from data/ehen.json; possible counterparts in the joint index Vernetzte Vormoderne from its links/person_edges.csv, read
from the checkout and kept in data/vv.json, so that the site can be built without it.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from .ehen import OUT as MARRIAGES
from .parse import ROOT
from .register import PERSONS

OUT, KEPT = ROOT / "data" / "links.json", ROOT / "data" / "vv.json"
VV = "https://thodel.github.io/vernetzte-vormoderne/person.html#"


def from_vv(repo: Path) -> dict:
    """{our id: [[grade, joint id, name, years, sources, evidence]]}"""
    joint = {}
    for x in (repo / "links" / "persons.jsonl").open(encoding="utf-8"):
        j = json.loads(x)
        joint[j["jid"]] = j
    out = defaultdict(list)
    for r in csv.DictReader((repo / "links" / "person_edges.csv").open(encoding="utf-8")):
        for me, jid in ((r["record_a"], r["b"]), (r["record_b"], r["a"])):
            if me.startswith("still:"):
                j = joint[jid]
                out[me.removeprefix("still:")].append([r["grade"], jid, j["label"], j["years"], j["sources"], r["evidence"]])
    return out


def main() -> None:
    from .site import e
    if len(sys.argv) > 1:
        KEPT.write_text(json.dumps(from_vv(Path(sys.argv[1]).expanduser()), ensure_ascii=False, indent=0), encoding="utf-8")
    P, wed = json.loads(PERSONS.read_text(encoding="utf-8")), json.loads(MARRIAGES.read_text(encoding="utf-8"))
    vv = json.loads(KEPT.read_text(encoding="utf-8")) if KEPT.exists() else {}
    turn = lambda n: " ".join(reversed(n.split(", ")))
    day = lambda d: ".".join(reversed([x.lstrip("0") or "0" for x in d.split(".")]))
    out = defaultdict(list)
    for i, rows in wed.items():
        for grade, date, man, wife, parish, url in rows if i in P else ():
            out[i].append(f"Heirat {e(day(date))} in {e(parish)}: {e(turn(man))} und {e(turn(wife))} (<a href=\"{e(url)}\">Ehedaten, Staatsarchiv</a>), {grade}")
    for i, rows in vv.items():
        for grade, jid, name, years, sources, _ in rows if i in P else ():
            span = "" if not years else f", {years[0]}" if years[0] == years[1] else f", {years[0]}–{years[1]}"
            out[i].append(f"Vernetzte Vormoderne: <a href=\"{VV}{e(jid)}\">{e(name)}</a>{span}, {e(grade)} dieselbe Person")
    st = {"ehen": sum(i in P for i in wed), "vv": sum(i in P for i in vv)}
    OUT.write_text(json.dumps({"personen": out, "stand": st}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(st)


if __name__ == "__main__":
    main()

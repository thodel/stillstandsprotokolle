"""Couples of the protocols in the Zürcher Ehedaten (Staatsarchiv des Kantons Zürich, doi:10.5281/zenodo.11191059, CC BY 4.0)
→ data/ehen.json {person id: [[grade, date, husband, wife, parish, url], …]}

    python -m stillstand.ehen <EDB_….csv>            # measure (with the counter-test) and write
    python -m stillstand.ehen <EDB_….csv> --sample   # some links to read

A register entry is linked to a marriage only where the protocol itself names the spouse and both given names and both family names
agree, the wedding fits the time of the mentions (from BEFORE years before the first to AFTER years after the last), and all entries
that fit are the same wedding. Grades: «wahrscheinlich» in a church of the same parish, «möglich» elsewhere in the canton (couples
often married in the wife's parish). The counter-test asks the same question with every couple's wife exchanged for that of another.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
from collections import Counter, defaultdict

from .parse import DOCS, ROOT
from .register import PERSONS, fold as plain, split

OUT = ROOT / "data" / "ehen.json"
BEFORE, AFTER = 45, 2
#: parishes whose name differs in the Ehedaten: ours -> theirs
SAME = {"Wangen-Brüttisellen": "Wangen"}


def fold(s: str) -> str:
    """Spelling of names evened out: Meyer = Meier, Frey = Frei, Müller = Muller, Wyss = Wiss."""
    s = plain(s).replace(" ", "")
    for a, b in (("tz", "z"), ("th", "t"), ("ck", "k"), ("dt", "t"), ("ph", "f"), ("y", "i"), ("j", "i"), ("v", "f"), ("c", "k")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def given(s: str) -> tuple[str, ...]:
    return tuple(fold(x) for x in s.split())


def alike(a: tuple, b: tuple) -> bool:
    """«Hans» fits «Hans Jakob»; «Hans Jakob» does not fit «Hans Ulrich»."""
    n = min(len(a), len(b))
    return n > 0 and a[:n] == b[:n]


def load(path) -> dict:
    by = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            y = int(r["Datum_Von"][:4])
            if 1580 <= y <= 1715:
                by[fold(r["Nachname_Mann"]), fold(r["Nachname_Frau"])].append(
                    (y, given(r["Vorname_Mann"]), given(r["Vorname_Frau"]), r["Kirchgemeinde"], r))
    return by


def couples(P: dict) -> list[tuple]:
    out = []
    for i, x in P.items():
        for s in x["spouses"]:
            me, other = split(x["name"]), split(s)
            if x["sex"] in ("m", "f"):
                man, wife = (me, other) if x["sex"] == "m" else (other, me)
                out.append((i, man, wife, x["years"], x["parish"]))
    return out


def find(by: dict, man, wife, years, parish) -> tuple[str, list] | None:
    hit = [m for m in by.get((fold(man[0]), fold(wife[0])), ()) if years[0] - BEFORE <= m[0] <= years[1] + AFTER
           and alike(given(man[1]), m[1]) and alike(given(wife[1]), m[2])]
    here = [m for m in hit if m[3] == SAME.get(parish, parish)]
    for grade, ms in (("wahrscheinlich", here), ("möglich", hit)):
        if ms:                                                 # one wedding can stand in two books, some days apart
            return (grade, ms) if max(m[0] for m in ms) - min(m[0] for m in ms) <= 1 and len({m[1:3] for m in ms}) == 1 else None
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--sample", action="store_true")
    a = ap.parse_args()
    P, by = json.loads(PERSONS.read_text(encoding="utf-8")), load(a.csv)
    known = {m[3] for ms in by.values() for m in ms}
    print("parishes not in the Ehedaten:", sorted({p for p in (SAME.get(x["parish"], x["parish"]) for x in P.values()) if p not in known}))
    cs = couples(P)
    out, st = defaultdict(list), Counter()
    for i, man, wife, years, parish in cs:
        if g := find(by, man, wife, years, parish):
            st[g[0]] += 1
            rows = [[g[0], m[4]["Datum"], f"{m[4]['Nachname_Mann']}, {m[4]['Vorname_Mann']}", f"{m[4]['Nachname_Frau']}, {m[4]['Vorname_Frau']}",
                        m[3], m[4]["Webseite"]] for m in sorted(g[1], key=lambda m: m[4]["Datum"])]
            out[i] += [r for r in rows if r not in out[i]]
    rng, false = random.Random(1), Counter()
    for _ in range(5):
        wives = [(c[2], c[3]) for c in cs]
        rng.shuffle(wives)
        for (_, man, wife, years, parish), (w, _y) in zip(cs, wives):
            if w != wife and (g := find(by, man, w, years, parish)):
                false[g[0]] += 1
    print(len(cs), "couples;", dict(st), "; counter-test with other wives, mean of 5:", {k: v / 5 for k, v in false.items()})
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    if a.sample:
        for i in random.Random(2).sample(sorted(out), 25):
            print(P[i]["name"], P[i]["parish"], P[i]["years"], P[i]["roles"][:2], P[i]["homes"][:2], "×", P[i]["spouses"], "→", *[r[:5] for r in out[i]])


if __name__ == "__main__":
    main()

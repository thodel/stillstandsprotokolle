"""The registers of persons and places → data/personen.json, data/orte.json

    python -m stillstand.register

A person entry gathers the mentions of one name (family name and given name) in one parish. Mentions more than GAP years apart
make two entries. An entry can still stand for several people of the same name; the register says so. A bare family or given name is
counted to an entry only when the same protocol names exactly one person it fits; the others stay in the text without an entry.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict

from .ner_opus import jsonl
from .parse import DOCS, ROOT

NAMES, PERSONS, PLACES = ROOT / "data" / "names.jsonl", ROOT / "data" / "personen.json", ROOT / "data" / "orte.json"
GAP = 25


def fold(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", (s or "").replace("ß", "ss")) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z]+", " ", s).strip()


def split(n: str) -> tuple[str, str]:
    last, _, first = (n or "").partition(",")
    return last.strip(), first.strip()


def slug(*parts) -> str:
    return "-".join(re.sub(r"[^a-z0-9]+", "-", fold(p) if not str(p).isdigit() else str(p)).strip("-") for p in parts if p)


def best(values) -> str | None:
    c = Counter(v for v in values if v)
    return c.most_common(1)[0][0] if c else None


def resolve(names: list[dict]) -> None:
    """Give a bare family or given name of a protocol its full name, where only one full name there fits (`of`)."""
    full = {(split(n["n"]), n.get("sex")) for n in names if n["t"] == "PER" and all(split(n["n"]))}
    for n in names:
        if n["t"] != "PER":
            continue
        last, first = split(n["n"])
        if last and first:
            n["of"] = f"{last}, {first}"
        elif last or first:
            fit = {f for f, sex in full if (fold(f[0]) == fold(last) if last else fold(f[1]) == fold(first)) and n.get("sex") in (None, sex)}
            if len(fit) == 1:
                n["of"], n["guess"] = ", ".join(next(iter(fit))), True


def persons(docs: list[dict], names: dict) -> tuple[dict, dict]:
    group = defaultdict(list)
    for d in docs:
        ns = names.get(d["id"], [])
        resolve(ns)
        for i, n in enumerate(ns):
            if n.get("of"):
                last, first = split(n["of"])
                group[d["parish"], fold(last), fold(first)].append((d["year"], d["id"], i, n))
    out, where, taken = {}, {}, Counter()
    for (parish, *_), ms in sorted(group.items()):
        ms.sort(key=lambda m: (m[0], m[1], m[2]))
        runs = [[ms[0]]]
        for m in ms[1:]:
            runs[-1].append(m) if m[0] - runs[-1][-1][0] <= GAP else runs.append([m])
        for run in runs:
            name = best(m[3]["of"] for m in run)
            pid = slug(parish, *split(name), run[0][0])
            taken[pid] += 1
            if taken[pid] > 1:
                pid += f"-{taken[pid]}"
            f = lambda k: [v for v, _ in Counter(m[3][k] for m in run if m[3].get(k)).most_common(6)]
            out[pid] = {"name": name, "parish": parish, "sex": best(m[3].get("sex") for m in run), "years": [run[0][0], run[-1][0]], "n": len(run),
                        "roles": f("role"), "homes": f("home"), "spouses": [s for s in f("spouse") if all(split(s))],
                        "docs": list(dict.fromkeys(m[1] for m in run))}
            for m in run:
                where[m[1], m[2]] = pid
    return out, where


def places(docs: list[dict], names: dict) -> dict:
    group = defaultdict(list)
    for d in docs:
        for n in names.get(d["id"], []):
            if n["t"] == "LOC" and n["n"]:
                group[fold(n["n"])].append((n["n"], d["id"], d["parish"], d["year"]))
    out = {}
    for k, ms in sorted(group.items()):
        if k:
            out[slug(k)] = {"name": best(m[0] for m in ms), "n": len(ms), "years": [min(m[3] for m in ms), max(m[3] for m in ms)],
                            "parishes": [p for p, _ in Counter(m[2] for m in ms).most_common()], "docs": list(dict.fromkeys(m[1] for m in ms))}
    return out


def main() -> None:
    docs, names = jsonl(DOCS), {r["id"]: r["names"] for r in jsonl(NAMES)}
    P, where = persons(docs, names)
    L = places(docs, names)
    spelled = defaultdict(Counter)
    text = {d["id"]: d["paras"] for d in docs}
    for d, ns in names.items():
        for i, n in enumerate(ns):
            s = re.sub(r"\s+", " ", re.sub(r"[\[\]<>]", "", text[d][n["p"]]["t"][n["a"]:n["b"]]))
            if (d, i) in where and not n.get("guess"):
                spelled["p", where[d, i]][s] += 1
            elif n["t"] == "LOC" and slug(fold(n["n"])) in L:
                spelled["l", slug(fold(n["n"]))][s] += 1
    for k, reg in (("p", P), ("l", L)):
        for i, x in reg.items():
            x["forms"] = [s for s, _ in spelled[k, i].most_common(8)]
    PERSONS.write_text(json.dumps(P, ensure_ascii=False, indent=0), encoding="utf-8")
    PLACES.write_text(json.dumps(L, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(P), "persons,", len(L), "places,", sum(p["n"] for p in P.values()), "of", sum(n["t"] == "PER" for ns in names.values() for n in ns), "mentions of persons have an entry")


if __name__ == "__main__":
    main()

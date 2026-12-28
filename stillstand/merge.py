"""Opus and our own tagger brought together → data/names.jsonl, ner/vergleich.json

    python -m stillstand.merge compare   # how far the two agree
    python -m stillstand.merge ask       # names only the tagger has: second look by Opus, with the words around → ner/zweiter_blick.jsonl
    python -m stillstand.merge build

Opus is the basis: it also gives the modern form, sex, office, residence and spouse. ``by`` says who found a name: ``beide`` (they
overlap, same class), ``opus``, ``tagger`` (only the tagger, confirmed in the second look). Where the classes differ, Opus's stands
and ``tagger_t`` holds the other.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from .ner_opus import MODEL, SYS, jsonl
from .parse import DOCS, ROOT

OPUS, FLAIR, SECOND = (ROOT / "ner" / f for f in ("opus.jsonl", "flair.jsonl", "zweiter_blick.jsonl"))
NAMES, REPORT = ROOT / "data" / "names.jsonl", ROOT / "ner" / "vergleich.json"
MIN = 0.8
PER_CALL = 80
ASK = """Each numbered passage comes from the minutes of a 17th-century parish board near Zurich. Decide what the words in [[ ]] are there:
PER (a named person: given name, family name or byname; not a bare office, trade or kinship word, not God or a biblical person), LOC (a named settlement, farm, house, region, river, field), ORG (a named monastery, court, council, guild, corporation), NONE (none of these, or only part of a common phrase).
One line per passage: number<tab>class<tab>normalised form (PER: «Family name, Given name», modern spelling, family name in its male form, unknown part empty; LOC and ORG: modern name; empty for NONE or if unsure)<tab>m or f for PER. No other text."""


def load() -> tuple[dict, dict, dict]:
    docs = {d["id"]: d for d in jsonl(DOCS)}
    opus, flair = defaultdict(list), defaultdict(list)
    for r in jsonl(OPUS):
        for n in r["names"]:
            opus[r["key"].split("#")[0], n["p"]].append(n)
    for r in jsonl(FLAIR):
        flair[r["id"], r["p"]] += r["names"]
    return docs, opus, flair


def overlap(x: dict, ys: list[dict]) -> list[dict]:
    return [y for y in ys if y["a"] < x["b"] and x["a"] < y["b"]]


def compare() -> dict:
    docs, opus, flair = load()
    st = {t: Counter() for t in ("PER", "LOC", "ORG")}
    for k in opus.keys() | flair.keys():
        for n in opus[k]:
            hit = overlap(n, flair[k])
            st[n["t"]]["opus"] += 1
            st[n["t"]]["gleich" if any(h["t"] == n["t"] and (h["a"], h["b"]) == (n["a"], n["b"]) for h in hit) else
                       "andere Grenzen" if any(h["t"] == n["t"] for h in hit) else "andere Klasse" if hit else "nur Opus"] += 1
        for n in flair[k]:
            st[n["t"]]["tagger"] += 1
            if not overlap(n, opus[k]):
                st[n["t"]]["nur Tagger"] += 1
                st[n["t"]]["nur Tagger, sicher"] += n["s"] >= MIN
    out = {t: dict(c) for t, c in st.items()}
    REPORT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def only_tagger() -> list[dict]:
    docs, opus, flair = load()
    return [{"id": d, "p": p, **n} for (d, p), ns in sorted(flair.items()) for n in ns if n["s"] >= MIN and not overlap(n, opus[d, p])]


def ask() -> None:
    docs = {d["id"]: d for d in jsonl(DOCS)}
    done = {(r["id"], r["p"], r["a"], r["b"]) for r in jsonl(SECOND)}
    todo = [c for c in only_tagger() if (c["id"], c["p"], c["a"], c["b"]) not in done]
    calls, lock, st = [todo[i:i + PER_CALL] for i in range(0, len(todo), PER_CALL)], Lock(), Counter()
    print(len(todo), "passages in", len(calls), "calls", flush=True)

    def passage(c):
        t = docs[c["id"]]["paras"][c["p"]]["t"]
        return f"{t[max(0, c['a'] - 160):c['a']]}[[{t[c['a']:c['b']]}]]{t[c['b']:c['b'] + 120]}"

    def work(part):
        if st["row"] >= 4:
            return
        msg = ASK + "\n\n" + "\n".join(f"{i} {passage(c)}" for i, c in enumerate(part, 1))
        with tempfile.TemporaryDirectory() as tmp:
            try:
                r = subprocess.run(["claude", "-p", "--model", MODEL, "--effort", "low", "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                                    "--setting-sources", "", "--system-prompt", SYS, "--output-format", "json"], input=msg, capture_output=True, text=True, cwd=tmp, timeout=600)
                d = json.loads(r.stdout)
                ok = not d.get("is_error") and set(d["modelUsage"]) == {MODEL}
            except (subprocess.TimeoutExpired, json.JSONDecodeError, KeyError):
                ok = False
        with lock:
            if not ok:
                st["fail"] += 1
                st["row"] += 1
                return
            st["row"] = 0
            with SECOND.open("a", encoding="utf-8") as fh:
                for line in d["result"].splitlines():
                    w = [x.strip() for x in line.split("\t")] + ["", "", ""]
                    if w[0].isdigit() and 1 <= int(w[0]) <= len(part) and w[1] in ("PER", "LOC", "ORG", "NONE"):
                        c = part[int(w[0]) - 1]
                        fh.write(json.dumps({**{k: c[k] for k in ("id", "p", "a", "b")}, "t": w[1], "n": w[2], "sex": w[3]}, ensure_ascii=False) + "\n")
                        st[w[1]] += 1
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(work, calls))
    print(dict(st))


def build() -> None:
    docs, opus, flair = load()
    second = {(r["id"], r["p"], r["a"], r["b"]): r for r in jsonl(SECOND)}
    st, out = Counter(), defaultdict(list)
    for (d, p), ns in opus.items():
        last = -1
        for n in sorted(ns, key=lambda n: (n["a"], -n["b"])):
            if n["a"] < last:                                    # a name inside a name («Müller im Hof»): the longer one stands
                st["in einem anderen"] += 1
                continue
            last = n["b"]
            hit = overlap(n, flair[d, p])
            by = "beide" if any(h["t"] == n["t"] for h in hit) else "opus"
            st[by] += 1
            out[d].append({**n, "by": by, **({"tagger_t": hit[0]["t"]} if hit and by == "opus" else {})})
    for c in only_tagger():
        r = second.get((c["id"], c["p"], c["a"], c["b"]))
        if r and r["t"] != "NONE":
            st["tagger"] += 1
            out[c["id"]].append({"p": c["p"], "a": c["a"], "b": c["b"], "t": r["t"], "n": r["n"], **({"sex": r["sex"]} if r["sex"] in ("m", "f") else {}), "by": "tagger"})
        elif r:
            st["nur Tagger, verworfen"] += 1
    with NAMES.open("w", encoding="utf-8") as fh:
        for d in docs:
            if out[d]:
                fh.write(json.dumps({"id": d, "names": sorted(out[d], key=lambda n: (n["p"], n["a"]))}, ensure_ascii=False) + "\n")
    print(dict(st))


if __name__ == "__main__":
    r = {"compare": compare, "ask": ask, "build": build}[sys.argv[1]]()
    if r:
        print(json.dumps(r, ensure_ascii=False, indent=1))

"""Names in the protocols with Claude Opus 5.6 (text only) → ner/opus.jsonl

    python -m stillstand.ner_opus --limit 6 --shuffle     # a sample of calls
    python -m stillstand.ner_opus                         # everything not done yet (can be stopped and started again)

The paragraphs of one annual protocol go together into one ``claude -p`` call, up to SIZE characters. The model copies the words
of the text; a name counts only where these words stand in that paragraph (or the one next to it), the others are kept in
``lost``. An answer without the closing END is thrown away. One line per call: {"key": "<doc>#<first paragraph>", "digest", "names":
[{"p", "a", "b", "t", "n", "sex", "role", "home", "spouse"}], "lost"}; p is the paragraph, a and b the characters.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from .parse import DOCS, ROOT

OUT = ROOT / "ner" / "opus.jsonl"
MODEL = "claude-opus-5-6"
SIZE = 14000
SYS = "You annotate named entities in the minutes of 17th-century parish boards in the territory of Zurich (Zürcher Stillstandsprotokolle, Early New High German)."
RULE = """Below are the numbered paragraphs of one annual protocol. [..] are additions of the transcribers, <..> marginal notes.
List every occurrence of every named entity, in the order of the text.
Classes:
PER  a named person: given name, family name, byname; include the family name in its female form (Müllerin), leave out title, office and kinship word. A bare office, trade or kinship word without a name is no PER, nor are God and biblical persons, nor saints in the name of a day or church.
LOC  a named settlement, farm, house, region, river, wood, field.
ORG  a named monastery, court, council, guild, corporation or foundation. The board itself (Stillstand) and bare «kirche», «gmeind», «ehgricht» are no ORG.
One line per occurrence, tab-separated, no header, trailing empty columns may be left out:
paragraph number, class, exact text as printed (copy it with brackets and spelling), normalised form, and only for PER: sex (m/f), office or trade in modern German, place of residence or origin if the text gives one (modern spelling), husband or wife if the text names one («Family name, Given name»).
Normalised form: PER as «Family name, Given name» in modern spelling, the family name in its male form (Müllerin → Müller; Hanß Jagli → Hans Jakob, Baschli → Sebastian, Rägeli → Regula, Heini → Heinrich, Uli → Ulrich); an unknown part stays empty («, Anna» or «Müller, »). A wife called after her husband only by his name is no entry of her own. LOC and ORG as the modern Swiss name; empty if unsure.
After the last entity write one line: END
No other text."""


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def jsonl(p) -> list[dict]:
    return [json.loads(x) for x in p.open(encoding="utf-8")] if p.exists() else []


def batches(docs: list[dict]) -> list[dict]:
    out = []
    for d in docs:
        cur, size = [], 0
        for i, p in enumerate(d["paras"]):
            if not p["t"]:
                continue
            if cur and size + len(p["t"]) > SIZE:
                out.append((d, cur))
                cur, size = [], 0
            cur.append((i, p["t"]))
            size += len(p["t"])
        if cur:
            out.append((d, cur))
    return [{"key": f"{d['id']}#{ps[0][0]}", "digest": digest("\n".join(t for _, t in ps)), "paras": ps,
             "head": f"{d['parish']}, {d['organ']}, {d['kind']} {d['year']}"} for d, ps in out]


def locate(text: str, words: str, after: int, taken: list[tuple[int, int]]) -> int:
    """Where this mention stands, -1 if nowhere. The model lists the names in the order of the text, so «Huber» after «Caspar Huber»
    is the next Huber, not the one inside the full name: first a free place behind the last name, then any free place, and only then
    one inside another name («Zürich» in «Ehegericht zu Zürich»). The start of a word goes before the middle of one."""
    spots = [m.start() for m in re.finditer(f"(?={re.escape(words)})", text)]
    inside = lambda c: any(a < c + len(words) and c < b for a, b in taken)
    best = min(spots, key=lambda c: ((c, c + len(words)) in taken, inside(c), c > 0 and text[c - 1].isalpha(), c < after, c), default=-1)
    return best


def parse(answer: str, batch: dict) -> dict | None:
    """None when the answer is not complete."""
    rows = [x.rstrip("\r") for x in answer.strip().splitlines()]
    if not rows or rows[-1].strip() != "END":
        return None
    ps, names, lost, taken = batch["paras"], [], [], defaultdict(list)
    for raw in rows[:-1]:
        w = [x.strip() for x in raw.split("\t")]
        if len(w) < 3 or not w[0].isdigit() or w[1] not in ("PER", "LOC", "ORG") or not w[2]:
            if raw.strip():
                lost.append(w)
            continue
        k = int(w[0]) - 1
        for j in (k, k + 1, k - 1):
            if not 0 <= j < len(ps):
                continue
            c = locate(ps[j][1], w[2], taken[j][-1][1] if taken[j] else 0, taken[j])
            if c >= 0:
                taken[j].append((c, c + len(w[2])))
                w += [""] * (8 - len(w))
                n = {"p": ps[j][0], "a": c, "b": c + len(w[2]), "t": w[1], "n": w[3]}
                if w[1] == "PER":
                    n |= {f: v for f, v in zip(("sex", "role", "home", "spouse"), w[4:8]) if v}
                names.append(n)
                break
        else:
            lost.append(w)
    return {"key": batch["key"], "digest": batch["digest"], "model": MODEL, "names": names, **({"lost": lost} if lost else {})}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--shuffle", action="store_true")
    ap.add_argument("--parallel", type=int, default=8)
    a = ap.parse_args()
    OUT.parent.mkdir(exist_ok=True)
    done = {(r["key"], r["digest"]) for r in jsonl(OUT)}
    todo = [b for b in batches(jsonl(DOCS)) if (b["key"], b["digest"]) not in done]
    if a.shuffle:
        random.Random(1).shuffle(todo)
    todo = todo[:a.limit]
    print(f"{len(todo)} calls, {sum(len(t) for b in todo for _, t in b['paras'])} characters", flush=True)
    lock, st, use, t0 = threading.Lock(), Counter(), Counter(), time.time()

    def work(b: dict) -> None:
        if st["row"] >= 6:                                        # six failures in a row: something is wrong, stop asking
            return
        msg = f"{RULE}\n\n## {b['head']}\n" + "\n".join(f"{i} {t}" for i, (_, t) in enumerate(b["paras"], 1))
        with tempfile.TemporaryDirectory() as tmp:
            try:
                r = subprocess.run(["claude", "-p", "--model", MODEL, "--effort", "low", "--tools", "", "--strict-mcp-config",
                                    "--disable-slash-commands", "--setting-sources", "", "--system-prompt", SYS,
                                    "--output-format", "json"], input=msg, capture_output=True, text=True, cwd=tmp, timeout=900)
                d = json.loads(r.stdout)
                rec = parse(d["result"], b) if not d.get("is_error") and set(d["modelUsage"]) == {MODEL} else None
            except (subprocess.TimeoutExpired, json.JSONDecodeError, KeyError) as x:
                d, rec = {"result": repr(x)}, None
        with lock:
            use["usd"] += d.get("total_cost_usd", 0)
            use["out"] += d.get("usage", {}).get("output_tokens", 0)
            if rec is None:
                st["fail"] += 1
                st["row"] += 1
                print("  FAILED", b["key"], str(d.get("result"))[-200:], flush=True)
                return
            st["row"] = 0
            with OUT.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            st["calls"] += 1
            st["names"] += len(rec["names"])
            st["lost"] += len(rec.get("lost", []))
            if st["calls"] % 25 == 0 or st["calls"] == len(todo):
                print(f"{time.strftime('%H:%M:%S')} {st['calls']}/{len(todo)}, {st['names']} names, {st['lost']} lost, "
                      f"{st['fail']} failed, {use['out']} tokens out, {use['usd']:.2f} USD, {time.time() - t0:.0f} s", flush=True)

    with ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(work, todo))
    print(dict(st), dict(use), flush=True)
    raise SystemExit(1 if st["fail"] else 0)


if __name__ == "__main__":
    main()

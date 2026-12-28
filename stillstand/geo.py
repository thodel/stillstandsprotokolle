"""Coordinates for the register of places, from swisstopo's public place search → data/orte_geo.json

    python -m stillstand.geo          # asks for the names not in the cache yet (ner/orte_cache.jsonl)

Only the whole name counts (gg25 municipalities, settlement names of the gazetteer), only in Switzerland, and a place is taken only
if one candidate is left by the first rule that finds any:
  Gemeinde    a municipality of the canton of Zurich
  Siedlung    the one settlement within NEAR km of the parishes that name it most (many farms share a name: then none is taken)
  Gemeinde CH the only municipality of that name in Switzerland, and no settlement of the name in the canton of Zurich
It is a proposal on a name a machine read; the rule stands with the place.
"""
from __future__ import annotations

import html
import json
import math
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .ner_opus import jsonl
from .parse import ROOT
from .register import PLACES, fold

CACHE, OUT = ROOT / "ner" / "orte_cache.jsonl", ROOT / "data" / "orte_geo.json"
API = "https://api3.geo.admin.ch/rest/services/api/SearchServer"
NEAR = 8
# municipalities far off whose names are common words or farms, or streets of Zurich, in these protocols
NOT_ABROAD = {"buhl", "laufen", "niederdorf", "rumlingen", "speicher", "teufen", "thal"}
PARISH = {"Laufen": "Laufen-Uhwiesen"}


def search(name: str) -> list[dict]:
    q = urllib.parse.urlencode({"searchText": name, "type": "locations", "origins": "gg25,gazetteer", "sr": "4326", "limit": "30"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "stillstand-places"}), timeout=30) as r:
                res = json.loads(r.read()).get("results") or []
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
    out = []
    for a in (x["attrs"] for x in res):
        label = html.unescape(a.get("label") or "")
        if a.get("origin") == "gazetteer" and a.get("objectclass") != "TLM_SIEDLUNGSNAME":
            continue
        bold, canton = re.search(r"<b>(.*?)</b>", label), re.search(r"\(([A-Z]{2})\)", label)
        out.append({"o": a["origin"], "name": re.sub(r"\s*\([A-Z]{2}\)\s*$", "", bold[1] if bold else "").strip(), "canton": canton[1] if canton else "",
                    "lat": a.get("lat"), "lon": a.get("lon"), "id": a.get("featureId")})
    return out


def km(a, b) -> float:
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371 * math.hypot(x, math.radians(b[0] - a[0]))


def pick(name: str, cands: list[dict], homes: list[tuple[float, float]]) -> tuple[dict, str] | None:
    """homes: the churches of the parishes that name the place, most mentions first."""
    bare = lambda s: fold(re.sub(r"\s*\(.*\)$| b\. .*$| [A-Z]{2}$", "", s))           # «Ottikon (Gossau ZH)», «Ottikon b. Kemptthal», «Arni AG»
    cs = [c for c in cands if fold(name) in (fold(c["name"]), bare(c["name"])) and c["lat"] and not str(c["id"] or "").startswith("9")]   # 9…: lakes
    towns, farms = ([c for c in cs if c["o"] == o] for o in ("gg25", "gazetteer"))
    zh = [c for c in towns if c["canton"] == "ZH"]
    if len(zh) == 1:
        return zh[0], "Gemeinde"
    near = [c for c in farms if any(km((c["lat"], c["lon"]), h) <= NEAR for h in homes[:3])]
    if near:
        return (near[0], "Siedlung") if all(km((c["lat"], c["lon"]), (near[0]["lat"], near[0]["lon"])) < .7 for c in near) else None
    if len(towns) == 1 and fold(name) not in NOT_ABROAD and not any(c["canton"] == "ZH" for c in farms):
        return towns[0], "Gemeinde CH"
    return None


def main() -> None:
    L = json.loads(PLACES.read_text(encoding="utf-8"))
    have = {r["q"]: r["r"] for r in jsonl(CACHE)}
    parishes = {p for x in L.values() for p in x["parishes"]}
    todo = sorted(({x["name"] for x in L.values()} | parishes | set(PARISH.values())) - set(have))
    with CACHE.open("a", encoding="utf-8") as fh, ThreadPoolExecutor(4) as ex:
        for q, r in zip(todo, ex.map(search, todo)):
            have[q] = r
            fh.write(json.dumps({"q": q, "r": r}, ensure_ascii=False) + "\n")
    church = {p: (g[0]["lat"], g[0]["lon"]) for p in parishes if (g := pick(PARISH.get(p, p), have[PARISH.get(p, p)], []))}
    out = {}
    for i, x in L.items():
        if g := pick(x["name"], have[x["name"]], [church[p] for p in x["parishes"] if p in church]):
            out[i] = {"lat": round(g[0]["lat"], 5), "lon": round(g[0]["lon"], 5), "canton": g[0]["canton"], "rule": g[1]}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(todo), "asked;", len(out), "of", len(L), "places have coordinates; parishes without:", sorted(parishes - set(church)))


if __name__ == "__main__":
    main()

"""The static website (GitHub Pages) in the frame of ssrq_print → site/

  index.html            parishes, years covered      g/<parish>.html     the protocols of a parish
  p/<id>.html           one annual protocol          r/personen.html, r/orte.html   registers (r/<kind>/idx.json, <shard>.json)
  s/suche.html          full text                    daten.html          source, licence, method, limits

    python -m stillstand.site
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import unicodedata
from collections import Counter, defaultdict

from .ner_opus import jsonl
from .parse import DOCS, ROOT
from .register import NAMES, PERSONS, PLACES, fold as key_of, slug

ASSETS, OUT = ROOT / "stillstand" / "site_assets", ROOT / "site"
LINKS, GEO = ROOT / "data" / "links.json", ROOT / "data" / "orte_geo.json"
RULE = {"Gemeinde": "Zürcher Gemeinde", "Siedlung": "Siedlung in der Nähe der nennenden Gemeinden", "Gemeinde CH": "einzige Gemeinde dieses Namens"}
BUILD = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(ASSETS.glob("*.*")))).hexdigest()[:10]
SITE = "https://thodel.github.io/stillstandsprotokolle/"
TITLE = "Zürcher Stillstandsprotokolle"
DATASET = "https://opendata.swiss/de/dataset/zurcher-stillstandsprotokolle-des-17-jahrhunderts"
DOI = "https://doi.org/10.5281/zenodo.3985144"
BY_SA = "https://creativecommons.org/licenses/by-sa/4.0/deed.de"
VV = "https://thodel.github.io/vernetzte-vormoderne/"
EHEN = "https://opendata.swiss/de/dataset/ehedaten-kanton-zurich-16-bis-18-jahrhundert"
EHEPROBE = "Gegenprobe: Vertauscht man die Frauen der Paare, findet dieselbe Suche in der eigenen Gemeinde noch 1,6 statt 671 Heiraten, anderswo 12,6 statt 123. Von den «möglichen» ist also etwa jede zehnte Zufall."
REPO = "https://github.com/thodel/stillstandsprotokolle"
NAV = [("index.html", "Gemeinden"), ("r/personen.html", "Personen"), ("r/orte.html", "Orte"), ("s/suche.html", "Suche"), ("daten.html", "Daten und Rechte")]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
PACK = {"ensure_ascii": False, "separators": (",", ":")}
CHUNK = 60


def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def num(n: int) -> str:
    return f"{n:,}".replace(",", "'")


def fold(s: str) -> str:
    """The same folding as in still.js."""
    s = s.replace("ß", "ss").replace("æ", "ae").replace("Æ", "Ae").replace("œ", "oe").replace("Œ", "Oe")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


def write(rel: str, text: str) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def dump(rel: str, data) -> None:
    write(rel, json.dumps(data, **PACK))


def page(title: str, body: str, depth: int = 0, crumbs=(), canonical: str = "") -> str:
    up = "../" * depth
    nav = " › ".join(f'<a href="{up}{h}">{e(t)}</a>' if h else e(t) for t, h in crumbs)
    links = "".join(f'<a href="{up}{h}">{e(t)}</a>' for h, t in NAV)
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} · {TITLE}</title>
<link rel="stylesheet" href="{up}assets/vs-base.css?v={BUILD}"><link rel="stylesheet" href="{up}assets/style.css?v={BUILD}">
<link rel="stylesheet" href="{up}assets/still.css?v={BUILD}"><link rel="canonical" href="{SITE}{canonical}"></head>
<body><header class="top"><div class="wrap row">
<a class="brand" href="{up}index.html">{TITLE} <span class="accent">des 17. Jahrhunderts</span></a>
<span class="tagline">Kirche, Schule, Armut und Sitten in den Zürcher Gemeinden</span>
<span class="badge-alpha">Demonstrator</span></div>
<div class="band"><nav class="wrap">{links}</nav></div></header>
<main class="wrap">{f'<p class="crumbs">{nav}</p>' if nav else ''}{body}</main>
<footer class="foot"><div class="wrap"><p>Transkriptionen: <b>Staatsarchiv des Kantons Zürich</b>, <a href="{DATASET}">Zürcher Stillstandsprotokolle des 17. Jahrhunderts</a>
(<a href="{DOI}">Zenodo</a>), <a href="{BY_SA}">CC BY-SA 4.0</a>. Diese Seite ist kein Angebot des Staatsarchivs. Namen und Register sind maschinell erzeugt und nicht geprüft;
siehe <a href="{up}daten.html">Daten und Rechte</a>. Gestaltung nach <a href="https://thodel.github.io/ssrq_print_pages/">SSRQ, neu gelesen</a>.</p></div></footer>
<script src="{up}assets/still.js?v={BUILD}"></script></body></html>"""


def when(m: dict) -> str:
    d = f"{m['day']}." + (f" {MONTHS[m['month'] - 1]}" if m["month"] else "")
    return f"{d} {m['year']}" if m["sure"] else f"{d}{f' {m['year']}' if m['month'] else ''} (Monat erschlossen)" if m["month"] else f"{d} (Monat nicht genannt)"


def years(d: dict) -> str:
    return f"{d['year']}–{d['year_to']}" if d.get("year_to") else str(d["year"])


def label(d: dict) -> str:
    organ = "" if d["organ"] == "Stillstand" else f", {d['organ']}"
    kind = "" if d["kind"] == "Jahresprotokoll" else f", {d['kind']}"
    return f"{d['parish']} {years(d)}{organ}{kind}"


def text(p: dict, names: list[tuple[dict, str | None]]) -> str:
    """One paragraph as html: names, page marks, marginal notes «<…>» and additions «[…]»."""
    t, cuts = p["t"], defaultdict(list)                                  # position → what goes in there, in this order
    for a, n in p["pb"]:
        cuts[a].append((1, f'<span class="pg">S. {e(n)}</span> '))
    cls = {"PER": "persons", "LOC": "places", "ORG": "orgs"}
    for n, href in names:
        tip = " · ".join(x for x in (n.get("of") or n["n"], n.get("role"), n.get("home")) if x)
        c = f'ent {cls[n["t"]]}{" guess" if n.get("guess") else ""}'
        cuts[n["a"]].append((3, f'<a class="{c}" title="{e(tip)}"' + (f' href="{e(href)}">' if href else ">")))
        cuts[n["b"]].append((0, "</a>"))
    for m in re.finditer(r"<([^<>]*)>", t):
        cuts[m.start()].append((2, '<span class="mg" title="Randvermerk">'))
        cuts[m.end()].append((0.5, "</span>"))
    for m in re.finditer(r"\[[^\[\]]*\]", t):                              # «[…]» only where it does not cut through a name
        if not any(n["a"] < m.end() and m.start() < n["b"] for n, _ in names) and not re.search(r"[<>]", m[0]):
            cuts[m.start()].append((2.5, '<span class="ed">'))
            cuts[m.end()].append((0.4, "</span>"))
    out, last = [], 0
    for i in sorted(cuts):
        out.append(e(t[last:i]))
        out += [h for _, h in sorted(cuts[i], key=lambda x: x[0])]
        last = i
    return re.sub(r"&lt;|&gt;", "", "".join(out) + e(t[last:]))


def protocol(d: dict, names: list[dict], where: dict, L: dict, prev, nxt) -> str:
    by = defaultdict(list)
    for i, n in enumerate(names):
        lid = slug(key_of(n["n"])) if n["t"] == "LOC" else None
        href = f"../r/personen.html#{where[d['id'], i]}" if (d["id"], i) in where else f"../r/orte.html#{lid}" if lid in L else None
        by[n["p"]].append((n, href))
    parts, cur = [], object()
    for i, p in enumerate(d["paras"]):
        if p["s"] != cur:
            if parts:
                parts.append("</div></section>")
            cur, m = p["s"], d["meetings"][p["s"]] if p["s"] >= 0 else None
            parts.append(f'<section class="sitting" id="s{p["s"] + 1}">' + (f'<h2><a href="#s{p["s"] + 1}">{e(when(m))}</a></h2>' if m else "") + '<div class="tx">')
        parts.append(f'<p id="a{i}">{text(p, by[i])}</p>')
    parts.append("</div></section>")
    c = Counter(n["t"] for n in names)
    head = f"""<section class="panel doc-head"><h1>{e(label(d))}</h1>
<p class="meta">{e(d['shelfmark'])}{f' · {num(len(d["meetings"]))} datierte Einträge' if d['meetings'] else ''} · {num(c['PER'])} Personennennungen · {num(c['LOC'])} Ortsnennungen</p>
<p class="links"><a href="{e(d['url'])}">Archivkatalog des Staatsarchivs</a><a href="{DOI}">TEI-Datei: {e(d['file'])}</a></p>
<p class="meta">{e(re.sub(r'(?<=[A-Za-z])(?=[0-9]{2}[.])', ', ', d['transcript'] or ''))}</p>
<p class="legend"><span class="p">Person</span><span class="l">Ort</span><span class="o">Institution</span> <span class="meta" style="border:0">gepunktet: aus dem Protokoll erschlossen</span></p></section>"""
    pn = f'<p class="pn"><span>{f"""<a href="{prev["id"]}.html">← {e(label(prev))}</a>""" if prev else ""}</span><span>{f"""<a href="{nxt["id"]}.html">{e(label(nxt))} →</a>""" if nxt else ""}</span></p>'
    return page(label(d), head + pn + "".join(parts) + pn, 1, [("Gemeinden", "index.html"), (d["parish"], f"g/{slug(d['parish'])}.html"), (years(d), "")], f"p/{d['id']}.html")


def cover(groups: dict) -> str:
    lo, hi = 1630, 1710
    X = lambda y: 190 + (y - lo) * 9
    h, out = 18, []
    for y in range(lo, hi + 1, 10):
        out.append(f'<line class="grid" x1="{X(y)}" y1="16" x2="{X(y)}" y2="{20 + h * len(groups)}"/><text x="{X(y)}" y="12" text-anchor="middle">{y}</text>')
    for k, (parish, ds) in enumerate(groups.items()):
        y0 = 22 + h * k
        ys = sorted({y for d in ds if d["kind"].startswith("Jahres") for y in range(d["year"], (d["year_to"] or d["year"]) + 1)})
        out.append(f'<a href="g/{slug(parish)}.html"><text x="182" y="{y0 + 10}" text-anchor="end">{e(parish)}</text></a>')
        out += [f'<rect class="yr" x="{X(y)}" y="{y0}" width="8" height="12"><title>{e(parish)} {y}</title></rect>' for y in ys if lo <= y <= hi]
    return f'<div class="cover"><svg viewBox="0 0 {X(hi) + 20} {26 + h * len(groups)}" role="img" aria-label="Jahre mit Protokollen, je Gemeinde">{"".join(out)}</svg></div>'


def registers(docs: dict, P: dict, L: dict, links: dict) -> None:
    letters = '<p class="letters" id="rlet">' + "".join(f'<button type="button" data-l="{c}">{c.upper()}</button>' for c in "abcdefghijklmnopqrstuvwxyz") + "</p>"
    parishes = sorted({d["parish"] for d in docs.values()})
    geo = json.loads(GEO.read_text()) if GEO.exists() else {}
    shard = lambda i: hashlib.sha1(i.encode()).hexdigest()[:2]
    for kind, reg in (("personen", P), ("orte", L)):
        idx, data = [], defaultdict(dict)
        for i, x in reg.items():
            lk = links.get(kind, {}).get(i, [])
            idx.append([i, x["name"], [f for f in x["forms"] if f != x["name"]][:6], x["years"], x["n"], x["parish"] if kind == "personen" else len(x["parishes"]), int(bool(lk)), shard(i)])
            info = []
            if kind == "personen":
                info += [f"{t}: {e('; '.join(v))}" for t, v in (("Amt, Beruf", x["roles"]), ("Wohnort, Herkunft", x["homes"]), ("Verheiratet mit (laut Protokoll)", [" ".join(reversed(s.split(", "))) for s in x["spouses"]])) if v]
            else:
                if g := geo.get(i):
                    info.append(f'Lage: <a href="https://map.geo.admin.ch/#/map?swisssearch={g["lat"]},{g["lon"]}&amp;z=9">Karte von swisstopo</a>, über den Namen bestimmt ({e(RULE[g["rule"]])})')
                info.append(f"Genannt in: {e(', '.join(x['parishes'][:12]))}{' …' if len(x['parishes']) > 12 else ''}")
            data[shard(i)][i] = {"i": info, "l": lk, "d": [[d, label(docs[d])] for d in x["docs"]]}
        idx.sort(key=lambda r: (fold(r[1]), str(r[5]), r[3]))
        dump(f"r/{kind}/idx.json", idx)
        for s, v in data.items():
            dump(f"r/{kind}/{s}.json", v)
        linked = sum(r[6] for r in idx)
        lead = ("Ein Eintrag fasst die Nennungen <b>eines Namens in einer Gemeinde</b> zusammen, solange nicht mehr als 25 Jahre dazwischen liegen. Häufige Namen können mehrere Menschen meinen."
                if kind == "personen" else "Orte in heutiger Schreibweise, soweit sie sich bestimmen liess. Gleichnamige Höfe und Fluren stehen in einem Eintrag.")
        more = ('<select id="rpar" aria-label="Gemeinde"><option value="">alle Gemeinden</option>' + "".join(f"<option>{e(p)}</option>" for p in parishes) + "</select>") if kind == "personen" else ""
        body = f"""<h1>{'Personen' if kind == 'personen' else 'Orte'}</h1><p>{lead} Alles maschinell erzeugt, nicht geprüft.</p>
<form class="frm" id="rform"><input type="search" id="rq" placeholder="Name …" aria-label="Name"> {more} {'<label><input type="checkbox" id="rlink"> nur verknüpfte</label>' if linked else ''} <button>Suchen</button></form>{letters}
<div id="reg" data-kind="{kind}"><div id="rres"></div></div>"""
        write(f"r/{kind}.html", page("Personen" if kind == "personen" else "Orte", body, 1, canonical=f"r/{kind}.html"))


def search(docs: list[dict]) -> None:
    texts, at, words = [], [], defaultdict(list)
    for d in docs:
        at.append(len(texts))
        for i, p in enumerate(d["paras"]):
            if p["t"]:
                t = re.sub(r"[<>]", "", p["t"])
                for w in set(re.findall(r"[a-z0-9]{2,}", re.sub(r"[\[\]]", "", fold(t)))):
                    words[w].append(len(texts))
                texts.append([i, t])
    dump("s/pages.json", {"n": CHUNK, "at": at, "docs": [[d["id"], label(d), d["parish"], d["year"]] for d in docs]})
    for k in range(0, len(texts), CHUNK):
        dump(f"s/t/{k // CHUNK}.json", texts[k:k + CHUNK])
    shards = defaultdict(dict)
    for w, ns in words.items():
        shards[w[:2]][w] = [b - a for a, b in zip([0, *ns], ns)]
    for s, v in shards.items():
        dump(f"s/w/{s}.json", v)
    opts = "".join(f"<option>{e(p)}</option>" for p in sorted({d["parish"] for d in docs}))
    write("s/suche.html", page("Suche", f"""<h1>Suche im Volltext</h1><p>Gesucht wird nach Wortanfängen in der Schreibweise der Protokolle, ohne Akzente und Umlaute:
<i>ehgaum</i> findet <i>ehgaumer</i>. Mehrere Wörter müssen im gleichen Abschnitt stehen, eine Wortfolge gehört in Anführungszeichen.</p>
<form class="frm" id="qform"><input type="search" id="q" placeholder="z. B. liechtstubeten" aria-label="Suchwörter"> <select id="qpar" aria-label="Gemeinde"><option value="">alle Gemeinden</option>{opts}</select>
<label>von <input type="number" id="qfrom" min="1630" max="1720" style="width:5.5rem"></label> <label>bis <input type="number" id="qto" min="1630" max="1720" style="width:5.5rem"></label> <button>Suchen</button></form><div id="qres"></div>""", 1, canonical="s/suche.html"))


def about(docs, names, P, L, links) -> str:
    cmp_ = json.loads((ROOT / "ner" / "vergleich.json").read_text()) if (ROOT / "ner" / "vergleich.json").exists() else {}
    by = Counter(n["by"] for ns in names.values() for n in ns)
    rows = "".join(f"<tr><td>{t}</td>" + "".join(f'<td class="pg">{num(cmp_[k].get(c, 0))}</td>' for c in ("opus", "tagger", "gleich", "andere Grenzen", "andere Klasse", "nur Opus", "nur Tagger")) + "</tr>"
                   for k, t in (("PER", "Personen"), ("LOC", "Orte"), ("ORG", "Institutionen")) if k in cmp_)
    extra = (ROOT / "docs" / "beurteilung.html").read_text(encoding="utf-8") if (ROOT / "docs" / "beurteilung.html").exists() else ""
    st = links.get("stand", {})
    linked = f"""<h2>Verknüpfungen</h2><ul>
<li><b>Ehen:</b> Nennt das Protokoll Mann und Frau, wird ihre Heirat in den <a href="{EHEN}">Ehedaten des Kantons Zürich</a> gesucht (Staatsarchiv des Kantons Zürich, <a href="https://doi.org/10.5281/zenodo.11191059">Zenodo</a>, CC BY 4.0).
{num(st["ehen"])} Personeneinträge haben so mindestens eine Heirat. In der eigenen Gemeinde heisst der Fund «wahrscheinlich», anderswo «möglich». {EHEPROBE}</li>
<li><b>Vernetzte Vormoderne:</b> Die Personen und Orte stehen auch im gemeinsamen Index <a href="{VV}">Vernetzte Vormoderne</a>. {num(st["vv"])} Personen haben dort eine mögliche Entsprechung in einer anderen Quelle, meist Landvögte, Pfarrer und Bürgermeister.
Zusammengeführt werden sie nicht. Für alle anderen reicht der Name nicht aus.</li></ul>""" if st else ""
    return f"""<h1>Daten und Rechte</h1>
<h2>Woher die Texte stammen</h2><p>Der <b>Stillstand</b> war die Aufsichtsbehörde der reformierten Kirchgemeinden im alten Zürcher Stadtstaat, der Vorläufer der heutigen Kirchenpflegen. Unter dem Vorsitz des Pfarrers
befasste er sich mit Kirchenbesuch, Schule, Armenunterstützung, Ehestreit und Sitten. Das Staatsarchiv des Kantons Zürich hat die Protokolle des 17. Jahrhunderts mit der reformierten Landeskirche transkribiert und
als TEI-Dateien veröffentlicht: <a href="{DATASET}">Datensatz auf opendata.swiss</a>, <a href="{DOI}">Zenodo, doi:10.5281/zenodo.3985144</a> (Version 2.0, 14. August 2020). Hier stehen alle {num(len(docs))} Dateien.</p>
<h2>Lizenz</h2><p>Transkriptionen: Staatsarchiv des Kantons Zürich, <a href="{BY_SA}">CC BY-SA 4.0</a>. Gliederung, Namen, Register und Verknüpfungen dieser Seite stehen unter der gleichen Lizenz; der Programmcode unter der MIT-Lizenz.
Daten und Code: <a href="{REPO}">GitHub</a>. Diese Seite ist kein Angebot des Staatsarchivs; massgeblich sind der Datensatz und die Originale.</p>
<h2>Was hier verändert wurde</h2><ul><li>Der Wortlaut ist unverändert. Ergänzungen der Bearbeiter stehen in eckigen Klammern, Randvermerke sind farbig hinterlegt.</li>
<li>Die Gliederung nach Daten ist neu und folgt einer Regel: Ein Absatz, der mit einem Datum beginnt, eröffnet einen Eintrag. {num(sum(len(d['meetings']) for d in docs))} Einträge wurden so gefunden. Nennt der Text keinen Monat, steht das dabei.</li></ul>
<h2>Namen</h2><p>Personen, Orte und Institutionen haben zwei Verfahren unabhängig voneinander gesucht: das Sprachmodell <b>Claude Opus 5.6</b> und unser <b>eigenes Modell</b>, das auf der Sammlung Schweizerischer Rechtsquellen trainiert ist (Flair; auf Rechtsquellen gemessen F1 79,4, für Personen 91,1, für Orte 83,5). Von Opus stammen auch die heutige Namensform, Amt, Wohnort und Ehepartner. Was nur das eigene Modell fand, hat Opus ein zweites Mal beurteilt.
Von {num(sum(by.values()))} Namen fanden beide {num(by['beide'])}, nur Opus {num(by['opus'])}, nur das eigene Modell {num(by['tagger'])}.</p>
{f'<table class="pieces"><thead><tr><th></th><th class="pg">Opus</th><th class="pg">eigenes Modell</th><th class="pg">gleich</th><th class="pg">andere Grenzen</th><th class="pg">andere Klasse</th><th class="pg">nur Opus</th><th class="pg">nur eigenes</th></tr></thead><tbody>{rows}</tbody></table>' if rows else ''}{extra}
<h2>Register</h2><p>{num(len(P))} Einträge für Personen, {num(len(L))} für Orte. Ein Personeneintrag steht für einen Namen in einer Gemeinde und kann mehrere Menschen meinen. Steht im Protokoll nur ein Familien- oder Vorname, wird er dem vollen Namen zugeordnet,
wenn im selben Protokoll nur einer passt; solche Stellen sind gepunktet.</p>{linked}"""


def main() -> None:
    docs = jsonl(DOCS)
    names = {r["id"]: r["names"] for r in jsonl(NAMES)}
    from .register import persons as group                                # also marks the guessed names
    _, where = group(docs, names)
    P, L = json.loads(PERSONS.read_text()), json.loads(PLACES.read_text())
    links = json.loads(LINKS.read_text()) if LINKS.exists() else {}
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ASSETS, OUT / "assets")
    groups = defaultdict(list)
    for d in docs:
        groups[d["parish"]].append(d)
    for parish, ds in groups.items():
        ds.sort(key=lambda d: (d["year"], not d["kind"].startswith("Titel"), d["id"]))
        for k, d in enumerate(ds):
            write(f"p/{d['id']}.html", protocol(d, names.get(d["id"], []), where, L, ds[k - 1] if k else None, ds[k + 1] if k + 1 < len(ds) else None))
        rows = "".join(f'<tr><td class="no"><a href="../p/{d["id"]}.html">{years(d)}</a></td><td>{e(d["organ"])}{"" if d["kind"] == "Jahresprotokoll" else ", " + e(d["kind"])}</td><td>{e(d["shelfmark"].removeprefix("StAZH "))}</td>'
                       f'<td class="pg">{len(d["meetings"]) or ""}</td><td class="pg">{num(sum(len(p["t"].split()) for p in d["paras"]))}</td></tr>' for d in ds)
        write(f"g/{slug(parish)}.html", page(parish, f"""<h1>{e(parish)}</h1><p class="meta">{len(ds)} Protokolle, {ds[0]['year']}–{max(d['year_to'] or d['year'] for d in ds)} ·
<a href="../r/personen.html?g={e(parish)}">Personen dieser Gemeinde</a> · <a href="../s/suche.html?g={e(parish)}">in dieser Gemeinde suchen</a></p>
<table class="pieces"><thead><tr><th>Jahr</th><th>Protokoll</th><th>Signatur</th><th class="pg">Datierte Einträge</th><th class="pg">Wörter</th></tr></thead><tbody>{rows}</tbody></table>""", 1, [("Gemeinden", "index.html"), (parish, "")], f"g/{slug(parish)}.html"))
    words = sum(len(p["t"].split()) for d in docs for p in d["paras"])
    cards = "".join(f'<a class="card" href="g/{slug(p)}.html"><b>{e(p)}</b><span class="meta">{len(ds)} {"Protokoll" if len(ds) == 1 else "Protokolle"} · {ds[0]["year"]}–{max(d["year_to"] or d["year"] for d in ds)} · {num(sum(len(d["meetings"]) for d in ds))} datierte Einträge</span></a>' for p, ds in groups.items())
    write("index.html", page("Gemeinden", f"""<section class="hero"><h1>Zürcher Stillstandsprotokolle</h1><p>Wer am Sonntag fehlte, wer Almosen erhielt, wer mit dem Nachbarn stritt: Der Stillstand, die Aufsichtsbehörde der reformierten Kirchgemeinden,
hielt es fest. Hier lassen sich seine Protokolle aus dem Zürcher Stadtstaat lesen und durchsuchen, erschlossen über die Personen und Orte, die darin vorkommen. Die Transkriptionen stammen vom
<a href="{DATASET}">Staatsarchiv des Kantons Zürich</a>.</p><form class="frm" action="s/suche.html"><input name="q" type="search" placeholder="Suche im Volltext …" aria-label="Suche im Volltext"> <button>Suchen</button></form>
<p class="figures"><b>{len(groups)}</b> Gemeinden · <b>{num(len(docs))}</b> Protokolle · <b>{num(words)}</b> Wörter · <b>{num(len(P))}</b> Einträge zu Personen · <b>{num(len(L))}</b> zu Orten</p></section>
<h2>Welche Jahre erhalten sind</h2>{cover(groups)}<h2>Gemeinden</h2><div class="cards">{cards}</div>"""))
    registers({d["id"]: d for d in docs}, P, L, links)
    search(docs)
    write("daten.html", page("Daten und Rechte", about(docs, names, P, L, links), canonical="daten.html"))
    write("404.html", page("Nicht gefunden", f'<h1>Nicht gefunden</h1><p>Diese Seite gibt es nicht. Zur <a href="{SITE}">Startseite</a>.</p>').replace('="assets/', f'="{SITE}assets/').replace('href="index.html"', f'href="{SITE}"'))
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
        f"<url><loc>{SITE}{u}</loc></url>" for u in ["", "r/personen.html", "r/orte.html", "s/suche.html", "daten.html", *(f"g/{slug(p)}.html" for p in groups), *(f"p/{d['id']}.html" for d in docs)]) + "</urlset>")
    print(len(docs), "protocols,", len(groups), "parishes,", len(P), "persons,", len(L), "places")


if __name__ == "__main__":
    main()

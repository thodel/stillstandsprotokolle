// No dependencies, no build step. fold() is the folding of stillstand/site.py.
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const fold = s => String(s || "").replace(/ß/g, "ss").replace(/æ/gi, "ae").replace(/œ/gi, "oe").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
const getJSON = (() => { const c = {}; return u => c[u] || (c[u] = fetch(u).then(r => { if (!r.ok) throw new Error(`${u}: ${r.status}`); return r.json(); })); })();
const de = n => String(n).replace(/\B(?=(\d{3})+$)/g, "'");
const later = (f, ms = 200) => { let t; return () => { clearTimeout(t); t = setTimeout(f, ms); }; };
const failed = el => err => { console.error(err); el.innerHTML = '<p class="todo">Die Daten konnten nicht geladen werden. Bitte die Seite neu laden.</p>'; };
const span = y => y[0] === y[1] ? y[0] : `${y[0]}–${y[1]}`;

// ---------------------------------------------------------------- registers: idx.json [[id, name, forms, years, mentions, parish or number of parishes, linked, shard]], data/<shard>.json {id: …}
const reg = $("#reg");
if (reg) (async () => {
  const kind = reg.dataset.kind, q = $("#rq"), par = $("#rpar"), lk = $("#rlink"), res = $("#rres"), box = $("#rlet");
  let letter = "", only = decodeURIComponent(location.hash.slice(1)), max = 300;
  const rows = await getJSON(`${kind}/idx.json`), by = new Map(rows.map(r => [r[0], r]));
  rows.forEach(r => { r.f = fold([r[1], ...r[2]].join(" ")); r.l = fold(r[1])[0]; });
  const body = (x, id) => (x.i || []).map(i => `<p>${i}</p>`).join("") + (x.l?.length ? `<p><b>Verknüpft:</b></p><ul>${x.l.map(l => `<li>${l}</li>`).join("")}</ul>` : "") +
    `<p><b>Protokolle:</b></p><ul>${x.d.map(([d, t]) => `<li><a href="../p/${d}.html?n=${encodeURIComponent(id)}">${esc(t)}</a></li>`).join("")}</ul>`;
  function run() {
    const ts = fold(q.value).split(/[\s,]+/).filter(Boolean);
    box.querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.l === letter));
    if (!only && !ts.length && !letter && !par?.value && !lk?.checked) { res.innerHTML = '<p class="meta">Namen eingeben oder einen Buchstaben wählen.</p>'; return; }
    const hit = only ? [by.get(only)].filter(Boolean) : rows.filter(r => (!par?.value || r[5] === par.value) && (!lk?.checked || r[6]) && (!letter || r.l === letter) && ts.every(t => r.f.includes(t)));
    if (only && !hit.length) { res.innerHTML = '<p class="meta">Diesen Eintrag gibt es nicht (mehr). Bitte nach dem Namen suchen.</p>'; return; }
    res.innerHTML = `<p class="meta">${de(hit.length)} ${hit.length === 1 ? "Eintrag" : "Einträge"}${hit.length > max ? `, die ersten ${de(max)}` : ""}</p><ul class="sreg">` + hit.slice(0, max).map(r =>
      `<li id="${r[0]}"><details><summary><b>${esc(r[1])}</b> <span class="m">${kind === "personen" ? `${esc(r[5])} · ` : ""}${span(r[3])} · ${de(r[4])} ${r[4] === 1 ? "Stelle" : "Stellen"}${kind === "orte" ? ` · ${r[5]} ${r[5] === 1 ? "Gemeinde" : "Gemeinden"}` : ""}</span>` +
      `${r[6] ? ' <span class="tag">verknüpft</span>' : ""}${r[2].length ? `<br><span class="m">${esc(r[2].join(", "))}</span>` : ""}</summary><div class="body"></div></details></li>`).join("") + "</ul>" +
      (hit.length > max ? '<button type="button" class="more">mehr anzeigen</button>' : "");
    $(".more", res)?.addEventListener("click", () => { max += 1000; run(); });
    if (hit.length === 1) $("details", res).open = true;
  }
  res.addEventListener("toggle", ev => {                 // toggle does not bubble: caught on the way down
    const d = ev.target, b = $(".body", d), id = d.parentNode.id;
    if (!d.open || b.innerHTML) return;
    b.textContent = "…";
    getJSON(`${kind}/${by.get(id)[7]}.json`).then(x => { b.innerHTML = body(x[id], id); }).catch(failed(b));
  }, true);
  const fresh = () => { only = ""; max = 300; if (location.hash) history.replaceState(null, "", location.pathname); run(); };
  box.addEventListener("click", ev => { const b = ev.target.closest("button"); if (b) { letter = letter === b.dataset.l ? "" : b.dataset.l; q.value = ""; fresh(); } });
  $("#rform").addEventListener("submit", ev => { ev.preventDefault(); fresh(); });
  q.addEventListener("input", later(() => { letter = ""; fresh(); }));
  [par, lk].forEach(x => x?.addEventListener("change", fresh));
  window.addEventListener("hashchange", () => { only = decodeURIComponent(location.hash.slice(1)); if (only) { run(); window.scrollTo(0, 0); } });
  const p = new URLSearchParams(location.search);
  if (p.get("q")) q.value = p.get("q");
  if (p.get("g") && par) par.value = p.get("g");
  run();
})().catch(failed($("#rres")));

// ---------------------------------------------------------------- from the register to the places in a protocol
const want = new URLSearchParams(location.search).get("n");
if (want && $(".tx")) {
  const els = [...document.querySelectorAll(".tx a.ent")].filter(a => decodeURIComponent(a.hash.slice(1)) === want);
  els.forEach(a => { a.style.background = "#fff1a8"; });
  els[0]?.scrollIntoView({block: "center"});
}

// ---------------------------------------------------------------- full text: pages.json {n: chunk, docs: [[id, title, parish, year]], at: [first paragraph of every document]}, w/<xx>.json {word: paragraphs as steps}, t/<n>.json texts
const qform = $("#qform");
if (qform) (() => {
  const q = $("#q"), sel = $("#qpar"), from = $("#qfrom"), to = $("#qto"), res = $("#qres"), STEP = 40;
  let turn = 0;
  const parse = s => { const w = [], ph = []; fold(s).replace(/"([^"]+)"|([^\s"]+)/g, (_, a, b) => { if (a) ph.push(a.trim()); w.push(...(a || b).split(/[^a-z0-9]+/)); }); return {words: [...new Set(w.filter(x => x.length > 1))], phrases: ph}; };
  async function parasOf(word) {
    const d = await getJSON(`w/${word.slice(0, 2)}.json`).catch(() => ({})), out = new Set();
    for (const [w, steps] of Object.entries(d)) if (w.startsWith(word)) { let n = 0; for (const s of steps) out.add(n += s); }
    return out;
  }
  async function run() {
    const me = ++turn, {words, phrases} = parse(q.value), p = new URLSearchParams();
    if (q.value) p.set("q", q.value); if (sel.value) p.set("g", sel.value); if (from.value) p.set("von", from.value); if (to.value) p.set("bis", to.value);
    history.replaceState(null, "", `?${p}`);
    if (!words.length) { res.innerHTML = q.value ? '<p class="meta">Bitte mindestens ein Wort mit zwei Buchstaben eingeben.</p>' : ""; return; }
    res.innerHTML = '<p class="meta">sucht …</p>';
    const M = await getJSON("pages.json"), sets = (await Promise.all(words.map(parasOf))).sort((a, b) => a.size - b.size);
    const docOf = n => { let lo = 0, hi = M.at.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (M.at[m] <= n) lo = m; else hi = m - 1; } return lo; };
    const text = async n => (await getJSON(`t/${Math.floor(n / M.n)}.json`))[n % M.n];
    let hit = [...sets[0]].filter(n => sets.every(s => s.has(n))).sort((a, b) => a - b);
    hit = hit.filter(n => { const d = M.docs[docOf(n)]; return (!sel.value || d[2] === sel.value) && (!from.value || d[3] >= +from.value) && (!to.value || d[3] <= +to.value); });
    if (phrases.length) { const ok = await Promise.all(hit.map(async n => { const f = fold((await text(n))[1]).replace(/[\[\]]/g, ""); return phrases.every(x => f.includes(x)); })); hit = hit.filter((_, k) => ok[k]); }
    if (me !== turn) return;
    const find = phrases[0] || words[0];
    const kwic = t => {                    // the folded text is shorter or longer than the text: walk along to find the place
      const f = [], at = [];
      [...t].forEach((c, i) => { if (c !== "[" && c !== "]") for (const x of fold(c)) { f.push(x); at.push(i); } });
      const cs = [...t], m = new RegExp(`(?:^|[^a-z0-9])(${find.replace(/[^a-z0-9 ]/g, ".")})`).exec(f.join(""));
      const s = m ? m.index + m[0].length - m[1].length : 0, a = at[s] ?? 0, b = m ? at[s + m[1].length - 1] + 1 : a, x = Math.max(0, a - 110), y = Math.min(cs.length, b + 150);
      const j = (u, v) => esc(cs.slice(u, v).join(""));
      return `${x ? "… " : ""}${j(x, a)}<mark>${j(a, b)}</mark>${j(b, y)}${y < cs.length ? " …" : ""}`;
    };
    res.innerHTML = `<p class="meta">${de(hit.length)} ${hit.length === 1 ? "Abschnitt" : "Abschnitte"}</p><ul class="hits"></ul><p><button type="button" class="more">mehr anzeigen</button></p>`;
    const list = $(".hits", res), more = $(".more", res);
    let shown = 0;
    const add = async () => {
      const part = hit.slice(shown, shown += STEP), ts = await Promise.all(part.map(text));
      if (me !== turn) return;
      list.insertAdjacentHTML("beforeend", part.map((n, j) => { const d = M.docs[docOf(n)]; return `<li><div class="src"><a href="../p/${d[0]}.html#a${ts[j][0]}">${esc(d[1])}</a></div><div class="kwic">${kwic(ts[j][1])}</div></li>`; }).join(""));
      more.hidden = shown >= hit.length;
    };
    more.addEventListener("click", add);
    await add();
  }
  const go = () => run().catch(failed(res));
  qform.addEventListener("submit", ev => { ev.preventDefault(); go(); });
  [sel, from, to].forEach(x => x.addEventListener("change", go));
  const p = new URLSearchParams(location.search);
  if (p.get("g")) sel.value = p.get("g"); if (p.get("von")) from.value = p.get("von"); if (p.get("bis")) to.value = p.get("bis");
  if (p.get("q")) { q.value = p.get("q"); go(); }
})();

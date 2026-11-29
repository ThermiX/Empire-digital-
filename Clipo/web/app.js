/* Clipo — interface. Aucune bibliothèque : tout est ici. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const icon = (n, cls = "") => `<svg class="i ${cls}"><use href="#i-${n}"/></svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* navigation privée */ } },
};

const S = {
  info: null, projets: [], jid: store.get("clipo_jid") || null, job: null, n: null,
  uploads: [], rightKey: "", centerKey: "", clipsKey: "", queueKey: "",
  live: true, raf: 0, dragging: false, editingWord: -1,
};

/* ------------------------------------------------------------------ outils */
function tc(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
function tcf(sec) { // 0:03,5
  sec = Math.max(0, sec || 0);
  const m = Math.floor(sec / 60), s = sec - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, "0").replace(".", ",")}`;
}
function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = `${icon(kind === "err" ? "alert" : "check")}<div class="t">${esc(msg)}</div><button class="btn btn-ghost btn-sm btn-icon" aria-label="Fermer">${icon("x")}</button>`;
  $("button", el).onclick = () => el.remove();
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), kind === "err" ? 12000 : 4000);
}
async function api(method, url, body) {
  let res;
  try {
    res = await fetch(url, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error("Clipo ne répond plus. Vérifie que la fenêtre noire de Clipo est toujours ouverte, puis recharge la page.");
  }
  let data = null;
  try { data = await res.json(); } catch { /* vide */ }
  if (!res.ok) throw new Error((data && data.detail) || `Erreur ${res.status}`);
  return data;
}
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const clip = () => (S.job && S.job.clips || []).find((c) => c.n === S.n) || null;
const isActive = (j) => j && (j.etat === "attente" || j.etat === "en_cours");
const exporting = () => S.job && S.job.export && S.job.export.etat === "en_cours";

/* ------------------------------------------------------------------ démarrage */
async function boot() {
  try { S.info = await api("GET", "/api/info"); } catch (e) { toast(e.message, "err"); setTimeout(boot, 3000); return; }
  bindGlobal();
  await refresh();
  setInterval(refresh, 1500);
}

async function refresh() {
  try {
    const r = await api("GET", "/api/projets");
    S.projets = r.projets;
    if (S.jid && !S.projets.some((p) => p.id === S.jid)) S.jid = null;
    if (!S.jid && S.projets.length) selectVideo(S.projets[S.projets.length - 1].id, false);
    if (S.jid) {
      const j = await api("GET", `/api/projets/${S.jid}`);
      if (j.id === S.jid) S.job = j;
    } else S.job = null;
    if (S.job && S.job.clips.length && !clip()) S.n = S.job.clips[0].n;
    renderAll();
  } catch (e) {
    if (!refresh.failed) toast(e.message, "err");
    refresh.failed = true;
    return;
  }
  refresh.failed = false;
}

function selectVideo(id, render = true) {
  if (S.jid === id) return;
  S.jid = id; S.job = null; S.n = null; S.rightKey = S.centerKey = S.clipsKey = "";
  store.set("clipo_jid", id);
  if (render) refresh();
}

function selectClip(n) {
  if (S.n === n) return;
  S.n = n; S.live = true; S.editingWord = -1;
  S.rightKey = S.centerKey = "";
  renderAll();
  const el = $(`.clip[data-n="${n}"]`);
  if (el) el.scrollIntoView({ block: "nearest" });
}

function renderAll() {
  renderTop();
  renderQueue();
  renderClips();
  renderCenter();
  renderRight();
}

/* ------------------------------------------------------------------ barre du haut */
function renderTop() {
  const j = S.job;
  $("#topVideo").innerHTML = j
    ? `<b>${esc(j.source.nom || j.titre)}</b><span class="muted num">${j.duree ? tc(j.duree) : ""}${j.largeur ? ` · ${j.largeur}×${j.hauteur}` : ""}</span>`
    : `<span class="muted">Aucune vidéo</span>`;
  const checked = j ? j.clips.filter((c) => c.coche).length : 0;
  const e = j && j.export;
  let html = "";
  if (e && e.etat === "en_cours") {
    const p = Math.round((e.progression || 0) * 100);
    html = `<div class="export-bar"><span class="txt">Export ${Math.min(e.total, (e.fait || 0) + 1)}/${e.total} · ${p} %${e.reste != null ? ` · encore ${tc(e.reste)}` : ""}</span>
      <div class="bar"><i style="width:${p}%"></i></div>
      <button class="btn" id="cancelExport" type="button">${icon("x")}Annuler</button></div>`;
  } else {
    if (e && e.etat === "termine") html += `<span class="muted">Export terminé${e.erreurs ? ` (${e.erreurs} erreur${e.erreurs > 1 ? "s" : ""})` : ""}</span><button class="btn" id="openOut" type="button">${icon("folder")}Ouvrir le dossier</button>`;
    if (e && e.etat === "annule") html += `<span class="muted">Export annulé</span>`;
    const ready = j && j.etat === "termine" && checked > 0;
    html += `<button class="btn btn-primary" id="exportBtn" type="button" ${ready ? "" : "disabled"} title="${ready ? "" : "Coche au moins un clip"}">${icon("download")}Exporter${checked ? ` (${checked})` : ""}</button>`;
  }
  const key = html;
  if (key === S.topKey) return;
  S.topKey = key;
  $("#topRight").innerHTML = html;
  const ex = $("#exportBtn"); if (ex) ex.onclick = startExport;
  const ce = $("#cancelExport"); if (ce) ce.onclick = async () => { try { await api("POST", `/api/projets/${S.jid}/export/annuler`); toast("Annulation de l'export…"); } catch (err) { toast(err.message, "err"); } };
  const oo = $("#openOut"); if (oo) oo.onclick = () => api("POST", `/api/projets/${S.jid}/export/dossier`).catch((err) => toast(err.message, "err"));
}

async function startExport() {
  const ns = S.job.clips.filter((c) => c.coche).map((c) => c.n);
  try { await api("POST", `/api/projets/${S.jid}/export`, { clips: ns }); toast(`Export de ${ns.length} clip${ns.length > 1 ? "s" : ""} lancé. Tu peux continuer à travailler.`); refresh(); }
  catch (e) { toast(e.message, "err"); }
}

/* ------------------------------------------------------------------ file d'attente */
function renderQueue() {
  const items = S.projets.map((p) => {
    let meta, bar = "";
    if (p.etat === "en_cours") {
      meta = esc(p.message || "Analyse…");
      bar = `<div class="bar"><i style="width:${Math.round(p.progression * 100)}%"></i></div>`;
    } else if (p.etat === "attente") meta = p.position ? `En attente (${p.position})` : "En attente";
    else if (p.etat === "erreur") meta = `<span class="err">Erreur</span>`;
    else if (p.etat === "annule") meta = "Annulée";
    else meta = `<span class="num">${tc(p.duree)}${p.largeur ? ` · ${p.largeur}×${p.hauteur}` : ""}</span> · ${p.nb_clips} clips`;
    if (p.export && p.export.etat === "en_cours") bar = `<div class="bar"><i style="width:${Math.round((p.export.progression || 0) * 100)}%"></i></div>`;
    return `<div class="qitem ${p.id === S.jid ? "sel" : ""}" data-id="${p.id}" role="button" tabindex="0">
      <img src="/api/projets/${p.id}/fichier/miniature.jpg" alt="" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'ph'}))">
      <div style="min-width:0"><div class="name" title="${esc(p.nom)}">${esc(p.nom)}</div><div class="meta">${meta}</div></div>
      <button class="btn btn-ghost btn-sm btn-icon rm" data-rm="${p.id}" type="button" aria-label="Retirer de la liste" title="Retirer de la liste">${icon("x")}</button>
      ${bar}</div>`;
  });
  for (const u of S.uploads) {
    items.push(`<div class="qitem"><div class="ph"></div><div style="min-width:0"><div class="name">${esc(u.name)}</div><div class="meta">Envoi ${Math.round(u.p * 100)} %</div></div><span></span><div class="bar"><i style="width:${Math.round(u.p * 100)}%"></i></div></div>`);
  }
  const html = items.join("") || `<p class="hint" style="padding:0 8px">Aucune vidéo pour l'instant.</p>`;
  if (html === S.queueKey) return;
  S.queueKey = html;
  const q = $("#queue");
  q.innerHTML = html;
  $$(".qitem[data-id]", q).forEach((el) => {
    el.onclick = (e) => { if (!e.target.closest("[data-rm]")) selectVideo(el.dataset.id); };
    el.onkeydown = (e) => { if (e.key === "Enter") selectVideo(el.dataset.id); };
  });
  $$("[data-rm]", q).forEach((b) => b.onclick = async () => {
    const p = S.projets.find((x) => x.id === b.dataset.rm);
    if (!confirm(`Retirer « ${p ? p.nom : "cette vidéo"} » de la liste ?\nTa vidéo d'origine et les clips déjà exportés ne sont pas supprimés.`)) return;
    try { await api("DELETE", `/api/projets/${b.dataset.rm}`); if (S.jid === b.dataset.rm) selectVideo(null, false); refresh(); }
    catch (e) { toast(e.message, "err"); }
  });
}

/* ------------------------------------------------------------------ liste des clips */
function renderClips() {
  const j = S.job;
  const wrap = $("#clips");
  let html;
  if (!j) html = `<p class="hint" style="padding:0 8px">Ajoute une vidéo : Clipo te proposera ses meilleurs moments ici.</p>`;
  else if (isActive(j)) html = Array.from({ length: 6 }, () => `<div class="sk-row"><div class="sk" style="height:16px"></div><div class="sk" style="height:72px"></div><div><div class="sk l" style="width:70%"></div><div class="sk l" style="width:90%"></div><div class="sk l" style="width:50%"></div></div></div>`).join("");
  else if (j.etat === "erreur" || j.etat === "annule") html = `<p class="hint" style="padding:0 8px">Pas de clips : l'analyse n'a pas abouti.</p>`;
  else html = j.clips.map((c) => {
    const ex = c.export || {};
    let state = "";
    if (ex.etat === "en_cours") state = `<div class="bar"><i style="width:${Math.round((ex.progression || 0) * 100)}%"></i></div>`;
    else if (ex.etat === "attente") state = `<div class="state">Export en attente</div>`;
    else if (ex.etat === "pret") state = `<div class="state ok">${icon("check")} Exporté</div>`;
    else if (ex.etat === "erreur") state = `<div class="state err">${esc(ex.erreur)}</div>`;
    return `<div class="clip ${c.n === S.n ? "sel" : ""}" data-n="${c.n}" role="option" aria-selected="${c.n === S.n}" tabindex="-1">
      <input type="checkbox" data-check="${c.n}" ${c.coche ? "checked" : ""} aria-label="Exporter ce clip">
      <img src="/api/projets/${j.id}/fichier/${c.miniature}" alt="" loading="lazy">
      <div style="min-width:0">
        <div class="top"><span class="name">${esc(c.nom)}</span><span class="score num" title="Score sur 100">${c.score}</span></div>
        <div class="dur num">${tc(c.fin - c.debut)} · ${tc(c.debut)} → ${tc(c.fin)}</div>
        <div class="first">${esc(c.premiere_phrase)}</div>
        <div class="why">${esc((c.raisons || []).join(" · "))}</div>
        ${state}
      </div></div>`;
  }).join("");
  const key = html + "|" + S.n;
  if (key === S.clipsKey) return;
  S.clipsKey = key;
  wrap.innerHTML = html;
  const done = j && j.etat === "termine";
  $("#clipsTitle").textContent = done ? `Clips (${j.clips.length})` : "Clips";
  $("#checkAllWrap").classList.toggle("hidden", !done || !j.clips.length);
  if (done) $("#checkAll").checked = j.clips.length > 0 && j.clips.every((c) => c.coche);
  $$(".clip", wrap).forEach((el) => {
    el.onclick = (e) => { if (!e.target.matches("input")) selectClip(+el.dataset.n); };
  });
  $$("[data-check]", wrap).forEach((cb) => cb.onchange = () => setChecked(+cb.dataset.check, cb.checked));
}

async function setChecked(n, value) {
  const c = S.job.clips.find((x) => x.n === n);
  if (c) c.coche = value;
  S.clipsKey = ""; renderClips(); renderTop();
  try { await api("PATCH", `/api/projets/${S.jid}/clips/${n}`, { coche: value }); } catch (e) { toast(e.message, "err"); }
}

/* ------------------------------------------------------------------ centre */
function renderCenter() {
  const j = S.job, c = clip();
  const center = $("#center");
  let key;
  if (!S.info.ffmpeg.ok) key = "ffmpeg";
  else if (!j) key = "vide";
  else if (isActive(j)) key = `analyse-${j.id}`;
  else if (j.etat !== "termine") key = `erreur-${j.id}-${j.etat}-${j.erreur}`;
  else if (!c) key = `aucun-${j.id}`;
  else {
    const o = c.options || {};
    key = `clip-${j.id}-${c.n}-${o.format}-${o.split_ratio}-${o.split_ligne}-${o.flou_zoom}-${S.live}-${(c.apercu || {}).version}`;
  }
  if (key === S.centerKey) { updateCenterLive(); return; }
  S.centerKey = key;
  cancelAnimationFrame(S.raf);
  if (key === "ffmpeg") {
    center.innerHTML = `<div class="empty"><div class="dropzone"><h1>FFmpeg est introuvable</h1><div class="notice err">${icon("alert")}<div>${esc(S.info.ffmpeg.message)}</div></div></div></div>`;
  } else if (key === "vide") {
    center.innerHTML = emptyHtml();
    bindEmpty();
  } else if (key.startsWith("analyse")) {
    center.innerHTML = `<div class="stage"><div class="frame" style="aspect-ratio:16/9;height:auto;width:min(100%,720px)">
      <img src="/api/projets/${j.id}/fichier/miniature.jpg" alt="" style="width:100%;height:100%;object-fit:cover;opacity:.5" onerror="this.remove()">
      <div class="shade"><div style="display:grid;gap:8px;justify-items:center;width:min(80%,360px)">
        <b id="anaMsg">${esc(j.message || "Analyse…")}</b><div class="bar" style="width:100%;height:4px"><i id="anaBar" style="width:${Math.round(j.progression * 100)}%"></i></div>
        <span class="muted num" id="anaPct">${Math.round(j.progression * 100)} %</span>
        <button class="btn" id="cancelAna" type="button">${icon("x")}Annuler l'analyse</button></div></div></div></div>`;
    $("#cancelAna").onclick = () => api("POST", `/api/projets/${j.id}/annuler`).catch((e) => toast(e.message, "err"));
  } else if (key.startsWith("erreur")) {
    center.innerHTML = `<div class="empty"><div class="dropzone">
      <h1>${j.etat === "annule" ? "Analyse annulée" : "L'analyse n'a pas abouti"}</h1>
      ${j.erreur ? `<div class="notice err">${icon("alert")}<div>${esc(j.erreur)}</div></div>` : ""}
      <button class="btn btn-primary" id="retry" type="button">${icon("redo")}Relancer l'analyse</button></div></div>`;
    $("#retry").onclick = () => api("POST", `/api/projets/${j.id}/relancer`, { analyse: S.info.reglages.analyse }).then(refresh).catch((e) => toast(e.message, "err"));
  } else if (key.startsWith("aucun")) {
    center.innerHTML = `<div class="empty"><p class="muted">Aucun moment trouvé dans cette vidéo.</p></div>`;
  } else {
    buildPlayer(j, c);
  }
}

function updateCenterLive() {
  const j = S.job;
  if (!j || !isActive(j)) return;
  const m = $("#anaMsg"), b = $("#anaBar"), p = $("#anaPct");
  if (m) m.textContent = j.message || "Analyse…";
  if (b) b.style.width = `${Math.round(j.progression * 100)}%`;
  if (p) p.textContent = `${Math.round(j.progression * 100)} %`;
}

function emptyHtml() {
  const a = S.info.reglages.analyse;
  return `<div class="empty"><div class="dropzone" id="dropzone">
    ${icon("film")}
    <h1>Glisse une vidéo ici</h1>
    <p>MP4, MOV, MKV ou WEBM. Tu peux en ajouter plusieurs : elles seront traitées l'une après l'autre.</p>
    <button class="btn btn-primary" id="pickBtn" type="button">${icon("upload")}Choisir une vidéo</button>
    <div class="form-grid">
      <label class="field full"><span>Crédit créateur (affiché en petit sur les clips si tu le veux)</span><input type="text" id="credit0" placeholder="@nomducreateur" value="${esc(S.info.reglages.credit || "")}"></label>
      ${analyseFields(a)}
    </div></div></div>`;
}

function analyseFields(a) {
  return `<label class="field"><span>Modèle de transcription</span><select data-a="modele"><option value="small" ${a.modele === "small" ? "selected" : ""}>Rapide (small)</option><option value="medium" ${a.modele === "medium" ? "selected" : ""}>Précis (medium)</option></select></label>
    <label class="field"><span>Langue</span><select data-a="langue"><option value="auto" ${a.langue === "auto" ? "selected" : ""}>Détection automatique</option><option value="fr" ${a.langue === "fr" ? "selected" : ""}>Français</option></select></label>
    <label class="field"><span>Durée minimum (s)</span><input type="number" min="10" max="120" step="5" data-a="duree_min" value="${a.duree_min}"></label>
    <label class="field"><span>Durée maximum (s)</span><input type="number" min="15" max="180" step="5" data-a="duree_max" value="${a.duree_max}"></label>
    <label class="field"><span>Nombre de clips proposés</span><input type="number" min="3" max="20" data-a="nb_clips" value="${a.nb_clips}"></label>`;
}

function bindAnalyseFields(root) {
  $$("[data-a]", root).forEach((el) => el.onchange = async () => {
    const v = el.type === "number" ? +el.value : el.value;
    S.info.reglages.analyse[el.dataset.a] = v;
    try { const s = await api("PUT", "/api/reglages", { analyse: { [el.dataset.a]: v } }); S.info.reglages.analyse = s.analyse; }
    catch (e) { toast(e.message, "err"); }
  });
}

function bindEmpty() {
  $("#pickBtn").onclick = addVideos;
  const cr = $("#credit0");
  cr.onchange = () => { S.info.reglages.credit = cr.value; api("PUT", "/api/reglages", { credit: cr.value }).catch(() => {}); };
  bindAnalyseFields($("#dropzone"));
}

/* ------------------------------------------------------------------ lecteur 9:16 + aperçu en direct */
function buildPlayer(j, c) {
  const o = c.options;
  const src = `/api/projets/${j.id}/source`;
  let layers;
  if (o.format === "flou") {
    const z = (o.flou_zoom || 100) / 100;
    layers = `<video class="bg" src="${src}" muted playsinline preload="auto"></video>
      <div class="layer" style="display:flex;align-items:center;justify-content:center;overflow:hidden"><video class="fg master" src="${src}" playsinline preload="auto" style="position:static;width:${z * 100}%;height:auto;max-width:none;object-fit:contain"></video></div>`;
  } else if (o.format === "split") {
    const top = o.split_ratio === "50/50" ? 50 : 60;
    layers = `<div class="top-half" style="top:0;height:${top}%"><video class="master" src="${src}" playsinline preload="auto"></video></div>
      <div class="bottom-half" style="top:${top}%;bottom:0">${S.info.gameplay ? `<video class="gp" src="/api/gameplay/0" muted loop playsinline preload="auto"></video>` : `<div class="gp-empty">Ajoute des vidéos de gameplay dans le dossier « gameplay » de Clipo.</div>`}</div>
      ${o.split_ligne ? `<div class="split-line" style="top:calc(${top}% - 1px)"></div>` : ""}`;
  } else {
    layers = `<video class="master" src="${src}" playsinline preload="auto"></video>`;
  }
  const ap = c.apercu || {};
  const real = !S.live && ap.etat === "pret" ? `<video class="real" src="/api/projets/${j.id}/fichier/${ap.fichier}?v=${ap.version}" playsinline autoplay loop></video><span class="badge">Aperçu réel · 5 s</span>` : "";
  $("#center").innerHTML = `
    <div class="stage"><div class="frame" id="frame">${layers}<div class="caps" id="caps"></div>${real}</div></div>
    <div class="transport">
      <div class="trow">
        <button class="btn btn-icon" id="playBtn" type="button" aria-label="Lecture (Espace)" title="Lecture / pause (Espace)">${icon("play")}</button>
        <span class="time" id="time"><b>0:00</b> / ${tc(c.fin - c.debut)}</span>
        <div class="scrub" id="scrub"><div class="track"></div><div class="fill" id="fill"></div><div class="knob" id="knob"></div></div>
        <button class="btn" id="previewBtn" type="button" title="Rendu réel des 5 premières secondes, en basse qualité">${ap.etat === "en_cours" ? icon("loader", "spin") + "Aperçu…" : icon("eye") + "Aperçu 5 s"}</button>
        ${!S.live ? `<button class="btn" id="liveBtn" type="button">Retour au direct</button>` : ""}
      </div>
      <div class="range" id="range"></div>
      <div class="trow">
        <span class="muted" style="font-size:12px">Début</span>
        <div class="nudge"><button class="btn btn-sm btn-icon" data-nudge="debut:-0.5" aria-label="Début −0,5 s">${icon("minus")}</button><span class="val num" id="vDeb">${tcf(c.debut)}</span><button class="btn btn-sm btn-icon" data-nudge="debut:0.5" aria-label="Début +0,5 s">${icon("plus")}</button></div>
        <span class="spacer"></span>
        <span class="muted num" id="vDur" style="font-size:12px">${tcf(c.fin - c.debut)}</span>
        <span class="spacer"></span>
        <span class="muted" style="font-size:12px">Fin</span>
        <div class="nudge"><button class="btn btn-sm btn-icon" data-nudge="fin:-0.5" aria-label="Fin −0,5 s">${icon("minus")}</button><span class="val num" id="vFin">${tcf(c.fin)}</span><button class="btn btn-sm btn-icon" data-nudge="fin:0.5" aria-label="Fin +0,5 s">${icon("plus")}</button></div>
      </div>
      ${ap.etat === "erreur" ? `<div class="notice err">${icon("alert")}<div>${esc(ap.erreur)}</div></div>` : ""}
      ${ap.note && !S.live ? `<p class="hint">${esc(ap.note)}</p>` : ""}
    </div>`;
  const master = $("video.master");
  const slaves = $$("#frame video:not(.master):not(.real)");
  if (o.format !== "flou" && j.largeur && j.hauteur && j.hauteur < j.largeur * 1.2) {
    // cadre centré sur le visage trouvé à l'analyse
    const boxAspect = o.format === "split" ? 9 / (16 * (o.split_ratio === "50/50" ? 0.5 : 0.6)) : 9 / 16;
    const r = Math.min(1, boxAspect / (j.largeur / j.hauteur));
    const cx = c.visage_x ?? 0.5;
    const pos = r >= 1 ? 50 : Math.max(0, Math.min(1, (cx - r / 2) / (1 - r))) * 100;
    master.style.objectPosition = `${pos}% 50%`;
  }
  master.addEventListener("loadedmetadata", () => { master.currentTime = c.debut; slaves.forEach((v) => { if (!v.classList.contains("gp")) v.currentTime = c.debut; }); });
  master.addEventListener("play", () => { $("#playBtn").innerHTML = icon("pause"); slaves.forEach((v) => v.play().catch(() => {})); });
  master.addEventListener("pause", () => { $("#playBtn").innerHTML = icon("play"); slaves.forEach((v) => v.pause()); });
  $("#playBtn").onclick = togglePlay;
  $("#previewBtn").onclick = makePreview;
  const lb = $("#liveBtn"); if (lb) lb.onclick = () => { S.live = true; renderCenter(); };
  bindScrub(master);
  drawRange();
  $$("[data-nudge]").forEach((b) => b.onclick = () => { const [k, d] = b.dataset.nudge.split(":"); setBounds(k, clip()[k] + +d); });
  const loop = () => {
    const cc = clip();
    if (!cc || !master.isConnected) return;
    if (!S.dragging && master.currentTime >= cc.fin) { master.currentTime = cc.debut; if (master.paused) { /* rien */ } }
    if (!S.dragging && master.currentTime < cc.debut - 0.3) master.currentTime = cc.debut;
    for (const v of slaves) if (!v.classList.contains("gp") && Math.abs(v.currentTime - master.currentTime) > 0.25) v.currentTime = master.currentTime;
    const t = master.currentTime - cc.debut;
    const dur = cc.fin - cc.debut;
    $("#time").innerHTML = `<b>${tc(t)}</b> / ${tc(dur)}`;
    const p = Math.max(0, Math.min(1, t / dur)) * 100;
    $("#fill").style.width = `${p}%`; $("#knob").style.left = `${p}%`;
    const ph = $("#range .play"); if (ph) ph.style.left = `${rangePos(master.currentTime)}%`;
    drawCaps(cc, t);
    S.raf = requestAnimationFrame(loop);
  };
  S.raf = requestAnimationFrame(loop);
}

function togglePlay() {
  const v = $("video.real") || $("video.master");
  if (!v) return;
  if (v.paused) v.play().catch(() => {}); else v.pause();
}

function bindScrub(master) {
  const sc = $("#scrub");
  const seek = (e) => {
    const r = sc.getBoundingClientRect(), cc = clip();
    const f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    master.currentTime = cc.debut + f * (cc.fin - cc.debut);
  };
  sc.onpointerdown = (e) => { sc.setPointerCapture(e.pointerId); seek(e); sc.onpointermove = seek; };
  sc.onpointerup = () => { sc.onpointermove = null; };
}

/* petite barre de temps : le clip et 15 s autour, poignées à glisser */
function rangeWin() {
  const c = clip(), dur = S.job.duree || c.fin + 15;
  const a = Math.max(0, c.debut - 15), b = Math.min(dur, c.fin + 15);
  return [a, Math.max(a + 1, b)];
}
function rangePos(t) { const [a, b] = rangeWin(); return ((t - a) / (b - a)) * 100; }
function drawRange() {
  const el = $("#range"), c = clip(), j = S.job;
  if (!el || !c) return;
  const [a, b] = rangeWin();
  const en = j.energie || [];
  let wave = "";
  if (en.length && j.duree) {
    const i0 = Math.floor((a / j.duree) * en.length), i1 = Math.ceil((b / j.duree) * en.length);
    wave = en.slice(i0, Math.max(i0 + 1, i1)).map((v) => `<i style="height:${Math.round(8 + v * 80)}%"></i>`).join("");
  }
  el.innerHTML = `<div class="wave">${wave}</div><div class="sel" style="left:${rangePos(c.debut)}%;width:${rangePos(c.fin) - rangePos(c.debut)}%"></div>
    <div class="h" data-h="debut" style="left:${rangePos(c.debut)}%" title="Glisser pour changer le début"></div><div class="h" data-h="fin" style="left:${rangePos(c.fin)}%" title="Glisser pour changer la fin"></div><div class="play"></div>`;
  $$(".h", el).forEach((h) => {
    h.onpointerdown = (e) => {
      e.preventDefault(); h.setPointerCapture(e.pointerId); S.dragging = true;
      const [wa, wb] = rangeWin();
      const rect = el.getBoundingClientRect();
      h.onpointermove = (ev) => {
        const t = wa + Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width)) * (wb - wa);
        const cc = clip();
        if (h.dataset.h === "debut") cc.debut = Math.min(t, cc.fin - 3); else cc.fin = Math.max(t, cc.debut + 3);
        cc.debut = Math.round(cc.debut * 10) / 10; cc.fin = Math.round(cc.fin * 10) / 10;
        const sel = $(".sel", el);
        sel.style.left = `${((cc.debut - wa) / (wb - wa)) * 100}%`; sel.style.width = `${((cc.fin - cc.debut) / (wb - wa)) * 100}%`;
        h.style.left = `${((cc[h.dataset.h] - wa) / (wb - wa)) * 100}%`;
        updateBoundsText(cc);
        const m = $("video.master"); if (m) m.currentTime = cc[h.dataset.h];
      };
      h.onpointerup = () => { h.onpointermove = null; S.dragging = false; const cc = clip(); setBounds(h.dataset.h, cc[h.dataset.h]); };
    };
  });
}
function updateBoundsText(c) {
  const d = $("#vDeb"), f = $("#vFin"), u = $("#vDur");
  if (d) d.textContent = tcf(c.debut); if (f) f.textContent = tcf(c.fin); if (u) u.textContent = tcf(c.fin - c.debut);
}
async function setBounds(key, value) {
  const c = clip();
  const body = { [key]: Math.round(value * 100) / 100 };
  try {
    const r = await api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, body);
    Object.assign(c, r.clip);
    updateBoundsText(c); drawRange(); S.clipsKey = ""; renderClips(); S.rightKey = ""; renderRight();
    const m = $("video.master"); if (m) m.currentTime = c.debut;
  } catch (e) { toast(e.message, "err"); drawRange(); }
}

async function makePreview() {
  const c = clip();
  try {
    await api("POST", `/api/projets/${S.jid}/clips/${c.n}/apercu`);
    c.apercu = { ...(c.apercu || {}), etat: "en_cours" };
    $("#previewBtn").innerHTML = icon("loader", "spin") + "Aperçu…";
    waitPreview(c.n, (c.apercu.version || 0));
  } catch (e) { toast(e.message, "err"); }
}
async function waitPreview(n, oldVersion) {
  for (let i = 0; i < 240; i++) {
    await new Promise((r) => setTimeout(r, 700));
    if (!S.job || S.n !== n) return;
    try {
      const j = await api("GET", `/api/projets/${S.jid}`);
      const c = j.clips.find((x) => x.n === n);
      if (!c) return;
      if (c.apercu.etat === "pret" && c.apercu.version !== oldVersion) {
        S.job = j; S.live = false; S.centerKey = ""; renderCenter(); return;
      }
      if (c.apercu.etat === "erreur") { S.job = j; toast(c.apercu.erreur, "err"); S.centerKey = ""; renderCenter(); return; }
    } catch { /* on réessaie */ }
  }
}

/* --- sous-titres en direct (même mise en page que le fichier .ass) --- */
const STYLE_DEF = {
  karaoke: { mots: 4, lignes: 1, poids: 800, maj: false, contour: 1.0, ombre: 2, surligne: true },
  pop: { mots: 1, lignes: 1, poids: 900, maj: true, contour: 1.2, ombre: 3, pop: true },
  boite: { mots: 3, lignes: 1, poids: 800, maj: false, contour: 0, ombre: 0, surligne: true, boite: true },
  impact: { mots: 3, lignes: 1, poids: 900, maj: true, contour: 1.6, ombre: 6, surligne: true },
  sobre: { mots: 10, lignes: 2, poids: 700, maj: false, contour: 0.35, ombre: 2 },
};
const FONT_FAM = { inter: "Inter", montserrat: "Montserrat", manrope: "Manrope" };
const cleanWord = (w, up) => { let t = w.trim().replace(/[.,;:…]+$/, "").replace(/ ,/g, ","); return up ? t.toUpperCase() : t; };
function wrapLines(toks, max = 28) {
  const lines = [[]]; let len = 0;
  toks.forEach((t, i) => { const add = t.length + (lines.at(-1).length ? 1 : 0); if (lines.at(-1).length && len + add > max) { lines.push([i]); len = t.length; } else { lines.at(-1).push(i); len += add; } });
  return lines.filter((l) => l.length);
}
function groupsFor(c) {
  const o = c.options, st = STYLE_DEF[o.style] || STYLE_DEF.karaoke;
  const per = o.style === "karaoke" ? +o.mots_karaoke || 4 : st.mots;
  const key = JSON.stringify([c.n, c.mots.length, c.texte, o.style, per]);
  if (c._gk === key) return c._groups;
  const groups = []; let cur = [];
  const flush = () => { if (cur.length) { groups.push({ words: cur }); cur = []; } };
  for (const w of c.mots) {
    if (!cleanWord(w.w, st.maj)) continue;
    if (cur.length) {
      const gap = w.s - cur.at(-1).e;
      const len = [...cur, w].map((x) => cleanWord(x.w, st.maj)).join(" ").length;
      if (cur.length >= per || gap > 0.6 || len > 28 * st.lignes || /[.!?…]$/.test(cur.at(-1).w.trim())) flush();
    }
    cur.push(w);
  }
  flush();
  groups.forEach((g, i) => {
    g.toks = g.words.map((w) => cleanWord(w.w, st.maj));
    g.lines = wrapLines(g.toks).slice(0, st.lignes);
    g.start = g.words[0].s; g.end = g.words.at(-1).e + 0.35;
    if (i > 0) groups[i - 1].end = Math.max(groups[i - 1].start + 0.2, Math.min(groups[i - 1].end, g.start));
  });
  c._gk = key; c._groups = groups;
  return groups;
}
function drawCaps(c, t) {
  const el = $("#caps");
  if (!el) return;
  const o = c.options, st = STYLE_DEF[o.style] || STYLE_DEF.karaoke;
  const g = groupsFor(c).find((x) => t >= x.start && t < x.end);
  let ai = -1;
  if (g) { for (let i = 0; i < g.words.length; i++) if (t >= g.words[i].s - 0.001) ai = i; if (ai < 0) ai = 0; }
  const k = JSON.stringify([g ? g.start : -1, ai, o, t < 3, c.accroche, S.job.credit]);
  const pb = el.querySelector(".pbar");
  if (pb) pb.style.width = `${Math.max(0, Math.min(1, t / (c.fin - c.debut))) * 100}%`;
  if (k === el.dataset.k) return;
  el.dataset.k = k;
  const H = 1920, unit = (px) => `${(px / H) * 100}cqh`;
  let size = +o.taille * (o.style === "sobre" ? 0.86 : 1) * (st.pop ? 1.12 : 1);
  const lineH = size * 1.18;
  const stroke = +o.contour * st.contour;
  const shadow = st.ombre ? `${unit(st.ombre)} ${unit(st.ombre)} 0 rgba(0,0,0,${o.style === "impact" ? 1 : 0.62})` : "none";
  let html = "";
  if (g) {
    const n = g.lines.length;
    let cy;
    if (o.position === "haut") cy = 470 + (n * lineH) / 2;
    else if (o.position === "milieu") cy = H / 2;
    else cy = H - 250 - 30 - (n * lineH) / 2;
    g.lines.forEach((ln, li) => {
      const y = cy + (li - (n - 1) / 2) * lineH;
      const words = (st.pop ? [ln.find((i) => i === ai) ?? ln[0]] : ln).map((i) => {
        let style = "";
        const active = i === ai && (st.surligne || st.pop);
        if (active && st.boite) style = `background:${o.couleur_active};color:${isLight(o.couleur_active) ? "#111" : "#fff"};padding:0 ${unit(size * 0.16)};margin:0 -${unit(size * 0.16)};`;
        else if (active && st.surligne) style = `color:${o.couleur_active};`;
        return `<span class="w ${active && st.boite ? "box" : ""} ${st.pop ? "popw" : ""}" style="${style}">${esc(g.toks[i])}</span>`;
      }).join(" ");
      html += `<div class="line" style="top:${unit(y)};font:${st.poids} ${unit(size)}/1.18 ${FONT_FAM[o.police]},sans-serif;color:${o.couleur_texte};
        -webkit-text-stroke:${stroke ? unit(stroke * 2) + " #000" : "0"};paint-order:stroke fill;text-shadow:${shadow}">${words}</div>`;
    });
  }
  if (o.accroche && c.accroche && t < 3) {
    const toks = c.accroche.split(/\s+/).filter(Boolean);
    const lines = wrapLines(toks, 22).slice(0, 3).map((ln) => ln.map((i) => esc(toks[i])).join(" "));
    html += `<div class="hook" style="font:800 ${unit(60)}/1.6 ${FONT_FAM[o.police]},sans-serif"><span>${lines.join("<br>")}</span></div>`;
  }
  if (o.credit_afficher && S.job.credit) html += `<div class="credit">${esc(S.job.credit)}</div>`;
  if (o.barre_progression) html += `<div class="pbar" style="width:0;background:${o.couleur_active}"></div>`;
  el.innerHTML = html;
  // comme à l'export : une ligne trop large est réduite pour rester dans la zone sûre
  el.querySelectorAll(".line").forEach((l) => { const r = l.clientWidth / l.scrollWidth; if (r < 1) l.style.transform = `translateY(-50%) scale(${r})`; });
  if (st.pop) { const w = el.querySelector(".popw"); if (w) w.animate([{ transform: "scale(.8)" }, { transform: "scale(1.1)", offset: 0.53 }, { transform: "scale(1)" }], { duration: 170, easing: "ease-out" }); }
}
function isLight(hex) {
  const h = (hex || "#ffffff").replace("#", "");
  const r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
  return 0.299 * r + 0.587 * g + 0.114 * b > 150;
}

/* ------------------------------------------------------------------ panneau droit */
const SEC_OPEN = JSON.parse(store.get("clipo_sections") || '{"clip":true,"format":true,"soustitres":true,"bonus":false,"export":false,"analyse":false}');
function section(id, title, body) {
  return `<details class="sec" data-sec="${id}" ${SEC_OPEN[id] ? "open" : ""}><summary>${title}${icon("chev")}</summary><div class="sec-body">${body}</div></details>`;
}
function seg(key, value, options) {
  return `<div class="seg" role="group">${options.map(([v, l]) => `<button type="button" data-opt="${key}" data-val="${v}" class="${String(value) === String(v) ? "on" : ""}" aria-pressed="${String(value) === String(v)}">${l}</button>`).join("")}</div>`;
}
function toggle(key, label, value) {
  return `<label class="toggle"><span>${label}</span><input type="checkbox" data-opt="${key}" ${value ? "checked" : ""}></label>`;
}

function renderRight() {
  const j = S.job, c = clip();
  const r = $("#right");
  let key;
  if (!j) key = "none";
  else if (j.etat !== "termine" || !c) key = `wait-${j.id}-${j.etat}`;
  else key = `clip-${j.id}-${c.n}`;
  if (key === S.rightKey) return;
  if (r.contains(document.activeElement) && document.activeElement.matches("input[type=text],textarea,input[type=number]") && key === S.rightKey) return;
  S.rightKey = key;
  if (key === "none") { r.innerHTML = `<div class="right-empty">Les réglages du clip sélectionné s'afficheront ici.</div>${section("analyse", "Analyse", `<div class="form-grid">${analyseFields(S.info.reglages.analyse)}</div>`)}`; bindAnalyseFields(r); bindSections(r); return; }
  if (key.startsWith("wait")) {
    r.innerHTML = `<div class="right-empty">${isActive(j) ? "Analyse en cours : les réglages apparaîtront quand les clips seront prêts." : "Aucun clip à régler."}</div>
      ${section("analyse", "Analyse", `<div class="form-grid">${analyseFields(S.info.reglages.analyse)}</div>`)}`;
    bindAnalyseFields(r); bindSections(r); return;
  }
  const o = c.options;
  const fav = S.info.reglages.favori;
  const musics = S.info.musiques || [];
  r.innerHTML = [
    section("clip", "Clip", `
      <label class="row"><span class="lbl">Nom</span><input type="text" id="fNom" value="${esc(c.nom)}" maxlength="60"></label>
      <label class="row"><span class="lbl">Accroche en haut (8 mots maximum)<b id="hookCount">${(c.accroche || "").split(/\s+/).filter(Boolean).length}/8</b></span><input type="text" id="fHook" value="${esc(c.accroche)}"></label>
      <div class="row"><span class="lbl">Texte : clique sur un mot mal transcrit pour le corriger</span><div class="words" id="words">${wordsHtml(c)}</div></div>
      <label class="row"><span class="lbl">Description (fichier .txt)</span><textarea id="fDesc" rows="3">${esc(c.description)}</textarea></label>
      <label class="row"><span class="lbl">Hashtags (5)</span><input type="text" id="fTags" value="${esc((c.hashtags || []).join(" "))}"></label>`),
    section("format", "Format", `
      ${seg("format", o.format, [["visage", "Visage"], ["split", "Split-screen"], ["flou", "Fond flou"]])}
      <p class="hint">${{ visage: "Plein écran : suit le visage de la personne qui parle (calculé à l'export et dans l'aperçu 5 s).", split: "La personne en haut, une vidéo du dossier gameplay en bas, sans son.", flou: "La vidéo entière au centre, la même floutée et assombrie derrière." }[o.format]}</p>
      ${o.format === "split" ? `<div class="row"><span class="lbl">Proportions (personne / gameplay)</span>${seg("split_ratio", o.split_ratio, [["50/50", "50 / 50"], ["60/40", "60 / 40"]])}</div>
        ${toggle("split_ligne", "Ligne de séparation", o.split_ligne)}
        <div class="notice">${icon("folder")}<div>${S.info.gameplay ? `${S.info.gameplay} vidéo${S.info.gameplay > 1 ? "s" : ""} de gameplay trouvée${S.info.gameplay > 1 ? "s" : ""}.` : "Aucune vidéo dans le dossier gameplay : sans elle, Clipo utilise le fond flou."} <a href="#" data-open="gameplay">Ouvrir le dossier</a></div></div>` : ""}
      ${o.format === "flou" ? `<div class="row"><span class="lbl">Zoom de la vidéo de devant<b>${o.flou_zoom} %</b></span><input type="range" min="100" max="130" step="5" data-opt="flou_zoom" value="${o.flou_zoom}"></div>` : ""}`),
    section("soustitres", "Sous-titres", `
      <div class="styles">${S.info.styles.map((s) => styleBtn(s, o)).join("")}</div>
      <div class="inline"><label class="row" style="flex:1"><span class="lbl">Police</span><select data-opt="police">${S.info.polices.map((p) => `<option value="${p.id}" ${o.police === p.id ? "selected" : ""}>${p.nom}</option>`).join("")}</select></label>
        ${o.style === "karaoke" ? `<div class="row" style="flex:1"><span class="lbl">Mots à l'écran</span>${seg("mots_karaoke", o.mots_karaoke, [[3, "3"], [4, "4"]])}</div>` : ""}</div>
      <div class="row"><span class="lbl">Taille<b class="num">${o.taille} px</b></span><input type="range" min="40" max="130" step="2" data-opt="taille" value="${o.taille}"></div>
      <div class="inline">
        <label class="row" style="flex:1"><span class="lbl">Texte</span><span class="inline"><input type="color" data-opt="couleur_texte" value="${o.couleur_texte}"><span class="num muted">${o.couleur_texte}</span></span></label>
        <label class="row" style="flex:1"><span class="lbl">Mot actif</span><span class="inline"><input type="color" data-opt="couleur_active" value="${o.couleur_active}"><span class="num muted">${o.couleur_active}</span></span></label>
      </div>
      <div class="row"><span class="lbl">Contour<b class="num">${o.contour} px</b></span><input type="range" min="0" max="14" step="1" data-opt="contour" value="${o.contour}"></div>
      <div class="row"><span class="lbl">Position</span>${seg("position", o.position, [["haut", "Haut"], ["milieu", "Milieu"], ["bas", "Bas"]])}</div>
      <div class="inline"><button class="btn" id="saveFav" type="button" style="flex:1">${icon("star")}Enregistrer en favori</button><button class="btn" id="useFav" type="button" style="flex:1" ${fav ? "" : "disabled"} title="${fav ? "" : "Aucun style favori enregistré"}">Utiliser le favori</button></div>`),
    section("bonus", "Bonus", `
      ${toggle("accroche", "Accroche en haut (3 premières secondes)", o.accroche)}
      ${toggle("jump_cuts", "Jump cuts (supprime les blancs de plus de 0,6 s)", o.jump_cuts)}
      ${toggle("zoom_punch", "Zoom punch sur les mots forts", o.zoom_punch)}
      ${toggle("barre_progression", "Barre de progression en haut", o.barre_progression)}
      ${toggle("credit_afficher", "Afficher le crédit créateur", o.credit_afficher)}
      <label class="row"><span class="lbl">Crédit créateur</span><input type="text" id="fCredit" placeholder="@nomducreateur" value="${esc(j.credit || "")}"></label>
      <label class="row"><span class="lbl">Musique de fond (dossier musique)</span><select data-opt="musique"><option value="">Aucune</option>${musics.map((m) => `<option value="${esc(m)}" ${o.musique === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>
      ${o.musique ? `<div class="row"><span class="lbl">Volume de la musique (baisse quand la personne parle)<b class="num">${o.musique_volume} %</b></span><input type="range" min="2" max="40" step="1" data-opt="musique_volume" value="${o.musique_volume}"></div>` : ""}
      <p class="hint">${musics.length ? "" : "Aucune musique trouvée. "}<a href="#" data-open="musique">Ouvrir le dossier musique</a></p>`),
    section("export", "Export", `
      <button class="btn" id="applyAll" type="button">${icon("copy")}Appliquer ces réglages à tous les clips</button>
      <p class="hint">Format : 1080 × 1920, 30 images/s, H.264 (CRF 20), son AAC 192k normalisé. Encodage : ${esc(S.info.materiel.encodage || "")}.</p>
      <div class="row"><span class="lbl">Dossier de sortie</span><span class="path">${esc(S.info.dossiers.sorties)}</span><button class="btn" type="button" data-open="sorties">${icon("folder")}Ouvrir le dossier</button></div>`),
    section("analyse", "Analyse", `<div class="form-grid">${analyseFields(S.info.reglages.analyse)}</div>
      <button class="btn" id="reanalyse" type="button">${icon("redo")}Relancer l'analyse de cette vidéo</button>
      <p class="hint">La transcription est gardée en mémoire : relancer ne la refait pas (sauf si tu changes de modèle ou de langue).</p>`),
  ].join("");
  bindSections(r);
  bindRight(c);
}

function styleBtn(s, o) {
  const st = STYLE_DEF[s.id];
  const fam = FONT_FAM[o.police];
  const sample = { karaoke: `Le <span style="color:${o.couleur_active}">secret</span> c'est`, pop: "SECRET", boite: `Le <span style="background:${o.couleur_active};color:${isLight(o.couleur_active) ? "#111" : "#fff"};padding:0 3px;border-radius:2px">secret</span>`, impact: `LE <span style="color:${o.couleur_active}">SECRET</span>`, sobre: "Le secret c'est…" }[s.id];
  const strokeW = Math.max(0, Math.min(3, (+o.contour * st.contour) / 3));
  return `<button type="button" class="style-btn ${o.style === s.id ? "on" : ""}" data-style="${s.id}" title="${esc(s.description)}">
    <span class="s" style="font-family:${fam};font-weight:${st.poids};color:${o.couleur_texte};-webkit-text-stroke:${strokeW}px #000;paint-order:stroke fill">${sample}</span><span class="n">${esc(s.nom)}</span></button>`;
}

function wordsHtml(c) {
  return c.mots.map((w, i) => i === S.editingWord
    ? `<input type="text" data-wi="${i}" value="${esc(w.w)}" size="${Math.max(3, w.w.length + 1)}">`
    : `<button type="button" data-w="${i}" title="${tcf(w.s)}">${esc(w.w)}</button>`).join("");
}

function bindSections(r) {
  $$(".sec", r).forEach((d) => d.addEventListener("toggle", () => { SEC_OPEN[d.dataset.sec] = d.open; store.set("clipo_sections", JSON.stringify(SEC_OPEN)); }));
  $$("[data-open]", r).forEach((a) => a.onclick = (e) => { e.preventDefault(); api("POST", `/api/ouvrir/${a.dataset.open}`).catch((err) => toast(err.message, "err")); });
}

const saveOpts = debounce(async (n, patch) => {
  try {
    const r = await api("PATCH", `/api/projets/${S.jid}/clips/${n}`, { options: patch });
    const c = S.job.clips.find((x) => x.n === n); if (c) c.options = r.clip.options;
  } catch (e) { toast(e.message, "err"); }
}, 250);

function setOpt(k, v, rerender = true) {
  const c = clip();
  c.options = { ...c.options, [k]: v };
  saveOpts(c.n, { [k]: v });
  if (rerender) { S.rightKey = ""; renderRight(); }
  S.centerKey = S.centerKey.replace(/-live$/, ""); renderCenter();
  const caps = $("#caps"); if (caps) caps.dataset.k = "";
}

function bindRight(c) {
  const r = $("#right");
  $$("[data-opt]", r).forEach((el) => {
    const k = el.dataset.opt;
    if (el.tagName === "BUTTON") el.onclick = () => setOpt(k, isNaN(+el.dataset.val) || k === "split_ratio" ? el.dataset.val : +el.dataset.val);
    else if (el.type === "checkbox") el.onchange = () => setOpt(k, el.checked);
    else if (el.type === "range") {
      el.oninput = () => { const lbl = el.closest(".row").querySelector(".lbl b"); if (lbl) lbl.textContent = `${el.value}${k === "flou_zoom" || k === "musique_volume" ? " %" : " px"}`; setOpt(k, +el.value, false); };
      el.onchange = () => { S.rightKey = ""; renderRight(); };
    } else if (el.type === "color") { el.oninput = () => setOpt(k, el.value, false); el.onchange = () => { S.rightKey = ""; renderRight(); }; }
    else el.onchange = () => setOpt(k, el.value);
  });
  $$("[data-style]", r).forEach((b) => b.onclick = () => setOpt("style", b.dataset.style));
  const patch = async (body) => {
    try { const res = await api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, body); Object.assign(c, res.clip); S.clipsKey = ""; renderClips(); return true; }
    catch (e) { toast(e.message, "err"); return false; }
  };
  const nom = $("#fNom");
  nom.onchange = () => patch({ nom: nom.value });
  nom.onkeydown = (e) => { if (e.key === "Enter") nom.blur(); };
  const hook = $("#fHook");
  hook.oninput = () => { const n = hook.value.split(/\s+/).filter(Boolean).length; $("#hookCount").textContent = `${n}/8`; $("#hookCount").style.color = n > 8 ? "var(--danger)" : ""; };
  hook.onchange = async () => { if (await patch({ accroche: hook.value })) { hook.value = c.accroche; $("#hookCount").textContent = `${c.accroche.split(/\s+/).filter(Boolean).length}/8`; $("#caps").dataset.k = ""; } };
  $("#fDesc").onchange = (e) => patch({ description: e.target.value });
  $("#fTags").onchange = async (e) => { if (await patch({ hashtags: e.target.value })) e.target.value = c.hashtags.join(" "); };
  const cr = $("#fCredit");
  cr.onchange = async () => {
    try { await api("PATCH", `/api/projets/${S.jid}`, { credit: cr.value }); S.job.credit = cr.value ? (cr.value.startsWith("@") ? cr.value : "@" + cr.value) : ""; cr.value = S.job.credit; $("#caps").dataset.k = ""; }
    catch (e) { toast(e.message, "err"); }
  };
  bindWords(c, patch);
  $("#saveFav").onclick = async () => {
    try { const s = await api("PUT", "/api/reglages", { favori: c.options }); S.info.reglages.favori = s.favori; toast("Style favori enregistré."); S.rightKey = ""; renderRight(); }
    catch (e) { toast(e.message, "err"); }
  };
  $("#useFav").onclick = () => {
    const fav = S.info.reglages.favori; if (!fav) return;
    c.options = { ...c.options, ...fav }; saveOpts(c.n, fav); S.rightKey = ""; renderRight(); $("#caps").dataset.k = "";
  };
  $("#applyAll").onclick = async () => {
    try {
      await saveOpts.flush?.();
      await api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, { options: c.options });
      const res = await api("POST", `/api/projets/${S.jid}/clips/${c.n}/tous`);
      S.job.clips.forEach((x) => { x.options = { ...c.options }; });
      toast(`Réglages appliqués aux ${res.nb} clips.`);
    } catch (e) { toast(e.message, "err"); }
  };
  bindAnalyseFields(r);
  $("#reanalyse").onclick = async () => {
    if (!confirm("Relancer l'analyse ? Les clips proposés seront remplacés (tes clips déjà exportés ne bougent pas).")) return;
    try { await api("POST", `/api/projets/${S.jid}/relancer`, { analyse: S.info.reglages.analyse }); S.n = null; refresh(); }
    catch (e) { toast(e.message, "err"); }
  };
}

function bindWords(c, patch) {
  const box = $("#words");
  $$("[data-w]", box).forEach((b) => b.onclick = () => {
    S.editingWord = +b.dataset.w; box.innerHTML = wordsHtml(c); bindWords(c, patch);
    const inp = $("input", box); inp.focus(); inp.select();
  });
  const inp = $("input[data-wi]", box);
  if (!inp) return;
  const done = async (save) => {
    const i = +inp.dataset.wi;
    if (S.editingWord !== i) return;
    S.editingWord = -1;
    if (save && inp.value.trim() !== c.mots[i].w) await patch({ mot: { i, w: inp.value } });
    box.innerHTML = wordsHtml(c); bindWords(c, patch);
    c._gk = ""; const caps = $("#caps"); if (caps) caps.dataset.k = "";
  };
  inp.onkeydown = (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); e.stopPropagation(); };
  inp.onblur = () => done(true);
}

/* ------------------------------------------------------------------ ajout de vidéos */
async function addVideos() {
  if (S.info.dialogue) {
    try {
      const r = await api("POST", "/api/choisir", { credit: S.info.reglages.credit, analyse: S.info.reglages.analyse });
      (r.erreurs || []).forEach((m) => toast(m, "err"));
      if (r.projets.length) { selectVideo(r.projets[0].id, false); toast(r.projets.length > 1 ? `${r.projets.length} vidéos ajoutées à la file d'attente.` : "Vidéo ajoutée : analyse en cours."); }
      refresh();
      return;
    } catch (e) { toast(e.message, "err"); return; }
  }
  $("#fileInput").click();
}

function uploadFiles(files) {
  const ok = [...files].filter((f) => /\.(mp4|mov|mkv|webm|m4v|avi)$/i.test(f.name));
  const bad = [...files].length - ok.length;
  if (bad) toast(`${bad} fichier${bad > 1 ? "s" : ""} ignoré${bad > 1 ? "s" : ""} : seules les vidéos MP4, MOV, MKV et WEBM sont acceptées.`, "err");
  ok.reduce((p, f) => p.then(() => uploadOne(f)), Promise.resolve());
}
function uploadOne(file) {
  return new Promise((resolve) => {
    const u = { name: file.name, p: 0 };
    S.uploads.push(u); renderQueue();
    const q = new URLSearchParams({ nom: file.name, credit: S.info.reglages.credit || "", analyse: JSON.stringify(S.info.reglages.analyse) });
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", "/api/envoi?" + q);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) { u.p = e.loaded / e.total; renderQueue(); } };
    const end = () => { S.uploads = S.uploads.filter((x) => x !== u); renderQueue(); resolve(); };
    xhr.onload = () => {
      let d = null; try { d = JSON.parse(xhr.responseText); } catch { /* */ }
      if (xhr.status >= 200 && xhr.status < 300) { selectVideo(d.projet.id, false); refresh(); }
      else toast((d && d.detail) || "L'envoi a échoué.", "err");
      end();
    };
    xhr.onerror = () => { toast("L'envoi a été coupé. Vérifie que Clipo est toujours ouvert.", "err"); end(); };
    xhr.send(file);
  });
}

/* ------------------------------------------------------------------ clavier, glisser-déposer */
function bindGlobal() {
  $("#addBtn").onclick = addVideos;
  $("#fileInput").onchange = (e) => { uploadFiles(e.target.files); e.target.value = ""; };
  $("#checkAll").onchange = async (e) => {
    const v = e.target.checked;
    S.job.clips.forEach((c) => { c.coche = v; });
    S.clipsKey = ""; renderClips(); renderTop();
    for (const c of S.job.clips) api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, { coche: v }).catch(() => {});
  };
  let depth = 0;
  const ov = $("#dropOverlay");
  window.addEventListener("dragenter", (e) => { if ([...(e.dataTransfer.types || [])].includes("Files")) { depth++; ov.classList.remove("hidden"); } });
  window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) ov.classList.add("hidden"); });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => { e.preventDefault(); depth = 0; ov.classList.add("hidden"); if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files); });
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
    const j = S.job;
    if (e.key === " " || e.code === "Space") { e.preventDefault(); togglePlay(); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && j && j.clips.length) {
      e.preventDefault();
      const i = j.clips.findIndex((c) => c.n === S.n);
      const k = Math.max(0, Math.min(j.clips.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)));
      selectClip(j.clips[k].n);
    } else if (e.key === "Enter" && clip() && !e.target.closest("button, a, summary")) { e.preventDefault(); setChecked(S.n, !clip().coche); }
  });
}

window.addEventListener("error", (e) => { console.error(e.error || e.message); });
window.addEventListener("unhandledrejection", (e) => { toast((e.reason && e.reason.message) || "Erreur inattendue.", "err"); });
boot();

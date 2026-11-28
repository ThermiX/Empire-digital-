/* Kairos — interface locale (HTML/JS sans dépendance, fonctionne hors ligne) */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const app = $("#app");

/* Adresses des fichiers servis par le PC (remplaçables pour un aperçu hors ligne) */
const URLS = {
  style: (id) => `/api/styles/${id}.png`,
  thumb: (jid, n, v) => `/api/projets/${jid}/clips/${n}/miniature${v ? `?v=${v}` : ""}`,
  video: (jid, n, v) => `/api/projets/${jid}/clips/${n}/video?v=${v}`,
  download: (jid, n, v) => `/api/projets/${jid}/clips/${n}/video?telecharger=1&v=${v}`,
  zip: (jid) => `/api/projets/${jid}/zip`,
  source: (jid) => `/api/projets/${jid}/source`,
  sourceDownload: (jid) => `/api/projets/${jid}/source?telecharger=1`,
  cover: (jid, n, v) => `/api/projets/${jid}/clips/${n}/couverture?v=${v}`,
  coverDownload: (jid, n, v) => `/api/projets/${jid}/clips/${n}/couverture?telecharger=1&v=${v}`,
  logo: (v) => `/api/medias/logo.png?v=${v}`,
  qr: () => `/api/qr.svg?ts=${Date.now()}`,
};
Object.assign(URLS, window.KAIROS_URLS || {});

/* Stockage du navigateur : peut être bloqué (navigation privée) */
const store = {
  get(area, k) { try { return window[area].getItem(k); } catch { return null; } },
  set(area, k, v) { try { window[area].setItem(k, v); } catch { /* ignore */ } },
  del(area, k) { try { window[area].removeItem(k); } catch { /* ignore */ } },
};

const S = {
  info: null, opts: null, file: null, jobs: [], job: null, jobKey: "", jobId: null,
  route: "", sheet: null, timers: {}, lastUploadId: null,
};

const STEPS = [
  ["telechargement", "Téléchargement"],
  ["transcription", "Transcription mot par mot"],
  ["analyse", "Recherche des moments forts"],
  ["rendu", "Recadrage et sous-titres"],
];
const IDEA_STEPS = [
  ["telechargement", "Écriture du script"],
  ["transcription", "Voix off"],
  ["analyse", "Fond et images"],
  ["rendu", "Montage et sous-titres"],
];
const isIdea = (j) => !!(j && j.source && (j.source.type === "idee" || j.type === "idee")) || (j && j.type === "idee");
const scoreHtml = (c) => (c.score == null ? `<span class="score ai">IA</span>` : `<span class="score ${scoreCls(c.score)}">${c.score}</span>`);
const STEP_SHORT = { telechargement: "Téléchargement", transcription: "Transcription", analyse: "Analyse", rendu: "Rendu" };
const STATE_NAMES = { attente: "En file d'attente", en_cours: "En cours", termine: "Terminé", erreur: "Échec", annule: "Annulé" };
const PARTS = {
  revus: ["Les plus revus", "Passages que les spectateurs YouTube rejouent le plus (courbe « Moments les plus revus »)."],
  hook: ["Accroche", "Force de la première phrase (question, chiffre, phrase choc) et énergie des 3 premières secondes."],
  energie: ["Énergie", "Pics de volume et cris, comparés au reste de la vidéo."],
  emotion: ["Émotion", "Rires, réactions et sons forts sans paroles."],
  texte: ["Phrases fortes", "Chiffres, révélations, punchlines, phrases adressées au spectateur."],
  rythme: ["Rythme", "Débit de parole et absence de blancs."],
  scenes: ["Dynamisme", "Changements de plan et mouvement à l'image."],
  ia: ["Avis IA", "Note donnée par Gemini (option)."],
};
const LANGS = [["auto", "Détection automatique"], ["fr", "Français"], ["en", "Anglais"], ["es", "Espagnol"], ["de", "Allemand"], ["it", "Italien"], ["pt", "Portugais"], ["ar", "Arabe"], ["nl", "Néerlandais"], ["tr", "Turc"], ["pl", "Polonais"], ["ru", "Russe"], ["ja", "Japonais"], ["ko", "Coréen"], ["zh", "Chinois"], ["hi", "Hindi"]];
const COLORS = ["", "#FFE81F", "#22E6C1", "#7C3AED", "#FF2E88", "#4ADE80", "#FF6B2C", "#60A5FA", "#FFFFFF"];
const CROP = [
  { id: "visage", t: "Visage qui parle", d: "Suit la personne qui parle", svg: illFace() },
  { id: "flou", t: "Fond flou", d: "Image entière, fond flouté", svg: illBlur() },
  { id: "split", t: "Écran partagé", d: "Jeu en haut, caméra en bas", svg: illSplit() },
  { id: "centre", t: "Centré", d: "Recadrage fixe au milieu", svg: illCenter() },
];
const CROP_NAMES = Object.fromEntries(CROP.map((c) => [c.id, c.t]));
const ENC = { libx264: "x264", h264_nvenc: "NVENC", h264_qsv: "Quick Sync", h264_amf: "AMF" };

/* ------------------------------------------------------------------ outils */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const icon = (name) => `<svg class="i" aria-hidden="true"><use href="#i-${name}"/></svg>`;
function tc(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
function size(b) {
  if (b >= 1e9) return (b / 1e9).toFixed(1).replace(".", ",") + " Go";
  if (b >= 1e6) return Math.round(b / 1e6) + " Mo";
  return Math.max(1, Math.round(b / 1e3)) + " Ko";
}
const scoreCls = (s) => (s >= 80 ? "hi" : s >= 60 ? "mid" : "lo");
function host(url) { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } }
function when(iso) {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const time = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return `Aujourd'hui ${time}`;
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" }) + " " + time;
}
const isActive = (j) => j && (j.etat === "en_cours" || j.etat === "attente");
const offsetOf = (c) => (c.debut_source ?? c.debut) - c.debut;

async function api(method, url, body) {
  const opt = { method, headers: {} };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(url, opt); } catch {
    throw new Error("Kairos ne répond pas. Vérifie que la fenêtre de Kairos est toujours ouverte sur le PC.");
  }
  let data = null;
  try { data = await res.json(); } catch { /* réponse vide */ }
  if (!res.ok) {
    const err = new Error((data && data.detail) || `Erreur ${res.status}`);
    err.sheet = data && data.sheet;
    throw err;
  }
  return data;
}

function showError(e) {
  if (e && e.sheet) openSheet({ type: "info", ...e.sheet });
  else toast(e.message, "err");
}

function toast(msg, type = "") {
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.innerHTML = (type === "ok" ? icon("check") : type === "err" ? icon("alert") : icon("info")) + `<span>${esc(msg)}</span>`;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), type === "err" ? 6500 : 3200);
}

async function copyText(text, label = "Copié") {
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;opacity:0";
      document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, text.length);
      const ok = document.execCommand("copy"); ta.remove();
      if (!ok) throw new Error();
    }
    toast(label, "ok");
  } catch { toast("Copie impossible : sélectionne le texte et copie-le à la main.", "err"); }
}

function fill(range) {
  const p = ((+range.value - +range.min) / (+range.max - +range.min)) * 100;
  range.style.setProperty("--p", p + "%");
}

/* ------------------------------------------------------------------ thème */
function applyTheme(t) {
  if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
  else document.documentElement.removeAttribute("data-theme");
}
applyTheme(store.get("localStorage", "cf_theme") || "dark");

/* ------------------------------------------------------------------ démarrage */
async function boot() {
  try { S.info = await api("GET", "/api/info"); } catch (e) {
    app.innerHTML = `<div class="empty"><div class="ic">${icon("alert")}</div><h2>Connexion impossible</h2><p>${esc(e.message)}</p></div>`;
    return;
  }
  S.opts = { ...S.info.options };
  try {
    const saved = JSON.parse(store.get("localStorage", "cf_opts") || "null");
    if (saved && typeof saved === "object") Object.assign(S.opts, saved);
  } catch { /* ignore */ }
  $("#ver").textContent = "v" + S.info.version;
  const openPhone = () => openSheet({ type: "phone" });
  $("#phoneBtn").addEventListener("click", openPhone);
  if (S.info.sur_pc) { $("#phoneBtnTop").classList.remove("hidden"); $("#phoneBtnTop").addEventListener("click", openPhone); }
  else $("#phoneBtn").classList.add("hidden");
  drawHw();
  window.addEventListener("hashchange", route);
  document.addEventListener("keydown", onKey);
  route();
  pollJobs();
  if (!S.info.materiel) setTimeout(refreshInfo, 2500);
}

async function refreshInfo() {
  try { S.info = { ...S.info, ...(await api("GET", "/api/info")) }; } catch { return; }
  drawHw();
  if (!S.info.materiel) setTimeout(refreshInfo, 2500);
}

function drawHw() {
  const hw = S.info && S.info.materiel;
  const el = $("#hw");
  if (!hw) { el.innerHTML = `${icon("cpu")}<span>Détection du matériel…</span>`; return; }
  const gpu = hw.cuda || (hw.encoder && hw.encoder !== "libx264");
  el.innerHTML = `${icon("cpu")}<span>${gpu ? "Carte graphique" : "Processeur"}</span><span class="mono">${esc(ENC[hw.encoder] || hw.encoder || "")}</span>`;
  el.title = `Transcription : ${hw.transcription}\nEncodage vidéo : ${hw.encodage}`;
}

const saveOpts = () => store.set("localStorage", "cf_opts", JSON.stringify(S.opts));

function onKey(e) {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement && document.activeElement.tagName);
  if (e.key === "Escape" && S.sheet) { closeSheet(); return; }
  if (e.key === "Escape" && S.feed) { closeFeed(); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (S.sheet && S.sheet.type === "clip" && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
    const b = $(`[data-go="${e.key === "ArrowLeft" ? "prev" : "next"}"]`);
    if (b && !b.disabled) b.click();
    return;
  }
  if (!S.sheet && (e.key === "n" || e.key === "N")) { location.hash = "#creer"; }
}

/* ------------------------------------------------------------------ routage */
function route() {
  const h = location.hash.replace(/^#\/?/, "");
  clearTimeout(S.timers.job);
  S.job = null; S.jobKey = ""; S.jobId = null;
  if (S.sheet) closeSheet();
  if (S.feed) closeFeed();
  app.classList.remove("has-jobbar");
  let nav = "creer";
  if (h.startsWith("projet-")) { nav = "projets"; renderJob(decodeURIComponent(h.slice(7))); }
  else if (h === "projets") { nav = "projets"; renderJobs(); }
  else if (h === "reglages") { nav = "reglages"; renderSettings(); }
  else renderCreate();
  S.route = h;
  $$("[data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === nav));
  drawRecent();
  window.scrollTo(0, 0);
}

/* ------------------------------------------------------------------ NOUVEAU PROJET */
const VOICES = [["henri", "Henri · homme"], ["denise", "Denise · femme"], ["remy", "Rémy · homme, énergique"], ["vivienne", "Vivienne · femme, énergique"]];
const BACKGROUNDS = [["degrade", "Fond animé"], ["stock", "Vidéos d'illustration (Pexels)"]];
const YT_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z"/></svg>`;

function ideaState() {
  if (!S.idea) {
    let saved = null;
    try { saved = JSON.parse(store.get("localStorage", "cf_idea") || "null"); } catch { /* ignore */ }
    S.idea = { voix: "henri", duree: 45, fond: "degrade", ...(saved || {}) };
  }
  return S.idea;
}

function renderCreate() {
  const mode = store.get("localStorage", "cf_mode") === "idee" ? "idee" : "video";
  const canPaste = !!(navigator.clipboard && navigator.clipboard.readText && window.isSecureContext);
  const id = ideaState();
  app.innerHTML = `
  <div class="home">
    <section class="hero">
      <span class="pill-badge">${icon("bolt")}<span>IA de clipping</span><span class="sep">·</span><span>100 % gratuite</span><span class="sep xs-hide">·</span><span class="xs-hide">sur ton PC</span></span>
      <h1>Transforme tes vidéos en <span class="grad-text">clips viraux</span>, automatiquement.</h1>
      <p class="lead">Colle une URL YouTube ou décris une idée. Kairos trouve les meilleurs moments, découpe, sous-titre et monte des vidéos prêtes à poster sur TikTok, Reels et Shorts.</p>
      <div class="modes" role="tablist" aria-label="Type de création">
        <button type="button" role="tab" data-mode="video" class="${mode === "video" ? "on" : ""}" aria-selected="${mode === "video"}">${icon("scissors")}Clips d'une vidéo</button>
        <button type="button" role="tab" data-mode="idee" class="${mode === "idee" ? "on" : ""}" aria-selected="${mode === "idee"}">${icon("sparkles")}Vidéo d'une idée</button>
      </div>

      <div id="modeVideo" class="${mode === "video" ? "" : "hidden"}">
        <label class="urlbar" for="links">
          <span class="yt">${YT_SVG}</span>
          <textarea id="links" rows="1" placeholder="Colle une URL YouTube ici…" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go"></textarea>
          <button class="btn btn-primary go" id="go" type="button">Créer${icon("bolt")}</button>
        </label>
        <div id="linkPreview"></div>
        <div id="fileZone"></div>
        <div class="upload hidden" id="upBar"><div class="bar"><i style="width:0%"></i></div><p class="hint mono" id="upTxt" style="margin-top:6px"></p></div>
        <div class="under-bar">
          ${canPaste ? `<button type="button" id="pasteBtn">Coller le lien</button>` : ""}
          <button type="button" id="pickFile">Importer une vidéo</button>
          <button type="button" id="goVideo">Télécharger seulement la vidéo</button>
        </div>
        <input type="file" id="fileInput" accept="video/*,.mkv,.mov,.mp4,.webm,.avi,.ts,.flv" class="sr">
      </div>

      <div id="modeIdee" class="${mode === "idee" ? "" : "hidden"}">
        <div class="idea-card">
          <textarea id="ideaText" placeholder="Décris la vidéo que tu veux créer… (ex. : 3 erreurs d'argent à éviter à 20 ans)\nOu colle directement ton texte de voix off."></textarea>
          <div class="chips">
            <label class="chip-select">${icon("mic")}<select id="ideaVoice" aria-label="Voix">${VOICES.map(([v, l]) => `<option value="${v}" ${id.voix === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            <label class="chip-select">${icon("clock")}<select id="ideaDur" aria-label="Durée">${[30, 45, 60].map((v) => `<option value="${v}" ${+id.duree === v ? "selected" : ""}>${v} s</option>`).join("")}</select></label>
            <label class="chip-select">${icon("film")}<select id="ideaBg" aria-label="Fond">${BACKGROUNDS.map(([v, l]) => `<option value="${v}" ${id.fond === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            <span class="chip-select" style="padding:0 12px"><span class="k">Format</span> 9:16</span>
          </div>
          <button class="btn btn-primary cta-big" id="goIdea" type="button">Générer${icon("bolt")}</button>
          <p class="hint" style="margin:0">${S.info.gemini
            ? "Kairos écrit le script avec Gemini, fait la voix off, le fond, les sous-titres et la musique."
            : "Ton propre texte (40 mots ou plus) : aucune clé nécessaire. Pour qu'une idée courte devienne un script, ajoute la clé Gemini gratuite dans Réglages."}</p>
        </div>
      </div>

      <div class="perks"><span>${icon("bolt")}100 % automatique</span><span>${icon("phone")}Optimisé TikTok</span><span>${icon("check")}Prêt à poster</span></div>
    </section>

    <section class="settings-block">
      <div class="row"><span class="label grow">Réglages des clips</span><span class="recap hide-sm" id="recap" style="font-family:var(--mono);font-size:12px;color:var(--ink-3)"></span></div>
      <div class="panel settings-list" id="rows" aria-label="Réglages du projet"></div>
    </section>

    <section class="showcase">
      <div class="phone" id="phoneDemo"></div>
      <div class="show-copy">
        <div class="section-title" style="justify-items:start;text-align:left">
          <span class="eyebrow">Le résultat</span>
          <h2>Des clips <span class="grad-text">prêts à poster</span>, sans montage.</h2>
          <p>Chaque clip sort en 1080 × 1920 avec sous-titres animés, accroche, zooms, sons, titre, description et hashtags.</p>
        </div>
        <div class="stat"><span class="ic">${icon("target")}</span><div><b>Score viral de 0 à 100</b><span>Énergie, rires, phrases fortes, moments les plus revus</span></div></div>
        <div class="stat"><span class="ic">${icon("captions")}</span><div><b>Sous-titres mot par mot</b><span>7 styles, emojis, couleur au choix</span></div></div>
        <div class="stat"><span class="ic">${icon("clock")}</span><div><b>7 à 30 clips par vidéo</b><span>De 15 à 90 secondes, jamais coupés au milieu d'une phrase</span></div></div>
      </div>
    </section>

    <section class="stack" style="gap:22px">
      <div class="section-title"><span class="eyebrow">Tout est inclus</span><h2>Le seul outil dont tu as besoin.</h2></div>
      <div class="features">
        ${[
          ["target", "Meilleurs moments", "L'IA écoute, lit et regarde : pics d'énergie, rires, punchlines et passages que YouTube rejoue le plus."],
          ["user", "Visage qui parle", "Le cadrage 9:16 suit la personne qui parle. Ou fond flou, écran partagé jeu + caméra, centré."],
          ["captions", "Sous-titres animés", "Mot par mot, 7 styles pros, emojis automatiques, accroche affichée au début."],
          ["scissors", "Montage automatique", "Coupe des blancs et des « euh », zooms dynamiques, whoosh et pop, ta musique et ton logo."],
          ["sparkles", "Vidéo depuis une idée", "Une idée ou un texte devient une vidéo complète : voix off, fond, sous-titres et musique."],
          ["hash", "Titres et hashtags", "3 titres au choix, description, hashtags et couverture pour chaque clip."],
        ].map(([ic, t, d]) => `<div class="feature"><span class="ic">${icon(ic)}</span><h3>${t}</h3><p>${d}</p></div>`).join("")}
      </div>
    </section>

    <section class="stack" style="gap:22px">
      <div class="section-title"><span class="eyebrow">Comment ça marche</span><h2>3 étapes, quelques minutes.</h2></div>
      <div class="steps3">
        <div class="step3"><b>Colle ton lien</b><span>Une vidéo YouTube, un live Twitch ou Kick, ou une vidéo de ta galerie.</span></div>
        <div class="step3"><b>Kairos travaille</b><span>Transcription, meilleurs moments, recadrage, sous-titres et montage, tout seul.</span></div>
        <div class="step3"><b>Télécharge et poste</b><span>Regarde tes clips en plein écran, copie le texte, enregistre dans ta galerie.</span></div>
      </div>
    </section>
    <p class="foot">Kairos ${esc(S.info.version)} · tourne sur ton PC · gratuit, sans abonnement</p>
  </div>`;

  renderFileZone();
  drawRows();
  drawPhone();
  $$("[data-mode]").forEach((b) => b.addEventListener("click", () => {
    const m = b.dataset.mode;
    store.set("localStorage", "cf_mode", m);
    $$("[data-mode]").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", x === b); });
    $("#modeVideo").classList.toggle("hidden", m !== "video");
    $("#modeIdee").classList.toggle("hidden", m !== "idee");
  }));
  const links = $("#links");
  links.value = store.get("sessionStorage", "cf_links") || "";
  const grow = () => { links.style.height = "auto"; links.style.height = Math.min(120, links.scrollHeight) + "px"; };
  links.addEventListener("input", () => { store.set("sessionStorage", "cf_links", links.value); grow(); recap(); previewLink(); });
  links.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && links.value.trim() && !links.value.includes("\n")) { e.preventDefault(); launch(); } });
  grow();
  previewLink();
  const paste = $("#pasteBtn");
  if (paste) paste.addEventListener("click", async () => {
    try {
      const t = (await navigator.clipboard.readText()).trim();
      if (!t) { toast("Le presse-papiers est vide.", "err"); return; }
      links.value = (links.value.trim() ? links.value.trim() + "\n" : "") + t;
      links.dispatchEvent(new Event("input"));
    } catch { toast("Autorise l'accès au presse-papiers, ou colle avec un appui long.", "err"); }
  });
  $("#pickFile").addEventListener("click", () => $("#fileInput").click());
  $("#go").addEventListener("click", (e) => { e.preventDefault(); launch(); });
  $("#goVideo").addEventListener("click", () => launch(true));
  $("#fileInput").addEventListener("change", (e) => {
    if (!e.target.files[0]) return;
    S.file = e.target.files[0];
    renderFileZone(); recap();
    launch();
  });
  // mode idée
  const idea = $("#ideaText");
  idea.value = store.get("sessionStorage", "cf_idea_text") || "";
  idea.addEventListener("input", () => store.set("sessionStorage", "cf_idea_text", idea.value));
  const saveIdea = () => store.set("localStorage", "cf_idea", JSON.stringify(S.idea));
  $("#ideaVoice").addEventListener("change", (e) => { S.idea.voix = e.target.value; saveIdea(); });
  $("#ideaDur").addEventListener("change", (e) => { S.idea.duree = +e.target.value; saveIdea(); });
  $("#ideaBg").addEventListener("change", (e) => { S.idea.fond = e.target.value; saveIdea(); });
  $("#goIdea").addEventListener("click", launchIdea);

  document.ondragover = (e) => { e.preventDefault(); const z = $(".drop"); if (z) z.classList.add("over"); };
  document.ondragleave = (e) => { if (!e.relatedTarget) { const z = $(".drop"); if (z) z.classList.remove("over"); } };
  document.ondrop = (e) => {
    e.preventDefault();
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (!f || S.route === "reglages") return;
    S.file = f;
    if (S.route && S.route !== "creer") location.hash = "#creer"; else { renderFileZone(); recap(); launch(); }
  };
  recap();
}

/* Le téléphone de l'accueil montre ton dernier clip (ou une démo animée) */
function drawPhone() {
  const el = $("#phoneDemo");
  if (!el) return;
  const j = (S.jobs || []).find((x) => x.miniature && x.nb_clips > 0);
  const n = j ? parseInt(j.miniature.slice(5, 7), 10) : 0;
  const key = j ? `${j.id}-${n}` : "demo";
  if (el.dataset.key === key) return;
  el.dataset.key = key;
  const media = j
    ? `<video muted loop playsinline autoplay preload="metadata" poster="${URLS.thumb(j.id, n)}" src="${URLS.video(j.id, n, 1)}"></video>`
    : `<div class="demo-clip"><span class="emo">🤯</span><span class="cap">Personne ne <b>te dit</b> ça</span></div>`;
  el.innerHTML = `<div class="screen"><span class="notch"></span>${media}
    <div class="ui"><svg viewBox="0 0 24 24"><path d="M12 21s-7.5-4.6-9.5-9.3C1.2 8.5 3.3 5 6.8 5c2 0 3.4 1.1 5.2 3 1.8-1.9 3.2-3 5.2-3 3.5 0 5.6 3.5 4.3 6.7C19.5 16.4 12 21 12 21z"/></svg>344K
    <svg viewBox="0 0 24 24"><path d="M4 5h16v11H8l-4 4z"/></svg>5 622
    <svg viewBox="0 0 24 24"><path d="M14 4l7 7-7 7v-4c-5 0-8 1.5-10 5 0-6 3-10 10-11z"/></svg>Partager</div>
    <div class="handle">@toncompte · ${j ? esc(j.titre).slice(0, 40) : "Ton prochain clip viral"}</div></div>`;
  const v = $("video", el);
  if (v) v.play().catch(() => {});
}

async function launchIdea() {
  const txt = $("#ideaText").value.trim();
  if (txt.length < 8) { toast("Décris ton idée ou colle ton texte.", "err"); $("#ideaText").focus(); return; }
  const btn = $("#goIdea");
  btn.disabled = true;
  try {
    const r = await api("POST", "/api/idees", { texte: txt, voix: S.idea.voix, duree: S.idea.duree, fond: S.idea.fond, options: S.opts });
    store.del("sessionStorage", "cf_idea_text");
    toast("Kairos crée ta vidéo", "ok");
    location.hash = `#projet-${r.projet.id}`;
    pollJobs();
  } catch (e) {
    showError(e);
  } finally {
    if (btn.isConnected) btn.disabled = false;
  }
}

/* Dès qu'un lien est collé : vignette, titre et durée de la vidéo */
function previewLink() {
  clearTimeout(S.timers.link);
  const box = $("#linkPreview");
  if (!box) return;
  const items = $("#links").value.split(/\s+/).map((x) => x.trim()).filter(Boolean);
  if (!items.length) { box.innerHTML = ""; return; }
  if (items.length > 1) {
    box.innerHTML = `<div class="link-card multi">${icon("layers")}<span>${items.length} liens : les vidéos seront découpées l'une après l'autre.</span></div>`;
    return;
  }
  const url = items[0];
  if (!/^(https?:\/\/|www\.)\S+\.\S+/i.test(url)) { box.innerHTML = ""; return; }
  if (S.linkInfo && S.linkInfo.url === url) { drawLinkCard(S.linkInfo); return; }
  box.innerHTML = `<div class="link-card loading"><div class="thumb"></div><div class="meta"><div class="s">Recherche de la vidéo…</div><div class="bar indet" style="margin-top:8px"><i></i></div></div></div>`;
  S.timers.link = setTimeout(async () => {
    try {
      const info = await api("GET", "/api/lien?url=" + encodeURIComponent(url));
      S.linkInfo = { url, ...info };
    } catch (e) {
      S.linkInfo = { url, erreur: e.message };
    }
    if ($("#links") && $("#links").value.trim() === url) drawLinkCard(S.linkInfo);
  }, 450);
}

function drawLinkCard(info) {
  const box = $("#linkPreview");
  if (!box) return;
  if (info.erreur) {
    box.innerHTML = `<div class="notice err" style="margin-top:10px">${icon("alert")}<div>${esc(info.erreur)}</div></div>`;
    return;
  }
  box.innerHTML = `<div class="link-card">
    <div class="thumb" ${info.miniature ? `style="background-image:url('${esc(info.miniature)}')"` : ""}>${info.duree ? `<span class="tc">${tc(info.duree)}</span>` : ""}</div>
    <div class="meta">
      <div class="t">${esc(info.titre)}</div>
      <div class="s">${esc(info.auteur || "")}${info.auteur && info.site ? " · " : ""}${esc(info.site || "")}</div>
      ${info.direct ? `<div class="warn">${icon("alert")}Live en cours : attends la fin du live.</div>` : `<div class="ok">${icon("check")}Vidéo trouvée · prête à être découpée</div>`}
    </div></div>`;
}

const styleName = (id) => (S.info.styles.find((s) => s.id === id) || {}).nom || id;
const MODEL_NAMES = { rapide: "Rapide", equilibre: "Équilibré", precis: "Précis" };
const SIZE_NAMES = { s: "petit", m: "moyen", l: "grand" };

function drawRows() {
  const el = $("#rows");
  if (!el) return;
  const o = S.opts;
  const lang = (LANGS.find(([v]) => v === o.langue) || [0, o.langue])[1];
  const rows = [
    ["sortie", "film", "Clips", `${o.nb_clips} clips · ${o.duree} s chacun · ${o.fps} i/s`],
    ["cadrage", "crop", "Cadrage 9:16", CROP_NAMES[o.recadrage] + (o.recadrage === "split" ? ` · jeu ${Math.round(o.split_ratio * 100)} %` : "")],
    ["effets", "wand", "Montage et effets", effectsSummary()],
    ["soustitres", "captions", "Sous-titres", `${styleName(o.style)} · ${o.mots_par_ligne} mot${o.mots_par_ligne > 1 ? "s" : ""} · ${SIZE_NAMES[o.taille] || o.taille}${o.emojis ? " · emojis" : ""}`],
    ["avance", "sliders", "Avancé", `Transcription ${MODEL_NAMES[o.modele] || o.modele} · ${lang} · ${o.qualite === "max" ? "meilleure qualité" : o.qualite + "p"}`],
  ];
  el.innerHTML = rows.map(([k, ic, t, v]) => `<button class="srow-btn" type="button" data-opt="${k}"><span class="ic">${icon(ic)}</span><span class="txt"><b>${t}</b><span>${esc(v)}</span></span>${icon("chev")}</button>`).join("");
  $$("[data-opt]", el).forEach((b) => b.addEventListener("click", () => openSheet({ type: "opt", group: b.dataset.opt })));
}

function effectsSummary() {
  const o = S.opts, m = (S.info && S.info.medias) || {};
  const bits = [];
  if (o.coupes) bits.push("coupe des blancs");
  if (o.zooms) bits.push("zooms");
  if (o.sons) bits.push("sons");
  if (o.musique && m.musique) bits.push("musique");
  if (o.logo && m.logo) bits.push("logo");
  return bits.length ? bits.join(" · ") : "Aucun effet";
}

function changed() { saveOpts(); drawRows(); recap(); }

function recap() {
  const el = $("#recap");
  if (!el) return;
  const o = S.opts;
  const n = ($("#links").value.split(/\s+/).filter(Boolean).length) + (S.file ? 1 : 0);
  el.innerHTML = `${n > 1 ? `${n} vidéos · ` : ""}<b>${o.nb_clips} clips</b> · ${o.duree} s · ${esc(CROP_NAMES[o.recadrage])} · ${esc(styleName(o.style))}`;
}

const sw = (key, title, sub) =>
  `<label class="switch-row"><span class="txt">${title}<small>${sub}</small></span><span class="switch"><input type="checkbox" data-k="${key}" ${S.opts[key] ? "checked" : ""}><span></span></span></label>`;

function pick(sel, fn) {
  const root = $(sel);
  if (!root) return;
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-v]");
    if (!b) return;
    $$("[data-v]", root).forEach((x) => { x.classList.toggle("on", x === b); if (x.hasAttribute("aria-pressed")) x.setAttribute("aria-pressed", x === b); });
    fn(b.dataset.v);
    changed();
  });
}
function bindSelect(sel, key, cast = String) {
  const el = $(sel);
  if (el) el.addEventListener("change", () => { S.opts[key] = cast(el.value); changed(); });
}

/* ---- panneaux de réglages (en bas de l'écran sur téléphone) ---- */
function drawOptSheet(group) {
  const o = S.opts;
  const sh = $("#sheet");
  sh.classList.add("opt");
  const titles = { sortie: "Clips", cadrage: "Cadrage 9:16", soustitres: "Sous-titres", avance: "Réglages avancés", effets: "Montage et effets" };
  let body = "";
  if (group === "sortie") {
    body = `
      <div class="field">
        <div class="label">Nombre de clips <span class="val mono" id="nbVal">${o.nb_clips}</span></div>
        <input type="range" id="nb" min="7" max="30" step="1" value="${o.nb_clips}" aria-label="Nombre de clips">
        <div class="ticks"><span>7</span><span>15</span><span>23</span><span>30</span></div>
      </div>
      <div class="field">
        <div class="label">Durée visée <span class="val mono" id="durVal">${o.duree} s</span></div>
        <input type="range" id="dur" min="15" max="90" step="5" value="${o.duree}" aria-label="Durée de chaque clip">
        <div class="ticks"><span>15 s</span><span>30</span><span>45</span><span>60</span><span>75</span><span>90 s</span></div>
      </div>
      <div class="field"><span class="label">Images par seconde</span>
        <div class="seg full" id="fpsSeg">${[[30, "30 i/s"], [60, "60 i/s · jeux"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${+o.fps === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
      <p class="hint">Chaque clip commence sur une phrase et se termine sur une phrase complète. Aucun chevauchement entre les clips.</p>`;
  } else if (group === "cadrage") {
    body = `
      <div class="tiles crop" id="crop">
        ${CROP.map((m) => `<button type="button" class="tile ${o.recadrage === m.id ? "on" : ""}" data-v="${m.id}" aria-pressed="${o.recadrage === m.id}"><div class="ill">${m.svg}</div><div class="t">${m.t}</div><div class="d">${m.d}</div></button>`).join("")}
      </div>
      <div class="grid-2 ${o.recadrage === "split" ? "" : "hidden"}" id="splitOpts">
        <label class="field"><span class="label">Caméra du streamer</span>
          <select class="input" id="facecam">${[["auto", "Automatique"], ["haut-gauche", "Haut gauche"], ["haut-droite", "Haut droite"], ["bas-gauche", "Bas gauche"], ["bas-droite", "Bas droite"]].map(([v, l]) => `<option value="${v}" ${o.facecam === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="field"><span class="label">Part du jeu</span>
          <select class="input" id="ratio">${[[0.5, "50 %"], [0.6, "60 %"], [0.67, "67 %"]].map(([v, l]) => `<option value="${v}" ${Math.abs(o.split_ratio - v) < 0.02 ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      </div>`;
  } else if (group === "effets") {
    const m = S.info.medias || {};
    body = `
      <div>
        ${sw("coupes", "Couper les blancs et les « euh »", "Rythme plus nerveux : les silences et les hésitations disparaissent")}
        ${sw("zooms", "Zooms dynamiques", "Zoom sur les mots forts et à chaque coupe, comme sur TikTok")}
        ${sw("sons", "Effets sonores", "Un « whoosh » au début, un « pop » sur les mots forts")}
        ${m.musique ? sw("musique", "Musique de fond", `${esc(m.musique.nom)} · le volume baisse quand quelqu'un parle`) : `<div class="switch-row" style="cursor:default"><span class="txt">Musique de fond<small>Ajoute ta musique dans Réglages → Habillage.</small></span></div>`}
        ${m.logo ? sw("logo", "Ton logo sur les clips", "En filigrane, dans un coin") : `<div class="switch-row" style="cursor:default"><span class="txt">Ton logo<small>Ajoute ton logo dans Réglages → Habillage.</small></span></div>`}
      </div>
      ${m.logo ? `<div class="field"><span class="label">Position du logo</span>
        <div class="seg full" id="logoPos">${[["haut-gauche", "Haut gauche"], ["haut-droite", "Haut droite"], ["bas-gauche", "Bas gauche"], ["bas-droite", "Bas droite"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${o.logo_position === v ? "on" : ""}">${l}</button>`).join("")}</div></div>` : ""}`;
  } else if (group === "soustitres") {
    body = `
      <div class="tiles styles" id="styles">
        ${S.info.styles.map((st) => `<button type="button" class="tile ${o.style === st.id ? "on" : ""}" data-v="${st.id}" aria-pressed="${o.style === st.id}" title="${esc(st.description)}"><img src="${URLS.style(st.id)}" alt="" loading="lazy"><div class="t">${esc(st.nom)}</div></button>`).join("")}
      </div>
      <div class="field"><span class="label">Couleur du mot prononcé</span>
        <div class="swatches" id="colors">${COLORS.map((c) => `<button type="button" class="swatch ${c ? "" : "auto"} ${o.couleur === c ? "on" : ""}" data-v="${c}" ${c ? `style="background:${c}" aria-label="Couleur ${c}"` : `aria-label="Couleur du style"`}>${c ? "" : "A"}</button>`).join("")}</div></div>
      <div class="field"><span class="label">Mots à l'écran</span>
        <div class="seg full" id="mpl">${[1, 2, 3, 4].map((v) => `<button type="button" data-v="${v}" class="${o.mots_par_ligne === v ? "on" : ""}">${v}</button>`).join("")}</div></div>
      <div class="grid-2">
        <div class="field"><span class="label">Taille</span>
          <div class="seg full" id="size">${[["s", "S"], ["m", "M"], ["l", "L"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${o.taille === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
        <div class="field"><span class="label">Position</span>
          <div class="seg full" id="pos">${[["auto", "Auto"], ["haut", "Haut"], ["milieu", "Mil."], ["bas", "Bas"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${o.position === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
      </div>
      <div>
        ${sw("majuscules", "Majuscules", "Plus percutant sur les styles gras")}
        ${sw("emojis", "Emojis automatiques", "Sur les mots clés : argent, secret, incroyable…")}
        ${sw("hook_ecran", "Accroche au début", "Le titre s'affiche pendant les 3 premières secondes")}
        ${sw("barre_progression", "Barre de progression", "Fine barre en bas du clip")}
      </div>`;
  } else {
    body = `
      <label class="field"><span class="label">Transcription</span>
        <select class="input" id="model">${S.info.modeles.map((m) => `<option value="${m.id}" ${o.modele === m.id ? "selected" : ""}>${esc(m.nom)}${m.telecharge ? "" : " · à télécharger"}</option>`).join("")}</select></label>
      <p class="hint" style="margin-top:-6px">Rapide convient aux petits PC. Précis donne le meilleur texte, surtout avec une carte NVIDIA.</p>
      <div class="grid-2">
        <label class="field"><span class="label">Langue</span>
          <select class="input" id="lang">${LANGS.map(([v, l]) => `<option value="${v}" ${o.langue === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="field"><span class="label">Qualité</span>
          <select class="input" id="quality">${[["720", "720p"], ["1080", "1080p (conseillé)"], ["1440", "1440p"], ["max", "Meilleure"]].map(([v, l]) => `<option value="${v}" ${o.qualite === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="field"><span class="label">Analyser à partir de</span><input class="input mono" id="from" placeholder="0:00" value="${esc(o.debut)}" inputmode="numeric"></label>
        <label class="field"><span class="label">Jusqu'à</span><input class="input mono" id="to" placeholder="fin" value="${esc(o.fin)}" inputmode="numeric"></label>
      </div>
      <p class="hint" style="margin-top:-6px">La plage sert à ne traiter qu'un passage d'un long live.</p>
      ${S.info.gemini ? `<div>${sw("gemini", "Affiner avec Gemini", "Classement et titres revus par l'IA (clé enregistrée)")}</div>` : `<p class="hint">Option : une clé Gemini gratuite dans Réglages permet à l'IA d'affiner le classement et les titres.</p>`}`;
  }
  sh.innerHTML = `<div class="sheet-grip hide-lg"></div>${bar(titles[group])}<div class="sheet-body stack">${body}</div>
    <div class="sheet-foot"><button class="btn btn-primary btn-lg" type="button" data-done>Terminé</button></div>`;
  $("[data-close]", sh).addEventListener("click", closeSheet);
  $("[data-done]", sh).addEventListener("click", closeSheet);
  const nb = $("#nb"), dur = $("#dur");
  if (nb) {
    [nb, dur].forEach(fill);
    nb.addEventListener("input", () => { o.nb_clips = +nb.value; $("#nbVal").textContent = nb.value; fill(nb); changed(); });
    dur.addEventListener("input", () => { o.duree = +dur.value; $("#durVal").textContent = dur.value + " s"; fill(dur); changed(); });
  }
  pick("#fpsSeg", (v) => { o.fps = +v; });
  pick("#logoPos", (v) => { o.logo_position = v; });
  pick("#crop", (v) => { o.recadrage = v; $("#splitOpts").classList.toggle("hidden", v !== "split"); });
  pick("#styles", (v) => { o.style = v; });
  pick("#colors", (v) => { o.couleur = v; });
  pick("#mpl", (v) => { o.mots_par_ligne = +v; });
  pick("#size", (v) => { o.taille = v; });
  pick("#pos", (v) => { o.position = v; });
  bindSelect("#facecam", "facecam"); bindSelect("#ratio", "split_ratio", Number); bindSelect("#model", "modele");
  bindSelect("#lang", "langue"); bindSelect("#quality", "qualite");
  const from = $("#from"), to = $("#to");
  if (from) { from.addEventListener("input", (e) => { o.debut = e.target.value; changed(); }); to.addEventListener("input", (e) => { o.fin = e.target.value; changed(); }); }
  $$(".switch input", sh).forEach((inp) => inp.addEventListener("change", () => { o[inp.dataset.k] = inp.checked; changed(); }));
}

function renderFileZone() {
  const z = $("#fileZone");
  if (!z) return;
  const desktop = matchMedia("(hover: hover) and (pointer: fine)").matches;
  if (S.file) {
    z.innerHTML = `<div class="file-chip">${icon("film")}<span class="name">${esc(S.file.name)}</span><span class="mono small faint">${size(S.file.size)}</span><button class="btn btn-ghost btn-icon" id="rmFile" type="button" aria-label="Retirer le fichier">${icon("x")}</button></div>`;
    $("#rmFile").addEventListener("click", () => { S.file = null; $("#fileInput").value = ""; renderFileZone(); recap(); });
  } else if (desktop) {
    z.innerHTML = `<div class="drop" id="drop" role="button" tabindex="0">${icon("upload")}<span>Ou glisse une vidéo ici</span></div>`;
    const d = $("#drop");
    d.addEventListener("click", () => $("#fileInput").click());
    d.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("#fileInput").click(); } });
  } else {
    z.innerHTML = "";
  }
}

async function launch(videoOnly = false) {
  const btn = $("#go");
  const links = $("#links").value.split(/\s+/).map((s) => s.trim()).filter(Boolean);
  if (videoOnly && !links.length) { toast("Colle d'abord le lien de la vidéo YouTube.", "err"); $("#links").focus(); return; }
  if (!S.file && !links.length) { toast("Colle un lien ou choisis une vidéo.", "err"); $("#links").focus(); return; }
  btn.disabled = true;
  try {
    if (S.file && !videoOnly) await uploadFile(S.file);
    if (links.length) {
      const r = await api("POST", "/api/projets", { liens: links, options: { ...S.opts, seulement_video: videoOnly } });
      if (r.refuses && r.refuses.length) toast(`${r.refuses.length} ligne(s) ignorée(s) : ce n'étaient pas des liens.`, "err");
      $("#links").value = ""; store.del("sessionStorage", "cf_links");
      toast(r.projets.length > 1 ? `${r.projets.length} vidéos ajoutées à la file d'attente` : "Projet lancé", "ok");
      location.hash = r.projets.length === 1 && !S.lastUploadId ? `#projet-${r.projets[0].id}` : "#projets";
    } else if (S.lastUploadId) {
      location.hash = `#projet-${S.lastUploadId}`;
    }
    S.lastUploadId = null;
    pollJobs();
  } catch (e) {
    showError(e);
  } finally {
    if (btn.isConnected) btn.disabled = false;
  }
}

function uploadFile(file) {
  return new Promise((resolve, reject) => {
    const bar = $("#upBar"), txt = $("#upTxt");
    bar.classList.remove("hidden");
    const xhr = new XMLHttpRequest();
    const q = new URLSearchParams({ nom: file.name, options: JSON.stringify(S.opts) });
    xhr.open("PUT", "/api/envoi?" + q.toString());
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    const t0 = Date.now();
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const p = e.loaded / e.total;
      $("i", bar).style.width = (p * 100).toFixed(1) + "%";
      const speed = e.loaded / Math.max(0.5, (Date.now() - t0) / 1000);
      txt.textContent = `Envoi ${Math.round(p * 100)} % · ${size(e.loaded)} / ${size(e.total)} · ${size(speed)}/s`;
    };
    xhr.onload = () => {
      bar.classList.add("hidden");
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* */ }
      if (xhr.status >= 200 && xhr.status < 300) {
        S.file = null; renderFileZone();
        S.lastUploadId = data.projet.id;
        toast("Vidéo reçue, projet lancé", "ok");
        resolve();
      } else reject(new Error((data && data.detail) || "L'envoi a échoué."));
    };
    xhr.onerror = () => { bar.classList.add("hidden"); reject(new Error("L'envoi a été coupé. Vérifie le Wi-Fi puis réessaie.")); };
    txt.textContent = "Envoi de la vidéo…";
    xhr.send(file);
  });
}

/* ------------------------------------------------------------------ liste des projets */
async function pollJobs() {
  clearTimeout(S.timers.jobs);
  try {
    const r = await api("GET", "/api/projets");
    S.jobs = r.projets;
    const active = S.jobs.filter(isActive).length;
    $$("[data-badge]").forEach((b) => { b.textContent = active; b.classList.toggle("hidden", !active); });
    $$("[data-count]").forEach((b) => { b.textContent = S.jobs.length || ""; });
    drawRecent();
    if (S.route === "projets") drawJobs();
    if (!S.route || S.route === "creer") drawPhone();
    S.timers.jobs = setTimeout(pollJobs, active ? 2000 : 6000);
  } catch {
    S.timers.jobs = setTimeout(pollJobs, 5000);
  }
}

function drawRecent() {
  const el = $("#recent");
  if (!el) return;
  if (!S.jobs.length) { el.innerHTML = `<p class="hint" style="padding:0 8px">Aucun projet</p>`; return; }
  el.innerHTML = S.jobs.slice(0, 9).map((j) => `<a href="#projet-${j.id}" class="${S.route === "projet-" + j.id ? "on" : ""}" title="${esc(j.titre)}"><span class="dot ${j.etat}"></span><span class="t">${esc(j.titre)}</span>${j.etat === "en_cours" ? `<span class="pct">${Math.round(j.progression * 100)}%</span>` : ""}</a>`).join("");
}

function renderJobs() {
  app.innerHTML = `<div class="page-head"><div class="grow"><h1>Projets</h1><div class="meta" id="jobsMeta"></div></div><a class="btn btn-primary" href="#creer">${icon("plus")}Nouveau projet</a></div><div id="jobList"></div>`;
  drawJobs();
  pollJobs();
}

function jobThumb(j) {
  return j.miniature ? `style="background-image:url('${URLS.thumb(j.id, parseInt(j.miniature.slice(5, 7), 10))}')"` : "";
}

function jobStatus(j) {
  if (j.etat === "en_cours") return `<div class="pstatus"><span class="status"><span class="dot en_cours"></span>${esc((j.type === "idee" ? { telechargement: "Script", transcription: "Voix off", analyse: "Fond", rendu: "Montage" } : STEP_SHORT)[j.etape] || "Préparation")} <span class="mono faint">${Math.round(j.progression * 100)}%</span></span><div class="bar"><i style="width:${(j.progression * 100).toFixed(1)}%"></i></div></div>`;
  if (j.etat === "attente") return `<span class="status"><span class="dot attente"></span>${j.position ? `En file · n°${j.position}` : "En file d'attente"}</span>`;
  if (j.etat === "erreur") return `<div class="pstatus"><span class="status"><span class="dot erreur"></span>Échec</span><span class="err-text">${esc(j.erreur).slice(0, 90)}</span></div>`;
  return `<span class="status"><span class="dot ${j.etat}"></span>${STATE_NAMES[j.etat] || j.etat}</span>`;
}

function drawJobs() {
  const list = $("#jobList");
  if (!list) return;
  const meta = $("#jobsMeta");
  if (meta) {
    const act = S.jobs.filter(isActive).length;
    meta.innerHTML = `<span>${S.jobs.length} projet${S.jobs.length > 1 ? "s" : ""}</span>${act ? `<span>${act} en cours</span>` : ""}`;
  }
  if (!S.jobs.length) {
    list.innerHTML = `<div class="panel empty"><div class="ic">${icon("film")}</div><h2>Aucun projet pour l'instant</h2><p>Colle le lien d'une vidéo longue : Kairos en tire au moins 7 clips verticaux.</p><a class="btn btn-primary" href="#creer">${icon("plus")}Nouveau projet</a></div>`;
    return;
  }
  list.innerHTML = `
    <div class="panel hide-sm"><table class="table">
      <thead><tr><th>Vidéo</th><th>État</th><th style="text-align:right">Durée</th><th style="text-align:right">Clips</th><th style="text-align:right">Meilleur</th><th style="text-align:right">Créé</th></tr></thead>
      <tbody>${S.jobs.map((j) => `<tr data-id="${j.id}" tabindex="0">
        <td><div class="ptitle"><div class="pthumb" ${jobThumb(j)}>${j.miniature ? "" : icon("film")}</div><div style="min-width:0"><div class="t">${esc(j.titre)}</div><div class="s">${j.type === "idee" ? "idée → vidéo" : esc(host(j.source) || "fichier")}</div></div></div></td>
        <td>${jobStatus(j)}</td>
        <td class="num">${j.duree ? tc(j.duree) : "–"}</td>
        <td class="num">${j.nb_clips_total ? `${j.nb_clips}/${j.nb_clips_total}` : "–"}</td>
        <td class="num">${j.meilleur_score != null ? `<span class="score ${scoreCls(j.meilleur_score)}">${j.meilleur_score}</span>` : "–"}</td>
        <td class="num faint">${when(j.cree_le)}</td></tr>`).join("")}</tbody></table></div>
    <div class="cards hide-lg">${S.jobs.map((j) => `<a class="pcard" href="#projet-${j.id}">
        <div class="pthumb" ${jobThumb(j)}>${j.miniature ? "" : icon("film")}</div>
        <div class="body"><div class="ptitle"><span class="t">${esc(j.titre)}</span></div>
          <div class="meta" style="margin:0">${j.type === "idee" ? "idée → vidéo" : esc(host(j.source) || "fichier")}${j.duree ? ` · ${tc(j.duree)}` : ""}${j.nb_clips_total ? ` · ${j.nb_clips} clips` : ""}</div>
          ${jobStatus(j)}</div></a>`).join("")}</div>`;
  $$("tr[data-id]", list).forEach((tr) => {
    const go = () => { location.hash = `#projet-${tr.dataset.id}`; };
    tr.addEventListener("click", go);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  });
}

/* ------------------------------------------------------------------ UN PROJET */
async function renderJob(id) {
  app.innerHTML = `<a class="crumb" href="#projets">${icon("left")}Projets</a><div id="jobView"><div class="empty">Chargement…</div></div>`;
  S.jobId = id;
  await loadJob(id, true);
}

async function loadJob(id, first = false) {
  clearTimeout(S.timers.job);
  if (S.jobId !== id) return;
  let job;
  try { job = await api("GET", `/api/projets/${encodeURIComponent(id)}`); } catch (e) {
    if (first) $("#jobView").innerHTML = `<div class="panel empty"><div class="ic">${icon("alert")}</div><h2>Projet introuvable</h2><p>${esc(e.message)}</p></div>`;
    S.timers.job = setTimeout(() => loadJob(id), 5000);
    return;
  }
  if (S.jobId !== id) return;
  S.job = job;
  const key = JSON.stringify([job.etat, job.etape, Math.round(job.progression * 200), job.message, job.erreur, job.notes, job.position,
    job.source_dispo, job.titre, job.miniature_source, (job.energie || []).length,
    job.clips.map((c) => [c.n, c.etat, Math.round((c.progression || 0) * 20), c.version, c.titre, c.score, c.note])]);
  if (key !== S.jobKey) { S.jobKey = key; drawJob(job); }
  if (S.sheet && S.sheet.type === "clip") refreshClipSheet();
  const busy = isActive(job) || job.clips.some((c) => c.etat === "rendu" || c.etat === "attente");
  S.timers.job = setTimeout(() => loadJob(id), busy ? 1500 : 8000);
}

const isPhone = () => matchMedia("(max-width: 899px)").matches;
const clipText = (c) => `${c.description}\n\n${(c.hashtags || []).join(" ")}`;
function openClip(n) {
  if (isPhone()) openFeed(n);
  else openSheet({ type: "clip", n });
}

function drawJob(job) {
  const v = $("#jobView");
  if (!v) return;
  const active = isActive(job);
  const ready = job.clips.filter((c) => c.etat === "pret").length;
  const src = job.source.url
    ? `<a href="${esc(job.source.url)}" target="_blank" rel="noopener">${esc(host(job.source.url) || "lien")} ${icon("external")}</a>`
    : `<span>${isIdea(job) ? "Vidéo depuis une idée" : "Fichier importé"}</span>`;
  const menuBtn = `<div class="menu-wrap"><button class="btn btn-icon" type="button" data-act="menu" aria-label="Plus d'actions" aria-expanded="false">${icon("more")}</button></div>`;
  // barre d'actions sous le pouce (téléphone)
  const bits = [];
  const videoOnly = !job.clips.length && job.etat === "termine" && job.source_dispo;
  if (videoOnly) {
    bits.push(`<a class="btn btn-primary" href="${URLS.sourceDownload(job.id)}" download>${icon("download")}Enregistrer la vidéo</a>`);
    bits.push(`<button class="btn" type="button" data-act="makeclips">${icon("wand")}Faire les clips</button>`);
  } else if (job.clips.some((c) => c.etat === "pret")) bits.push(`<button class="btn btn-primary" type="button" data-act="watch">${icon("play")}${isIdea(job) ? "Regarder la vidéo" : "Regarder les clips"}</button>`);
  else if (job.etat === "erreur" || job.etat === "annule") bits.push(`<button class="btn btn-primary" type="button" data-act="retry">${icon("refresh")}Réessayer</button>`);
  if (ready && !active) bits.push(`<a class="btn" href="${URLS.zip(job.id)}">${icon("download")}Tout (.zip)</a>`);
  if (active) bits.push(`<button class="btn" type="button" data-act="cancel">${icon("x")}Annuler</button>`);
  else bits.push(menuBtn);
  const keepVid = $("#srcVideo"); // la vidéo source continue de jouer pendant les mises à jour
  v.innerHTML = `
    <div class="page-head">
      <div class="grow">
        <span class="status"><span class="dot ${job.etat}"></span>${STATE_NAMES[job.etat] || job.etat}</span>
        <h1 style="margin-top:6px">${esc(job.titre)}</h1>
        <div class="meta">${src}${job.duree ? `<span>${tc(job.duree)}</span>` : ""}${job.langue ? `<span>${esc(job.langue.toUpperCase())}</span>` : ""}${job.clips.length ? `<span>${ready}/${job.clips.length} clips</span>` : ""}<span>${when(job.cree_le)}</span></div>
      </div>
      <div class="actions hide-sm">
        ${active ? `<button class="btn" data-act="cancel" type="button">${icon("x")}Annuler</button>` : ""}
        ${!active && (job.etat === "erreur" || job.etat === "annule") ? `<button class="btn" data-act="retry" type="button">${icon("refresh")}Réessayer</button>` : ""}
        ${videoOnly ? `<button class="btn btn-primary" data-act="makeclips" type="button">${icon("wand")}Faire les clips</button>` : ""}
        ${ready ? `<button class="btn" data-act="watch" type="button">${icon("play")}Regarder</button>` : ""}
        ${ready ? `<a class="btn btn-primary" href="${URLS.zip(job.id)}">${icon("download")}Exporter (.zip)</a>` : ""}
        ${!active ? menuBtn : ""}
      </div>
    </div>
    <div class="stack">
      ${videoOnly ? `<div class="notice">${icon("check")}<div><b>Vidéo téléchargée.</b> Appuie sur « Enregistrer la vidéo » pour la mettre dans ta galerie${isPhone() ? " (iPhone : ensuite Partager → Enregistrer la vidéo)" : ""}, ou sur « Faire les clips » pour que Kairos la découpe.</div></div>` : ""}
      ${active ? queuePanel(job) : ""}
      ${isIdea(job) ? "" : sourcePanel(job)}
      ${job.etat === "erreur" ? `<div class="notice err">${icon("alert")}<div><b>Le projet a échoué.</b> ${esc(job.erreur)}</div></div>` : ""}
      ${(job.notes || []).map((n) => `<div class="notice">${icon("info")}<div>${esc(n)}</div></div>`).join("")}
      ${job.clips.length ? `<div class="row" style="margin-top:6px"><h2 class="grow">${isIdea(job) ? "Ta vidéo" : "Clips"}</h2><span class="label">${isIdea(job) ? "Format 9:16" : "Classés par score viral"}</span></div>
        <div class="clips">${job.clips.map((c, i) => clipCard(job, c, i)).join("")}</div>` : ""}
    </div>
    ${bits.length ? `<div class="jobbar">${bits.join("")}</div>` : ""}`;
  app.classList.toggle("has-jobbar", bits.length > 0);
  mountSource(job, keepVid);
  $$("[data-act]", v).forEach((b) => b.addEventListener("click", (e) => jobAction(b.dataset.act, e)));
  $$(".clip", v).forEach((el) => {
    const n = +el.dataset.n;
    $(".open", el).addEventListener("click", () => openClip(n));
    const cp = $("[data-copy-clip]", el);
    if (cp) cp.addEventListener("click", () => { const c = S.job.clips.find((x) => x.n === n); if (c) copyText(clipText(c), "Description et hashtags copiés"); });
    if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
      el.addEventListener("mouseenter", () => hoverPlay(el, true));
      el.addEventListener("mouseleave", () => hoverPlay(el, false));
    }
  });
  $$(".tl-seg", v).forEach((b) => b.addEventListener("click", () => seekSource(+b.dataset.n)));
}

function hoverPlay(el, on) {
  const frame = $(".frame", el);
  const c = S.job && S.job.clips.find((x) => x.n === +el.dataset.n);
  const old = $("video", frame);
  if (!on) { if (old) { old.pause(); old.remove(); } return; }
  if (!c || c.etat !== "pret" || old) return;
  const vid = document.createElement("video");
  vid.muted = true; vid.loop = true; vid.playsInline = true; vid.preload = "auto";
  vid.src = URLS.video(S.job.id, c.n, c.version);
  frame.appendChild(vid);
  vid.play().catch(() => vid.remove());
}

function queuePanel(job) {
  const steps = isIdea(job) ? IDEA_STEPS : STEPS;
  const cur = steps.findIndex(([k]) => k === job.etape);
  const waiting = job.etat === "attente";
  const rows = steps.map(([k, label], i) => {
    const state = waiting ? "" : i < cur ? "done" : i === cur ? "now" : "";
    const detail = state === "done" ? "terminé" : state === "now" ? esc(job.message) : "";
    return `<div class="qstep ${state}"><span class="ic">${state === "done" ? icon("check") : ""}</span><span class="name">${label}</span><span class="detail">${detail}</span></div>`;
  }).join("");
  return `<section class="panel">
    <div class="panel-head"><h2 class="grow">${waiting ? (job.position ? `En file d'attente · position ${job.position}` : "En file d'attente") : "Traitement en cours"}</h2><span class="label hide-sm">Tu peux fermer cette page</span></div>
    <div class="queue">${rows}</div>
    <div class="qfoot"><div class="bar ${waiting ? "indet" : ""}"><i style="width:${(job.progression * 100).toFixed(1)}%"></i></div><span class="mono small">${Math.round(job.progression * 100)} %</span></div>
  </section>`;
}

function sourcePanel(job) {
  const ready = job.source_dispo;
  const thumb = job.miniature_source || "";
  if (!ready && !thumb) return job.clips.length ? timelinePanel(job, false) : "";
  const dl = job.etape === "telechargement" && job.etat === "en_cours";
  const media = ready
    ? `<div id="srcSlot"></div>`
    : `<div class="src-wait" ${thumb ? `style="background-image:url('${esc(thumb)}')"` : ""}><div class="ov">${dl ? `Téléchargement ${Math.round((job.etape_progression || 0) * 100)} %` : "En attente…"}</div></div>`;
  return `<section class="panel source-panel">
    <div class="panel-head"><h2 class="grow">Vidéo source</h2>${job.duree ? `<span class="label">${tc(job.duree)}</span>` : ""}${ready ? `<a class="btn btn-sm" href="${URLS.sourceDownload(job.id)}" download>${icon("download")}Vidéo complète</a>` : ""}</div>
    <div class="src-player">${media}</div>
    ${job.clips.length || (job.energie || []).length ? timelinePanel(job, true) : ""}
  </section>`;
}

function mountSource(job, keepVid) {
  const slot = $("#srcSlot");
  if (!slot) return;
  const url = URLS.source(job.id);
  let vid = keepVid && keepVid.dataset.src === url ? keepVid : null;
  if (!vid) {
    vid = document.createElement("video");
    vid.id = "srcVideo"; vid.controls = true; vid.playsInline = true; vid.preload = "metadata";
    vid.dataset.src = url; vid.src = url;
    if (job.miniature_source) vid.poster = job.miniature_source;
  }
  slot.replaceWith(vid);
  vid.ontimeupdate = () => {
    const ph = $("#tlPlayhead");
    if (!ph || !S.job) return;
    const total = S.job.duree_analyse || S.job.duree || 1;
    const off = S.job.clips.length ? offsetOf(S.job.clips[0]) : 0;
    ph.style.left = Math.max(0, Math.min(100, ((vid.currentTime - off) / total) * 100)) + "%";
    ph.classList.remove("hidden");
  };
}

function seekSource(n) {
  const c = S.job && S.job.clips.find((x) => x.n === n);
  const vid = $("#srcVideo");
  if (!c) return;
  if (!vid) { openClip(n); return; }
  vid.currentTime = c.debut + offsetOf(c);
  vid.play().catch(() => {});
  if (isPhone()) vid.scrollIntoView({ behavior: "smooth", block: "center" });
}

function timelinePanel(job, inner = false) {
  const total = job.duree_analyse || Math.max(job.duree || 0, ...job.clips.map((c) => c.fin)) || 1;
  const off = job.clips.length ? offsetOf(job.clips[0]) : 0;
  const wave = job.energie || [];
  const n = wave.length;
  const bars = n ? wave.map((h, i) => { const hh = Math.max(3, h * 86); return `<rect x="${i + 0.15}" y="${(100 - hh) / 2}" width="0.7" height="${hh}"/>`; }).join("") : "";
  const rv = job.revus || null;
  const curve = rv && rv.length ? (() => {
    const m = rv.length;
    const pts = rv.map((v, i) => `${((i + 0.5) / m) * 1000},${(100 - v * 88).toFixed(1)}`).join(" L");
    return `<svg class="replay" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true"><path class="area" d="M0,100 L${pts} L1000,100 Z"/><path class="line" d="M${pts}"/></svg>`;
  })() : "";
  const segs = job.clips.map((c, i) => {
    const l = (c.debut / total) * 100, w = Math.max(0.4, ((c.fin - c.debut) / total) * 100);
    return `<button class="tl-seg" type="button" data-n="${c.n}" style="left:${l}%;width:${w}%" title="#${i + 1} · ${esc(c.titre)} · ${tc(c.debut + off)}–${tc(c.fin + off)}" aria-label="Clip ${i + 1} : ${esc(c.titre)}"><span>${i + 1}</span></button>`;
  }).join("");
  const steps = [10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
  const step = steps.find((s) => total / s <= 6) || 3600;
  const ticks = [];
  for (let t = 0; t <= total - step * 0.35; t += step) ticks.push(t);
  const axis = ticks.map((t) => `<span style="left:${(t / total) * 100}%">${tc(t + off)}</span>`).join("") + `<span style="left:100%">${tc(total + off)}</span>`;
  const legend = `<div class="tl-legend"><span><i style="background:var(--wave)"></i>Volume</span>${rv ? `<span><i style="background:var(--info)"></i>Les plus revus (YouTube)</span>` : ""}<span><i style="background:var(--accent)"></i>Passage découpé</span></div>`;
  const body = `<div class="timeline">
      <div class="tl-track">${n ? `<svg class="wave" viewBox="0 0 ${n} 100" preserveAspectRatio="none" aria-hidden="true">${bars}</svg>` : ""}${curve}${segs}<span class="tl-playhead hidden" id="tlPlayhead"></span></div>
      <div class="tl-axis">${axis}</div>
      ${legend}
    </div>`;
  if (inner) return body;
  return `<section class="panel"><div class="panel-head"><h2 class="grow">Vidéo source</h2></div>${body}</section>`;
}

function clipCard(job, c, i) {
  const ready = c.etat === "pret";
  const bg = ready ? `style="background-image:url('${URLS.thumb(job.id, c.n, c.version)}')"` : "";
  let busy = "";
  const p = Math.round((c.progression || 0) * 100);
  if (c.etat === "rendu") busy = `<div class="busy"><span>Rendu ${p} %</span><div class="bar"><i style="width:${p}%"></i></div></div>`;
  else if (c.etat === "attente") busy = `<div class="busy"><span>En attente</span></div>`;
  else if (c.etat === "erreur") busy = `<div class="busy err"><span>Échec du rendu</span></div>`;
  const off = offsetOf(c);
  return `<div class="clip" data-n="${c.n}">
    <button class="open" type="button" aria-label="Ouvrir le clip ${i + 1} : ${esc(c.titre)}">
      <div class="frame" ${bg}><span class="rank">#${i + 1}</span><span class="tc">${tc(c.duree)}</span>${busy}</div>
    </button>
    <div class="info">
      <div class="cmeta">${scoreHtml(c)}<span>${c.score == null ? tc(c.duree) : `${tc(c.debut + off)}–${tc(c.fin + off)}`}</span></div>
      <div class="ctitle">${esc(c.titre)}</div>
    </div>
    ${ready ? `<div class="quick"><a class="btn" href="${URLS.download(job.id, c.n, c.version)}" download aria-label="Télécharger le clip ${i + 1}">${icon("download")}Vidéo</a><button class="btn" type="button" data-copy-clip="${c.n}" aria-label="Copier la description et les hashtags du clip ${i + 1}">${icon("copy")}Texte</button></div>` : ""}
  </div>`;
}

async function jobAction(act, ev) {
  const job = S.job;
  if (!job) return;
  try {
    if (act === "menu") { toggleMenu(ev.currentTarget); return; }
    if (act === "makeclips") {
      await api("POST", `/api/projets/${job.id}/regenerer`, { options: { ...S.opts, seulement_video: false } });
      toast("Kairos fait les clips", "ok"); S.jobKey = ""; loadJob(job.id); pollJobs(); return;
    }
    if (act === "watch") { const first = job.clips.find((c) => c.etat === "pret"); if (first) openFeed(first.n); return; }
    if (act === "cancel") { await api("POST", `/api/projets/${job.id}/annuler`); toast("Annulation demandée"); }
    else if (act === "retry") { await api("POST", `/api/projets/${job.id}/relancer`); toast("Projet relancé", "ok"); }
    else if (act === "folder") { await api("POST", `/api/projets/${job.id}/dossier`); }
    else if (act === "regen") { openSheet({ type: "regen" }); return; }
    else if (act === "free") {
      if (!confirm("Supprimer la vidéo source de ce projet ?\nLes clips restent, mais tu ne pourras plus les modifier.")) return;
      const r = await api("POST", `/api/projets/${job.id}/liberer`);
      toast(`${size(r.octets)} libérés`, "ok");
    } else if (act === "delete") {
      if (!confirm("Supprimer ce projet et tous ses clips ?")) return;
      await api("DELETE", `/api/projets/${job.id}`);
      toast("Projet supprimé", "ok");
      location.hash = "#projets";
      pollJobs();
      return;
    }
    S.jobKey = "";
    loadJob(job.id);
    pollJobs();
  } catch (e) { toast(e.message, "err"); }
}

function toggleMenu(btn) {
  const wrap = btn.parentElement;
  const open = $(".menu", wrap);
  if (open) { open.remove(); btn.setAttribute("aria-expanded", "false"); return; }
  const job = S.job;
  const m = document.createElement("div");
  m.className = "menu"; m.setAttribute("role", "menu");
  m.innerHTML = [
    job.source_dispo && job.clips.length && !isActive(job) && !isIdea(job) ? `<button type="button" data-m="regen" role="menuitem">${icon("wand")}Refaire la sélection</button>` : "",
    S.info.sur_pc ? `<button type="button" data-m="folder" role="menuitem">${icon("folder")}Ouvrir le dossier</button>` : "",
    job.source_dispo && job.etat === "termine" ? `<button type="button" data-m="free" role="menuitem">${icon("broom")}Libérer de l'espace</button>` : "",
    `<hr><button type="button" data-m="delete" class="danger" role="menuitem">${icon("trash")}Supprimer le projet</button>`,
  ].join("");
  wrap.appendChild(m);
  btn.setAttribute("aria-expanded", "true");
  $$("[data-m]", m).forEach((b) => b.addEventListener("click", () => { m.remove(); jobAction(b.dataset.m); }));
  setTimeout(() => document.addEventListener("click", function close(e) {
    if (!wrap.contains(e.target)) { m.remove(); btn.setAttribute("aria-expanded", "false"); document.removeEventListener("click", close); }
  }), 0);
}

/* ------------------------------------------------------------------ FENÊTRES */
function openSheet(spec) {
  S.sheet = spec;
  if (S.feed) { spec.overFeed = true; pauseFeed(); }
  $("#sheetRoot").innerHTML = `<div class="sheet-wrap${spec.overFeed ? " over-feed" : ""}" id="sheetWrap"><div class="sheet" role="dialog" aria-modal="true" id="sheet"></div></div>`;
  $("#sheetWrap").addEventListener("click", (e) => { if (e.target.id === "sheetWrap") closeSheet(); });
  document.body.style.overflow = "hidden";
  if (spec.type === "opt") drawOptSheet(spec.group);
  else if (spec.type === "clip") drawClipSheet();
  else if (spec.type === "regen") drawRegenSheet();
  else if (spec.type === "phone") drawPhoneSheet();
  else if (spec.type === "info") drawInfoSheet(spec);
}

function drawInfoSheet(spec) {
  const sh = $("#sheet");
  sh.classList.add("opt");
  sh.style.maxWidth = "520px";
  sh.innerHTML = `${bar(esc(spec.titre || "Information"))}
    <div class="sheet-body stack">
      ${(spec.paragraphes || [spec.texte || ""]).map((p) => `<p style="margin:0;color:var(--ink-2);line-height:1.55">${esc(p)}</p>`).join("")}
      <div class="stack" style="gap:8px">${(spec.actions || []).map((a, i) => `<button class="btn ${i === 0 ? "btn-primary btn-lg" : ""}" type="button" data-info="${i}">${esc(a.label)}</button>`).join("")}
        <button class="btn btn-ghost" type="button" data-close2>Fermer</button></div>
    </div>`;
  $("[data-close]", sh).addEventListener("click", closeSheet);
  $("[data-close2]", sh).addEventListener("click", closeSheet);
  $$("[data-info]", sh).forEach((b) => b.addEventListener("click", () => {
    const a = spec.actions[+b.dataset.info];
    closeSheet();
    if (a.hash) location.hash = a.hash;
  }));
}
function closeSheet() {
  const vid = $("#sheet video");
  if (vid) { vid.pause(); vid.removeAttribute("src"); vid.load(); }
  $("#sheetRoot").innerHTML = "";
  S.sheet = null;
  if (!S.feed) document.body.style.overflow = "";
  else if (S.feed.current) { const v = $("video", S.feed.current); if (v) v.play().catch(() => {}); }
}
const bar = (title, lead = "") =>
  `<div class="sheet-bar">${lead}<h2>${title}</h2><button class="btn btn-ghost btn-icon" type="button" data-close aria-label="Fermer">${icon("x")}</button></div>`;

/* ---- Inspecteur de clip ---- */
const currentClip = () => (S.job && S.sheet ? S.job.clips.find((c) => c.n === S.sheet.n) : null);

function drawClipSheet() {
  const job = S.job, c = currentClip();
  if (!c) { closeSheet(); return; }
  const idx = job.clips.indexOf(c);
  const prev = job.clips[idx - 1], next = job.clips[idx + 1];
  const off = offsetOf(c);
  const tab = S.sheet.tab || "publier";
  const sh = $("#sheet");
  sh.innerHTML = `${bar(`Clip #${idx + 1} <span class="faint mono small">sur ${job.clips.length}</span>`,
    `<button class="btn btn-ghost btn-icon" type="button" data-go="prev" ${prev ? "" : "disabled"} aria-label="Clip précédent">${icon("left")}</button><button class="btn btn-ghost btn-icon" type="button" data-go="next" ${next ? "" : "disabled"} aria-label="Clip suivant">${icon("right")}</button>`)}
  <div class="sheet-body"><div class="inspector" ${S.sheet.overFeed ? 'style="grid-template-columns:1fr"' : ""}>
    ${S.sheet.overFeed ? "" : `<div>
      <div class="player" id="player">${playerInner(job, c)}</div>
      <div class="player-actions">
        <a class="btn btn-primary ${c.etat === "pret" ? "" : "hidden"}" id="dlBtn" href="${URLS.download(job.id, c.n, c.version)}" download>${icon("download")}Télécharger</a>
        <button class="btn" type="button" id="copyAll">${icon("copy")}Copier le texte</button>
      </div>
    </div>`}
    <div class="stack" style="align-content:start">
      <div class="ins-head">
        <span class="big">${c.score == null ? "IA" : c.score}</span>
        <div style="display:grid;gap:2px">${c.score == null ? `<span class="score ai">Vidéo depuis une idée</span><span class="of">${tc(c.duree)} · 1080 × 1920</span>` : `<span class="score ${scoreCls(c.score)}">Score viral</span><span class="of">${tc(c.debut + off)} → ${tc(c.fin + off)} · ${tc(c.duree)}${c.ia ? " · IA" : ""}</span>`}</div>
      </div>
      <div class="tabs" role="tablist">
        ${[["publier", "Publication"], ["modifier", "Montage"], ["score", "Analyse"]].map(([k, l]) => `<button type="button" role="tab" data-tab="${k}" class="${tab === k ? "on" : ""}" aria-selected="${tab === k}">${l}</button>`).join("")}
      </div>
      <div id="tabBody"></div>
    </div>
  </div></div>`;
  S.sheet.edit = { debut: c.debut, fin: c.fin };
  S.sheet.version = c.version; S.sheet.etat = c.etat;
  $("[data-close]", sh).addEventListener("click", closeSheet);
  $$("[data-go]", sh).forEach((b) => b.addEventListener("click", () => {
    const target = b.dataset.go === "prev" ? prev : next;
    if (!target) return;
    const vid = $("#sheet video"); if (vid) vid.pause();
    S.sheet.n = target.n; drawClipSheet();
  }));
  $$("[data-tab]", sh).forEach((b) => b.addEventListener("click", () => { S.sheet.tab = b.dataset.tab; $$("[data-tab]", sh).forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", x === b); }); drawTab(); }));
  const ca = $("#copyAll");
  if (ca) ca.addEventListener("click", () => {
    const d = $("#fDesc"), t = $("#fTags");
    copyText(`${d ? d.value : c.description}\n\n${t ? t.value : (c.hashtags || []).join(" ")}`, "Description et hashtags copiés");
  });
  drawTab();
}

function drawTab() {
  const job = S.job, c = currentClip();
  if (!c) return;
  const body = $("#tabBody");
  const tab = S.sheet.tab || "publier";
  const off = offsetOf(c);
  if (tab === "publier") {
    body.innerHTML = `<div class="stack">
      <label class="field"><span class="label">Titre</span><div class="copyable"><input class="input" id="fTitle" value="${esc(c.titre)}"><button class="btn btn-ghost btn-icon" type="button" data-copy="fTitle" aria-label="Copier le titre">${icon("copy")}</button></div></label>
      ${(c.titres || []).length > 1 ? `<div class="field"><span class="label">Autres titres proposés</span><div class="title-alts">${c.titres.map((t) => `<button type="button" class="alt" data-alt="${esc(t)}">${esc(t)}</button>`).join("")}</div></div>` : ""}
      <label class="field"><span class="label">Description</span><div class="copyable"><textarea class="input" id="fDesc" rows="6">${esc(c.description)}</textarea><button class="btn btn-ghost btn-icon" type="button" data-copy="fDesc" aria-label="Copier la description">${icon("copy")}</button></div></label>
      <label class="field"><span class="label">Hashtags</span><div class="copyable"><input class="input mono" id="fTags" value="${esc((c.hashtags || []).join(" "))}"><button class="btn btn-ghost btn-icon" type="button" data-copy="fTags" aria-label="Copier les hashtags">${icon("copy")}</button></div></label>
      <div class="row"><button class="btn" type="button" id="saveMeta">${icon("check")}Enregistrer</button><span class="hint">Sur iPhone : ouvre la vidéo, puis Partager → Enregistrer la vidéo.</span></div>
      ${c.couverture && c.etat === "pret" ? `<div class="field"><span class="label">Couverture (image d'accroche pour TikTok et Reels)</span>
        <div class="cover-row"><img class="cover" src="${URLS.cover(job.id, c.n, c.version)}" alt="Couverture du clip">
        <div class="stack"><p class="hint" style="margin:0">À choisir comme couverture au moment de publier.</p><a class="btn" href="${URLS.coverDownload(job.id, c.n, c.version)}" download>${icon("download")}Télécharger l'image</a></div></div></div>` : ""}
    </div>`;
    $$("[data-copy]", body).forEach((b) => b.addEventListener("click", () => copyText($("#" + b.dataset.copy).value)));
    $$("[data-alt]", body).forEach((b) => b.addEventListener("click", () => { $("#fTitle").value = b.dataset.alt; toast("Titre choisi : pense à enregistrer"); }));
    $("#saveMeta").addEventListener("click", () => saveClip(false));
  } else if (tab === "modifier") {
    const o = { ...job.options, ...(c.options || {}) };
    const e = S.sheet.edit;
    body.innerHTML = `<div class="stack">
      <label class="field"><span class="label">Accroche affichée au début</span><input class="input" id="fHook" value="${esc(c.hook)}" maxlength="90"></label>
      <div class="grid-2">
        <label class="field"><span class="label">Style des sous-titres</span><select class="input" id="eStyle">${S.info.styles.map((s) => `<option value="${s.id}" ${o.style === s.id ? "selected" : ""}>${esc(s.nom)}</option>`).join("")}</select></label>
        <label class="field"><span class="label">Cadrage</span><select class="input" id="eCrop">${CROP.map((m) => `<option value="${m.id}" ${o.recadrage === m.id ? "selected" : ""}>${m.t}</option>`).join("")}</select></label>
        <div class="field"><span class="label">Entrée</span><div class="nudge"><button type="button" data-nudge="debut:-1">−1 s</button><span class="val" id="vDeb">${tc(e.debut + off)}</span><button type="button" data-nudge="debut:1">+1 s</button></div></div>
        <div class="field"><span class="label">Sortie</span><div class="nudge"><button type="button" data-nudge="fin:-1">−1 s</button><span class="val" id="vFin">${tc(e.fin + off)}</span><button type="button" data-nudge="fin:1">+1 s</button></div></div>
      </div>
      <div>
        ${clipSw("coupes", o, "Couper les blancs et les « euh »")}
        ${clipSw("zooms", o, "Zooms dynamiques")}
        ${clipSw("sons", o, "Effets sonores")}
      </div>
      <label class="field"><span class="label">Texte des sous-titres</span><textarea class="input" id="fWords" rows="7" placeholder="Chargement…"></textarea></label>
      <p class="hint">Corrige une faute de transcription : le minutage des mots inchangés est conservé.</p>
      <div class="row"><button class="btn btn-primary" type="button" id="rerender">${icon("refresh")}Recréer le clip</button>
      ${job.source_dispo ? "" : `<span class="err-text">La vidéo source a été supprimée : seul le texte peut être modifié.</span>`}</div>
    </div>`;
    $$("[data-nudge]", body).forEach((b) => b.addEventListener("click", () => {
      const [k, d] = b.dataset.nudge.split(":");
      e[k] = Math.max(0, +(e[k] + +d).toFixed(2));
      if (e.fin - e.debut < 3) e[k] = k === "debut" ? e.fin - 3 : e.debut + 3;
      $("#vDeb").textContent = tc(e.debut + off); $("#vFin").textContent = tc(e.fin + off);
    }));
    $("#rerender").addEventListener("click", () => saveClip(true));
    loadWords();
  } else {
    const total = job.duree_analyse || job.duree || c.fin;
    if (c.score == null) {
      body.innerHTML = `<div class="notice">${icon("info")}<div>Vidéo créée depuis une idée : pas de score viral. Le score sert à classer les meilleurs moments d'une longue vidéo.</div></div>`;
      return;
    }
    body.innerHTML = `<div class="stack">
      <div class="breakdown">${Object.entries(c.details || {}).map(([k, v]) => `<div class="bd"><span>${(PARTS[k] || [k])[0]}</span><div class="bar ink"><i style="width:${v}%"></i></div><b>${v}</b><small>${(PARTS[k] || ["", ""])[1]}</small></div>`).join("")}</div>
      <div class="field"><span class="label">Position dans la vidéo source</span>
        <div class="minitl"><i style="left:${(c.debut / total) * 100}%;width:${((c.fin - c.debut) / total) * 100}%"></i></div>
        <div class="ticks"><span>${tc(off)}</span><span>${tc(total + off)}</span></div></div>
      ${c.recadrage_utilise ? `<p class="hint">Cadrage utilisé : ${esc(CROP_NAMES[c.recadrage_utilise] || c.recadrage_utilise)}.</p>` : ""}
      ${c.note ? `<div class="notice">${icon("info")}<div>${esc(c.note)}</div></div>` : ""}
    </div>`;
  }
}

const clipSw = (key, o, title) =>
  `<label class="switch-row"><span class="txt">${title}</span><span class="switch"><input type="checkbox" data-ck="${key}" ${o[key] !== false ? "checked" : ""}><span></span></span></label>`;

function playerInner(job, c) {
  if (c.etat === "pret") return `<video controls playsinline preload="metadata" poster="${URLS.thumb(job.id, c.n, c.version)}" src="${URLS.video(job.id, c.n, c.version)}"></video>`;
  if (c.etat === "erreur") return `<div class="busy">${esc(c.note || "Ce clip n'a pas pu être créé.")}</div>`;
  const p = Math.round((c.progression || 0) * 100);
  return `<div class="busy"><span>${c.etat === "rendu" ? `Rendu ${p} %` : "En attente"}</span><div class="bar"><i style="width:${p}%"></i></div></div>`;
}

function refreshClipSheet() {
  const c = currentClip();
  if (!c || !S.sheet) return;
  const changed = c.version !== S.sheet.version || c.etat !== S.sheet.etat;
  if (changed || c.etat === "rendu") {
    S.sheet.version = c.version; S.sheet.etat = c.etat;
    const pl = $("#player");
    if (pl) pl.innerHTML = playerInner(S.job, c);
    const dl = $("#dlBtn");
    if (dl) { dl.classList.toggle("hidden", c.etat !== "pret"); dl.href = URLS.download(S.job.id, c.n, c.version); }
    if (changed && c.etat === "pret") toast("Clip mis à jour", "ok");
  }
}

async function loadWords() {
  const c = currentClip();
  if (!c) return;
  try {
    const r = await api("GET", `/api/projets/${S.job.id}/clips/${c.n}/mots`);
    const ta = $("#fWords");
    if (ta) { ta.value = r.texte; ta.dataset.orig = r.texte; }
  } catch (e) { toast(e.message, "err"); }
}

async function saveClip(render) {
  const c = currentClip();
  if (!c) return;
  const body = { rendre: render };
  if ($("#fTitle")) Object.assign(body, { titre: $("#fTitle").value, description: $("#fDesc").value, hashtags: $("#fTags").value });
  if (render) {
    body.hook = $("#fHook").value;
    body.options = { style: $("#eStyle").value, recadrage: $("#eCrop").value };
    $$("[data-ck]").forEach((inp) => { body.options[inp.dataset.ck] = inp.checked; });
    const e = S.sheet.edit;
    if (Math.abs(e.debut - c.debut) > 0.01 || Math.abs(e.fin - c.fin) > 0.01) { body.debut = e.debut; body.fin = e.fin; }
    const ta = $("#fWords");
    if (ta && ta.dataset.orig !== undefined && ta.value.trim() !== ta.dataset.orig.trim()) body.texte = ta.value;
  }
  try {
    const r = await api("PATCH", `/api/projets/${S.job.id}/clips/${c.n}`, body);
    toast(r.message, "ok");
    S.jobKey = "";
    loadJob(S.job.id);
  } catch (e) { toast(e.message, "err"); }
}

/* ---- Refaire la sélection ---- */
function drawRegenSheet() {
  const o = { ...S.job.options };
  const sh = $("#sheet");
  sh.style.maxWidth = "520px";
  sh.innerHTML = `${bar("Refaire la sélection")}
    <div class="sheet-body stack">
      <p class="muted" style="margin:0">La transcription est réutilisée : seuls le choix des moments et le rendu sont refaits. Les clips actuels seront remplacés.</p>
      <div class="field"><div class="label">Nombre de clips <span class="val mono" id="rNbV">${o.nb_clips}</span></div><input type="range" id="rNb" min="7" max="30" value="${o.nb_clips}"></div>
      <div class="field"><div class="label">Durée visée <span class="val mono" id="rDurV">${o.duree} s</span></div><input type="range" id="rDur" min="15" max="90" step="5" value="${o.duree}"></div>
      <div class="grid-2">
        <label class="field"><span class="label">Cadrage</span><select class="input" id="rCrop">${CROP.map((m) => `<option value="${m.id}" ${o.recadrage === m.id ? "selected" : ""}>${m.t}</option>`).join("")}</select></label>
        <label class="field"><span class="label">Sous-titres</span><select class="input" id="rStyle">${S.info.styles.map((s) => `<option value="${s.id}" ${o.style === s.id ? "selected" : ""}>${esc(s.nom)}</option>`).join("")}</select></label>
      </div>
      <div class="row" style="justify-content:flex-end"><button class="btn" type="button" data-close2>Annuler</button><button class="btn btn-primary" id="rGo" type="button">${icon("wand")}Lancer</button></div>
    </div>`;
  $("[data-close]", sh).addEventListener("click", closeSheet);
  $("[data-close2]", sh).addEventListener("click", closeSheet);
  const nb = $("#rNb"), dur = $("#rDur");
  [nb, dur].forEach(fill);
  nb.addEventListener("input", () => { $("#rNbV").textContent = nb.value; fill(nb); });
  dur.addEventListener("input", () => { $("#rDurV").textContent = dur.value + " s"; fill(dur); });
  $("#rGo").addEventListener("click", async () => {
    try {
      await api("POST", `/api/projets/${S.job.id}/regenerer`, { options: { nb_clips: +nb.value, duree: +dur.value, recadrage: $("#rCrop").value, style: $("#rStyle").value } });
      closeSheet(); toast("Nouvelle sélection lancée", "ok"); S.jobKey = ""; loadJob(S.job.id); pollJobs();
    } catch (e) { toast(e.message, "err"); }
  });
}

/* ---- Téléphone ---- */
function drawPhoneSheet() {
  const u = S.info.urls;
  const sh = $("#sheet");
  sh.style.maxWidth = "440px";
  sh.innerHTML = `${bar("Ouvrir sur le téléphone")}
    <div class="sheet-body">
    ${u.telephone ? `<div class="qr"><img src="${URLS.qr()}" alt="QR code d'accès à Kairos"></div>
      <ol class="steps"><li>Connecte le téléphone au <b>même Wi-Fi</b> que ce PC.</li><li>Scanne le QR code avec l'appareil photo.</li><li>Dans le navigateur : « Ajouter à l'écran d'accueil ».</li></ol>
      <div class="code" style="margin-top:14px">${esc(u.telephone)}</div>
      <p class="hint" style="margin-top:10px">Le lien contient une clé d'accès personnelle : ne le partage pas. Si la page ne s'ouvre pas, autorise Kairos dans le pare-feu Windows (relance installer.bat).</p>`
    : `<p class="muted">Ce PC n'est connecté à aucun Wi-Fi. Connecte-le puis relance Kairos.</p>`}
    </div>`;
  $("[data-close]", sh).addEventListener("click", closeSheet);
}


/* ------------------------------------------------------------------ FLUX PLEIN ÉCRAN (téléphone) */
function reelHtml(job, c, i) {
  const ready = c.etat === "pret";
  const p = Math.round((c.progression || 0) * 100);
  const media = ready
    ? `<video playsinline loop muted preload="none" poster="${URLS.thumb(job.id, c.n, c.version)}" data-src="${URLS.video(job.id, c.n, c.version)}"></video>
       <button class="tap" type="button" aria-label="Lecture ou pause"></button>
       <div class="paused hidden"><svg viewBox="0 0 24 24"><path d="M7 4.5l12 7.5-12 7.5z"/></svg></div>`
    : `<div class="wait"><span>${c.etat === "erreur" ? "Ce clip n'a pas pu être créé" : c.etat === "rendu" ? `Rendu ${p} %` : "En attente de rendu"}</span>${c.etat === "erreur" ? "" : `<div class="bar"><i style="width:${p}%"></i></div>`}</div>`;
  return `<section class="reel" data-n="${c.n}" data-i="${i}">
    ${media}<div class="shade"></div>
    <div class="reel-info">
      <div class="top"><span class="chip ${c.score == null ? "" : scoreCls(c.score)}">${c.score == null ? "Vidéo IA" : c.score}</span><span>#${i + 1}</span><span>${tc(c.duree)}</span></div>
      <div class="title">${esc(c.titre)}</div>
      <div class="tags">${esc((c.hashtags || []).join(" "))}</div>
    </div>
    ${ready ? `<div class="rail">
      <button type="button" data-r="sound"><span class="disc">${icon(S.feed && !S.feed.muted ? "volume" : "mute")}</span>Son</button>
      <a class="primary" data-r="dl" href="${URLS.download(job.id, c.n, c.version)}" download><span class="disc">${icon("download")}</span>Télécharger</a>
      <button type="button" data-r="copy"><span class="disc">${icon("copy")}</span>Copier</button>
      <button type="button" data-r="edit"><span class="disc">${icon("edit")}</span>Modifier</button>
    </div>` : ""}
  </section>`;
}

function openFeed(startN) {
  const job = S.job;
  if (!job || !job.clips.length) return;
  closeFeed();
  S.feed = { muted: true, current: null, observer: null };
  const root = document.createElement("div");
  root.id = "feedRoot";
  root.innerHTML = `<div class="feed-top"><button class="btn btn-icon" type="button" id="feedClose" aria-label="Fermer">${icon("left")}</button><span class="count" id="feedCount"></span></div>
    <div class="feed" id="feed" role="region" aria-label="Clips en plein écran">${job.clips.map((c, i) => reelHtml(job, c, i)).join("")}</div>`;
  document.body.appendChild(root);
  document.body.style.overflow = "hidden";
  const feedEl = $("#feed");
  $("#feedClose").addEventListener("click", closeFeed);
  $$(".reel", feedEl).forEach((reel) => {
    const n = +reel.dataset.n;
    const vid = $("video", reel);
    const tap = $(".tap", reel);
    if (tap) tap.addEventListener("click", () => {
      if (!vid) return;
      if (vid.paused) { vid.play().catch(() => {}); $(".paused", reel).classList.add("hidden"); }
      else { vid.pause(); $(".paused", reel).classList.remove("hidden"); }
    });
    $$("[data-r]", reel).forEach((b) => b.addEventListener("click", () => {
      const c = S.job && S.job.clips.find((x) => x.n === n);
      if (!c) return;
      if (b.dataset.r === "sound") {
        S.feed.muted = !S.feed.muted;
        $$("video", feedEl).forEach((v) => { v.muted = S.feed.muted; });
        $$('[data-r="sound"] .disc', feedEl).forEach((d) => { d.innerHTML = icon(S.feed.muted ? "mute" : "volume"); });
        if (vid && vid.paused) vid.play().catch(() => {});
      } else if (b.dataset.r === "copy") {
        copyText(clipText(c), "Description et hashtags copiés");
      } else if (b.dataset.r === "edit") {
        openSheet({ type: "clip", n, tab: "publier" });
      }
    }));
  });
  S.feed.observer = new IntersectionObserver((entries) => {
    entries.forEach((en) => { if (en.isIntersecting && en.intersectionRatio >= 0.6) activateReel(en.target); });
  }, { root: feedEl, threshold: [0.6] });
  $$(".reel", feedEl).forEach((r) => S.feed.observer.observe(r));
  const start = $(`.reel[data-n="${startN}"]`, feedEl) || $(".reel", feedEl);
  feedEl.scrollTop = start.offsetTop;
  activateReel(start);
}

function activateReel(reel) {
  if (!S.feed || S.feed.current === reel) return;
  S.feed.current = reel;
  const feedEl = $("#feed");
  const reels = $$(".reel", feedEl);
  const idx = reels.indexOf(reel);
  $("#feedCount").textContent = `${idx + 1} / ${reels.length}`;
  reels.forEach((r, i) => {
    const v = $("video", r);
    if (!v) return;
    if (Math.abs(i - idx) <= 1 && !v.getAttribute("src")) v.src = v.dataset.src; // préchargement des voisins
    if (i === idx) {
      v.muted = S.feed.muted;
      v.currentTime = 0;
      v.play().catch(() => {});
      const pz = $(".paused", r); if (pz) pz.classList.add("hidden");
    } else if (!v.paused) v.pause();
  });
}

function pauseFeed() {
  if (!S.feed) return;
  $$("#feed video").forEach((v) => v.pause());
}

function closeFeed() {
  const root = $("#feedRoot");
  if (S.feed && S.feed.observer) S.feed.observer.disconnect();
  if (root) {
    $$("video", root).forEach((v) => { v.pause(); v.removeAttribute("src"); v.load(); });
    root.remove();
  }
  S.feed = null;
  if (!S.sheet) document.body.style.overflow = "";
}

/* ------------------------------------------------------------------ RÉGLAGES */
async function renderSettings() {
  app.innerHTML = `<div class="page-head"><div class="grow"><h1>Réglages</h1></div></div><div id="setView"><div class="empty">Chargement…</div></div>`;
  let s;
  try { s = await api("GET", "/api/reglages"); } catch (e) { $("#setView").innerHTML = `<div class="panel empty">${esc(e.message)}</div>`; return; }
  const hw = S.info.materiel || {};
  const theme = store.get("localStorage", "cf_theme") || "dark";
  $("#setView").innerHTML = `<div class="settings">
    <section class="panel">
      <div class="panel-head"><h2 class="grow">Intelligence artificielle</h2>${s.gemini_configuree ? `<span class="pill"><span class="dot termine"></span>Gemini actif</span>` : `<span class="pill">Mode local</span>`}</div>
      <div class="srow"><div class="lbl">Clé API Gemini<small>Optionnel et gratuit. Sans clé, Kairos fonctionne entièrement en local. Crée une clé sur aistudio.google.com → Get API key.</small></div>
        <div class="stack">
          <input class="input mono" id="gKey" type="password" autocomplete="off" placeholder="${s.gemini_configuree ? `Clé enregistrée (…${esc(s.gemini_fin)})` : "Colle ta clé"}">
          <input class="input mono" id="gModel" value="${esc(s.gemini_model)}" placeholder="Modèle : automatique" autocapitalize="off">
          <input class="input mono" id="pxKey" type="password" autocomplete="off" placeholder="${s.pexels_configuree ? "Clé Pexels enregistrée" : "Clé Pexels (optionnelle) : vidéos d'illustration gratuites"}">
          <div class="row"><button class="btn btn-primary" id="gSave" type="button">Enregistrer</button><button class="btn" id="gTest" type="button">Tester</button>${s.gemini_configuree ? `<button class="btn btn-ghost btn-danger" id="gDel" type="button">Retirer la clé</button>` : ""}</div>
        </div></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2 class="grow">Téléchargement</h2></div>
      <div class="srow"><div class="lbl">Cookies du navigateur<small>Pour les vidéos qui demandent une connexion (« confirme que tu n'es pas un robot »). Firefox fonctionne le mieux ; Chrome doit être fermé.</small></div>
        <select class="input" id="cookies">${[["", "Ne pas utiliser"], ["firefox", "Firefox"], ["edge", "Microsoft Edge"], ["chrome", "Google Chrome"], ["brave", "Brave"], ["opera", "Opera"]].map(([v, l]) => `<option value="${v}" ${s.cookies_navigateur === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2 class="grow">Habillage des clips</h2></div>
      <div id="medias"></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2 class="grow">Apparence</h2></div>
      <div class="srow"><div class="lbl">Thème<small>Automatique suit le réglage du téléphone ou de Windows.</small></div>
        <div class="seg" id="theme">${[["auto", "Automatique"], ["light", "Clair"], ["dark", "Sombre"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${theme === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2 class="grow">Cet ordinateur</h2></div>
      <div class="srow"><div class="lbl">Matériel détecté<small>${hw.cuda || (hw.encoder && hw.encoder !== "libx264") ? "La carte graphique est utilisée automatiquement." : "Pas de carte graphique compatible : tout tourne sur le processeur. Choisis la transcription Rapide sur un petit PC."}</small></div>
        <dl class="kv">
          <dt>Transcription</dt><dd>${esc(hw.transcription || "détection…")}</dd>
          <dt>Encodage</dt><dd>${esc(hw.encodage || "détection…")}</dd>
          ${hw.gpu ? `<dt>Carte</dt><dd>${esc(hw.gpu)}</dd>` : ""}
          <dt>Processeur</dt><dd>${hw.threads || "?"} cœurs</dd>
          <dt>Version</dt><dd>Kairos ${esc(S.info.version)}</dd>
        </dl></div>
      ${S.info.sur_pc ? `<div class="srow"><div class="lbl">Téléphone<small>Même Wi-Fi que ce PC, puis scanne le QR code.</small></div><div><button class="btn" id="qrBtn" type="button">${icon("phone")}Afficher le QR code</button></div></div>` : ""}
    </section>
  </div>`;
  $("#gSave").addEventListener("click", async () => {
    const key = $("#gKey").value.trim();
    const body = { gemini_model: $("#gModel").value.trim() };
    if (key) body.gemini_key = key;
    const px = $("#pxKey").value.trim();
    if (px) body.pexels_key = px;
    try { await api("POST", "/api/reglages", body); toast("Réglages enregistrés", "ok"); S.info = await api("GET", "/api/info"); renderSettings(); } catch (e) { toast(e.message, "err"); }
  });
  $("#gTest").addEventListener("click", async (ev) => {
    const b = ev.currentTarget; b.disabled = true; b.textContent = "Test…";
    try { const r = await api("POST", "/api/gemini/test", { gemini_key: $("#gKey").value.trim() }); toast(r.message, r.ok ? "ok" : "err"); } catch (e) { toast(e.message, "err"); }
    b.disabled = false; b.textContent = "Tester";
  });
  const del = $("#gDel");
  if (del) del.addEventListener("click", async () => { await api("POST", "/api/reglages", { gemini_key: "" }); toast("Clé retirée", "ok"); S.info = await api("GET", "/api/info"); renderSettings(); });
  $("#cookies").addEventListener("change", async (e) => { try { await api("POST", "/api/reglages", { cookies_navigateur: e.target.value }); toast("Enregistré", "ok"); } catch (er) { toast(er.message, "err"); } });
  $("#theme").addEventListener("click", (e) => {
    const b = e.target.closest("[data-v]"); if (!b) return;
    $$("#theme [data-v]").forEach((x) => x.classList.toggle("on", x === b));
    store.set("localStorage", "cf_theme", b.dataset.v);
    applyTheme(b.dataset.v);
  });
  const qb = $("#qrBtn");
  if (qb) qb.addEventListener("click", () => openSheet({ type: "phone" }));
  drawMedias();
}

/* Musique de fond et logo : envoyés une fois, utilisés sur tous les clips */
function drawMedias() {
  const box = $("#medias");
  if (!box) return;
  const m = S.info.medias || {};
  box.innerHTML = `
    <div class="srow"><div class="lbl">Musique de fond<small>MP3, M4A ou WAV. Elle joue doucement sous les clips et baisse quand quelqu'un parle. Utilise une musique libre de droits.</small></div>
      <div class="media-row">${m.musique ? `<span class="pill">${icon("film")}${esc(m.musique.nom)}</span><button class="btn btn-ghost btn-danger" type="button" data-del="musique">Retirer</button>` : ""}
        <button class="btn" type="button" data-up="musique">${icon("upload")}${m.musique ? "Changer" : "Ajouter une musique"}</button></div></div>
    <div class="srow"><div class="lbl">Ton logo<small>PNG (fond transparent de préférence) ou JPG. Il s'affiche en filigrane dans un coin de chaque clip.</small></div>
      <div class="media-row">${m.logo ? `<img class="logo-prev" src="${URLS.logo(m.logo.v)}" alt="Ton logo"><button class="btn btn-ghost btn-danger" type="button" data-del="logo">Retirer</button>` : ""}
        <button class="btn" type="button" data-up="logo">${icon("upload")}${m.logo ? "Changer" : "Ajouter un logo"}</button></div></div>
    <input type="file" id="mediaInput" class="sr">`;
  const input = $("#mediaInput", box);
  $$("[data-up]", box).forEach((b) => b.addEventListener("click", () => {
    input.dataset.kind = b.dataset.up;
    input.accept = b.dataset.up === "logo" ? "image/png,image/jpeg,image/webp" : "audio/*,.mp3,.m4a,.wav,.ogg,.flac";
    input.click();
  }));
  input.addEventListener("change", async () => {
    const f = input.files[0];
    if (!f) return;
    try {
      const res = await fetch(`/api/medias/${input.dataset.kind}?nom=${encodeURIComponent(f.name)}`, { method: "PUT", body: f });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "L'envoi a échoué.");
      S.info.medias = data;
      toast(input.dataset.kind === "logo" ? "Logo ajouté" : "Musique ajoutée", "ok");
      drawMedias();
    } catch (e) { toast(e.message, "err"); }
    input.value = "";
  });
  $$("[data-del]", box).forEach((b) => b.addEventListener("click", async () => {
    try { S.info.medias = await api("DELETE", `/api/medias/${b.dataset.del}`); toast("Retiré", "ok"); drawMedias(); }
    catch (e) { toast(e.message, "err"); }
  }));
}

/* ------------------------------------------------------------------ schémas de cadrage */
function frame(inner) {
  return `<svg viewBox="0 0 40 64" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round">${inner}<rect x="1" y="1" width="38" height="62" rx="5"/></svg>`;
}
function illFace() {
  return frame(`<circle cx="20" cy="27" r="7"/><path d="M8 63c1-12 6-18 12-18s11 6 12 18"/><path d="M9 14V10h4M31 14V10h-4M9 40v4h4M31 40v4h-4" stroke="var(--accent)"/>`);
}
function illBlur() {
  return frame(`<rect x="1" y="1" width="38" height="62" rx="5" fill="currentColor" opacity=".12" stroke="none"/><rect x="1" y="23" width="38" height="20" fill="var(--panel)" stroke="var(--accent)"/><circle cx="20" cy="31" r="3"/><path d="M14 43c1-4 3-6 6-6s5 2 6 6"/>`);
}
function illSplit() {
  return frame(`<path d="M1 38h38" stroke="var(--accent)"/><rect x="11" y="15" width="18" height="10" rx="5"/><path d="M15 20h3M16.5 18.5v3"/><circle cx="25" cy="20" r=".6" fill="currentColor"/><circle cx="20" cy="48" r="4.5"/><path d="M12 63c1-6 4-9 8-9s7 3 8 9"/>`);
}
function illCenter() {
  return frame(`<path d="M20 4v6M20 54v6" stroke="var(--accent)" stroke-dasharray="2 2"/><circle cx="20" cy="27" r="6"/><path d="M10 54c1-9 5-14 10-14s9 5 10 14"/>`);
}

boot();

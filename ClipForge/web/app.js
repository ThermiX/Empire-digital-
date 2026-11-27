/* ClipForge — interface (HTML/JS sans dépendance, fonctionne hors ligne) */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const app = $("#app");

/* Adresses des fichiers servis par le PC (remplaçables pour un aperçu hors ligne) */
const URLS = window.CF_URLS || {
  style: (id) => `/api/styles/${id}.png`,
  thumb: (jid, n, v) => `/api/projets/${jid}/clips/${n}/miniature${v ? `?v=${v}` : ""}`,
  video: (jid, n, v) => `/api/projets/${jid}/clips/${n}/video?v=${v}`,
  download: (jid, n, v) => `/api/projets/${jid}/clips/${n}/video?telecharger=1&v=${v}`,
  zip: (jid) => `/api/projets/${jid}/zip`,
  qr: () => `/api/qr.svg?ts=${Date.now()}`,
};

/* Stockage du navigateur : peut être bloqué (navigation privée) */
const store = {
  get(area, k) { try { return window[area].getItem(k); } catch { return null; } },
  set(area, k, v) { try { window[area].setItem(k, v); } catch { /* ignore */ } },
  del(area, k) { try { window[area].removeItem(k); } catch { /* ignore */ } },
};

const S = {
  info: null,
  opts: null,
  file: null,
  uploading: null,
  jobs: [],
  job: null,
  jobKey: "",
  route: "",
  sheet: null, // { type: 'clip', n } | { type: 'regen' } | { type: 'phone' }
  timers: {},
};

const STEP_NAMES = { telechargement: "Téléchargement", transcription: "Transcription", analyse: "Moments forts", rendu: "Création" };
const STATE_NAMES = { attente: "En attente", en_cours: "En cours", termine: "Terminé", erreur: "Erreur", annule: "Annulé" };
const PART_NAMES = { hook: "Accroche", energie: "Énergie", emotion: "Émotion", texte: "Phrases fortes", rythme: "Rythme", scenes: "Dynamisme", ia: "Avis IA" };
const LANGS = [["auto", "Détection automatique"], ["fr", "Français"], ["en", "Anglais"], ["es", "Espagnol"], ["de", "Allemand"], ["it", "Italien"], ["pt", "Portugais"], ["ar", "Arabe"], ["nl", "Néerlandais"], ["tr", "Turc"], ["pl", "Polonais"], ["ru", "Russe"], ["ja", "Japonais"], ["ko", "Coréen"], ["zh", "Chinois"], ["hi", "Hindi"]];
const COLORS = ["", "#FFE81F", "#22E6C1", "#7C3AED", "#FF2E88", "#4ADE80", "#FF6B2C", "#60A5FA", "#FFFFFF"];
const CROP_MODES = [
  { id: "visage", t: "Visage qui parle", d: "La caméra suit la personne qui parle", svg: svgFace() },
  { id: "flou", t: "Fond flou", d: "Toute l'image, fond flouté derrière", svg: svgBlur() },
  { id: "split", t: "Écran partagé", d: "Jeu en haut, streamer en bas", svg: svgSplit() },
  { id: "centre", t: "Centré", d: "Recadrage simple au milieu", svg: svgCenter() },
];

/* ------------------------------------------------------------------ outils */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function icon(name, cls = "i") { return `<svg class="${cls}"><use href="#i-${name}"/></svg>`; }
function fmtTime(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
function fmtSize(b) {
  if (b > 1e9) return (b / 1e9).toFixed(1).replace(".", ",") + " Go";
  if (b > 1e6) return Math.round(b / 1e6) + " Mo";
  return Math.round(b / 1e3) + " Ko";
}
function scoreClass(s) { return s >= 80 ? "s-hi" : s >= 60 ? "s-mid" : "s-lo"; }
function host(url) { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } }
function dateFr(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" }) + " · " + d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

async function api(method, url, body) {
  const opt = { method, headers: {} };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(url, opt); } catch {
    throw new Error("ClipForge ne répond pas. Vérifie que la fenêtre « lancer.bat » est toujours ouverte sur le PC.");
  }
  let data = null;
  try { data = await res.json(); } catch { /* vide */ }
  if (!res.ok) throw new Error((data && data.detail) || `Erreur ${res.status}`);
  return data;
}

function toast(msg, type = "") {
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.innerHTML = (type === "ok" ? icon("check") : type === "err" ? icon("x") : "") + `<span>${esc(msg)}</span>`;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), type === "err" ? 6500 : 3200);
}

async function copyText(text, label = "Copié !") {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, text.length);
      const ok = document.execCommand("copy"); ta.remove();
      if (!ok) throw new Error();
    }
    toast(label, "ok");
  } catch { toast("Copie impossible : sélectionne le texte et copie-le à la main.", "err"); }
}

function setRangeFill(input) {
  const min = +input.min, max = +input.max, v = +input.value;
  input.style.setProperty("--p", ((v - min) / (max - min)) * 100 + "%");
}

/* ------------------------------------------------------------------ démarrage */
async function boot() {
  try {
    S.info = await api("GET", "/api/info");
  } catch (e) {
    app.innerHTML = `<div class="empty"><h2>Connexion impossible</h2><p>${esc(e.message)}</p></div>`;
    return;
  }
  S.opts = { ...S.info.options };
  try {
    const saved = JSON.parse(store.get("localStorage", "cf_opts") || "null");
    if (saved && typeof saved === "object") Object.assign(S.opts, saved);
  } catch { /* stockage indisponible */ }
  if (S.info.sur_pc) $("#phoneBtn").classList.remove("hidden");
  $("#phoneBtn").addEventListener("click", () => openSheet({ type: "phone" }));
  updateHw();
  window.addEventListener("hashchange", route);
  route();
  pollJobs();
  if (!S.info.materiel) setTimeout(refreshInfo, 2500);
}

async function refreshInfo() {
  try { S.info = { ...S.info, ...(await api("GET", "/api/info")) }; } catch { return; }
  updateHw();
  if (!S.info.materiel) setTimeout(refreshInfo, 2500);
}

function updateHw() {
  const hw = S.info && S.info.materiel;
  const chip = $("#hwChip");
  if (!hw) { chip.textContent = "Détection du matériel…"; return; }
  const gpu = hw.cuda || (hw.encoder && hw.encoder !== "libx264");
  chip.innerHTML = gpu ? `⚡ <b>Carte graphique</b> utilisée` : `Mode <b>processeur</b>`;
  chip.title = `Transcription : ${hw.transcription}\nEncodage vidéo : ${hw.encodage}`;
}

function saveOpts() {
  store.set("localStorage", "cf_opts", JSON.stringify(S.opts));
}

/* ------------------------------------------------------------------ routage */
function route() {
  const h = location.hash.replace(/^#\/?/, "");
  clearTimeout(S.timers.job);
  S.job = null; S.jobKey = "";
  let nav = "creer";
  if (h.startsWith("projet-")) { nav = "projets"; renderJob(decodeURIComponent(h.slice(7))); }
  else if (h === "projets") { nav = "projets"; renderJobs(); }
  else if (h === "reglages") { nav = "reglages"; renderSettings(); }
  else renderCreate();
  S.route = h;
  $$("[data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === nav));
  window.scrollTo(0, 0);
}

/* ------------------------------------------------------------------ CRÉER */
function renderCreate() {
  const o = S.opts;
  const gemini = S.info.gemini;
  app.innerHTML = `
  <h1>Une vidéo longue,<br><span class="grad-text">${o.nb_clips} clips prêts à poster.</span></h1>
  <p class="lead">Colle un lien YouTube, TikTok, Twitch, Kick ou X — ou envoie une vidéo. ClipForge trouve les meilleurs moments, recadre en 9:16 et ajoute des sous-titres animés.</p>
  <div class="hero-badges"><span>100 % gratuit</span><span>Tourne sur ton PC</span><span>Sous-titres mot à mot</span><span>Titres + hashtags</span></div>

  <div class="create-grid">
    <div class="create-col">
      <section class="card">
        <div class="card-head"><span class="step">1</span><h2>La vidéo</h2></div>
        <label class="field">
          <span>Lien(s) de la vidéo — un par ligne pour en mettre plusieurs en file d'attente</span>
          <textarea class="input links-box" id="links" rows="3" placeholder="https://www.youtube.com/watch?v=…" autocomplete="off" autocapitalize="off" spellcheck="false"></textarea>
        </label>
        <div class="row" style="margin-top:10px">
          ${navigator.clipboard && window.isSecureContext ? `<button class="btn btn-sm" id="pasteBtn" type="button">${icon("paste")}Coller</button>` : ""}
          <span class="small faint grow">Fonctionne avec YouTube, TikTok, Twitch, Kick, X, Instagram…</span>
        </div>
        <div id="fileZone"></div>
        <input type="file" id="fileInput" accept="video/*,.mkv,.mov,.mp4,.webm,.avi,.ts,.flv" class="sr">
      </section>

      <section class="card">
        <div class="card-head"><span class="step">2</span><h2>Les clips</h2></div>
        <div class="stack">
          <div>
            <div class="row"><h3 class="grow">Nombre de clips</h3></div>
            <div class="slider-row"><input type="range" id="nb" min="7" max="30" step="1" value="${o.nb_clips}" aria-label="Nombre de clips"><span class="val" id="nbVal">${o.nb_clips}</span></div>
          </div>
          <div>
            <div class="row"><h3 class="grow">Durée de chaque clip</h3></div>
            <div class="slider-row"><input type="range" id="dur" min="15" max="90" step="5" value="${o.duree}" aria-label="Durée"><span class="val" id="durVal">${o.duree}<small> s</small></span></div>
            <p class="small faint" style="margin:4px 0 0">Durée visée : chaque clip se termine sur une phrase complète, jamais coupée.</p>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head"><span class="step">3</span><h2>Recadrage 9:16</h2></div>
        <div class="choices four" id="crop">
          ${CROP_MODES.map((m) => `<button type="button" class="choice ${o.recadrage === m.id ? "on" : ""}" data-v="${m.id}"><div class="ill">${m.svg}</div><div class="t">${m.t}</div><div class="d">${m.d}</div></button>`).join("")}
        </div>
        <div id="splitOpts" class="${o.recadrage === "split" ? "" : "hidden"}" style="margin-top:12px">
          <div class="grid-2">
            <label class="field"><span>Position de la caméra</span>
              <select class="input" id="facecam">
                ${[["auto", "Automatique"], ["haut-gauche", "En haut à gauche"], ["haut-droite", "En haut à droite"], ["bas-gauche", "En bas à gauche"], ["bas-droite", "En bas à droite"]].map(([v, l]) => `<option value="${v}" ${o.facecam === v ? "selected" : ""}>${l}</option>`).join("")}
              </select></label>
            <label class="field"><span>Taille du jeu (haut)</span>
              <select class="input" id="ratio">
                ${[[0.5, "Moitié / moitié"], [0.6, "60 % jeu"], [0.67, "2/3 jeu"]].map(([v, l]) => `<option value="${v}" ${Math.abs(o.split_ratio - v) < 0.02 ? "selected" : ""}>${l}</option>`).join("")}
              </select></label>
          </div>
        </div>
      </section>
    </div>

    <div class="create-col">
      <section class="card">
        <div class="card-head"><span class="step">4</span><h2>Sous-titres animés</h2></div>
        <div class="choices styles" id="styles">
          ${S.info.styles.map((st) => `<button type="button" class="choice style-choice ${o.style === st.id ? "on" : ""}" data-v="${st.id}" title="${esc(st.description)}"><img src="${URLS.style(st.id)}" alt="Aperçu du style ${esc(st.nom)}" loading="lazy"><div class="t">${esc(st.nom)}</div></button>`).join("")}
        </div>
        <div class="stack" style="margin-top:14px">
          <div><h3 style="margin-bottom:8px">Couleur du mot prononcé</h3>
            <div class="swatches" id="colors">${COLORS.map((c) => `<button type="button" class="swatch ${o.couleur === c ? "on" : ""}" data-v="${c}" ${c ? `style="background:${c}" aria-label="Couleur ${c}"` : `aria-label="Couleur du style" title="Couleur du style"`}>${c ? "" : "Auto"}</button>`).join("")}</div>
          </div>
          <div class="row">
            <div><h3 style="margin-bottom:8px">Mots à l'écran</h3><div class="seg" id="mpl">${[1, 2, 3, 4].map((v) => `<button type="button" data-v="${v}" class="${o.mots_par_ligne === v ? "on" : ""}">${v}</button>`).join("")}</div></div>
            <div><h3 style="margin-bottom:8px">Taille</h3><div class="seg" id="size">${[["s", "S"], ["m", "M"], ["l", "L"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${o.taille === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
          </div>
          <div><h3 style="margin-bottom:8px">Position</h3><div class="seg" id="pos">${[["auto", "Auto"], ["haut", "Haut"], ["milieu", "Milieu"], ["bas", "Bas"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${o.position === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
          <div class="toggles">
            ${toggle("majuscules", "Majuscules", "Texte en capitales (plus percutant)")}
            ${toggle("emojis", "Emojis automatiques", "Un emoji apparaît sur les mots clés")}
            ${toggle("hook_ecran", "Titre d'accroche au début", "Affiché pendant les 3 premières secondes")}
            ${toggle("barre_progression", "Barre de progression", "Fine barre en bas du clip")}
          </div>
        </div>

        <details class="more" id="adv">
          <summary>${icon("chev")}Réglages avancés</summary>
          <div class="stack">
            <label class="field"><span>Transcription</span>
              <select class="input" id="model">
                ${S.info.modeles.map((m) => `<option value="${m.id}" ${o.modele === m.id ? "selected" : ""}>${esc(m.nom)}${m.telecharge ? "" : " — à télécharger"}</option>`).join("")}
              </select></label>
            <p class="small faint" style="margin:-4px 0 0">Rapide : idéal sur un petit PC. Précis : meilleur texte, conseillé avec une carte graphique NVIDIA.</p>
            <label class="field"><span>Langue de la vidéo</span>
              <select class="input" id="lang">${LANGS.map(([v, l]) => `<option value="${v}" ${o.langue === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            <div class="grid-2">
              <label class="field"><span>Qualité du téléchargement</span>
                <select class="input" id="quality">${[["720", "720p (léger)"], ["1080", "1080p (conseillé)"], ["1440", "1440p"], ["max", "Meilleure disponible"]].map(([v, l]) => `<option value="${v}" ${o.qualite === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
              <label class="field"><span>Images par seconde</span>
                <select class="input" id="fps">${[[30, "30 i/s"], [60, "60 i/s (jeux)"]].map(([v, l]) => `<option value="${v}" ${+o.fps === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            </div>
            <div class="grid-2">
              <label class="field"><span>Analyser à partir de</span><input class="input" id="from" placeholder="ex. 10:00" value="${esc(o.debut)}" inputmode="numeric"></label>
              <label class="field"><span>Jusqu'à</span><input class="input" id="to" placeholder="ex. 1:20:00" value="${esc(o.fin)}" inputmode="numeric"></label>
            </div>
            <p class="small faint" style="margin:-4px 0 0">Pratique pour un long live : ClipForge ne traite que ce passage.</p>
            <div class="toggles">${gemini ? toggle("gemini", "Améliorer avec Gemini", "Classement et titres affinés par l'IA (clé enregistrée)") : `<p class="small muted" style="margin:0">Option : ajoute une clé Gemini gratuite dans <a href="#reglages">Réglages</a> pour affiner le choix des moments et les titres.</p>`}</div>
          </div>
        </details>
      </section>
    </div>
  </div>
  <div class="sticky-cta"><button class="btn btn-primary btn-xl" id="go" type="button">${icon("spark")}<span>Lancer ClipForge</span></button>
    <div class="upload-bar hidden" id="upBar"><div class="progress"><i style="width:0%"></i></div><p class="small muted" id="upTxt" style="margin:6px 0 0"></p></div>
  </div>`;

  renderFileZone();
  const links = $("#links");
  links.value = store.get("sessionStorage", "cf_links") || "";
  links.addEventListener("input", () => store.set("sessionStorage", "cf_links", links.value));
  const paste = $("#pasteBtn");
  if (paste) paste.addEventListener("click", async () => {
    try { const t = await navigator.clipboard.readText(); links.value = (links.value.trim() ? links.value.trim() + "\n" : "") + t.trim(); links.dispatchEvent(new Event("input")); } catch { toast("Autorise l'accès au presse-papiers, ou colle avec un appui long.", "err"); }
  });

  const nb = $("#nb"), dur = $("#dur");
  [nb, dur].forEach(setRangeFill);
  nb.addEventListener("input", () => { o.nb_clips = +nb.value; $("#nbVal").textContent = nb.value; setRangeFill(nb); $("h1 .grad-text").textContent = `${o.nb_clips} clips prêts à poster.`; saveOpts(); });
  dur.addEventListener("input", () => { o.duree = +dur.value; $("#durVal").innerHTML = `${dur.value}<small> s</small>`; setRangeFill(dur); saveOpts(); });

  pick("#crop", (v) => { o.recadrage = v; $("#splitOpts").classList.toggle("hidden", v !== "split"); });
  pick("#styles", (v) => { o.style = v; });
  pick("#colors", (v) => { o.couleur = v; });
  pick("#mpl", (v) => { o.mots_par_ligne = +v; });
  pick("#size", (v) => { o.taille = v; });
  pick("#pos", (v) => { o.position = v; });
  bindSelect("#facecam", "facecam"); bindSelect("#ratio", "split_ratio", Number); bindSelect("#model", "modele");
  bindSelect("#lang", "langue"); bindSelect("#quality", "qualite"); bindSelect("#fps", "fps", Number);
  $("#from").addEventListener("input", (e) => { o.debut = e.target.value; saveOpts(); });
  $("#to").addEventListener("input", (e) => { o.fin = e.target.value; saveOpts(); });
  $$(".toggle input").forEach((inp) => inp.addEventListener("change", () => { o[inp.dataset.k] = inp.checked; saveOpts(); }));
  $("#go").addEventListener("click", launch);

  // glisser-déposer sur toute la page
  document.ondragover = (e) => { e.preventDefault(); const z = $(".drop"); if (z) z.classList.add("over"); };
  document.ondragleave = (e) => { if (!e.relatedTarget) { const z = $(".drop"); if (z) z.classList.remove("over"); } };
  document.ondrop = (e) => {
    e.preventDefault();
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f && S.route !== "reglages") { S.file = f; if (S.route && S.route !== "creer") location.hash = "#creer"; else renderFileZone(); }
  };
  $("#fileInput").addEventListener("change", (e) => { if (e.target.files[0]) { S.file = e.target.files[0]; renderFileZone(); } });
}

function toggle(key, title, sub) {
  return `<label class="toggle"><span class="txt">${title}<small>${sub}</small></span><span class="switch"><input type="checkbox" data-k="${key}" ${S.opts[key] ? "checked" : ""}><span></span></span></label>`;
}
function pick(sel, fn) {
  const root = $(sel);
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-v]");
    if (!b) return;
    $$("[data-v]", root).forEach((x) => x.classList.toggle("on", x === b));
    fn(b.dataset.v);
    saveOpts();
  });
}
function bindSelect(sel, key, cast = String) {
  const el = $(sel);
  if (el) el.addEventListener("change", () => { S.opts[key] = cast(el.value); saveOpts(); });
}

function renderFileZone() {
  const z = $("#fileZone");
  if (!z) return;
  if (S.file) {
    z.innerHTML = `<div class="file-chip">${icon("film")}<span class="name">${esc(S.file.name)}</span><span class="small muted">${fmtSize(S.file.size)}</span><button class="btn btn-ghost btn-icon btn-sm" id="rmFile" type="button" aria-label="Retirer le fichier">${icon("x")}</button></div>`;
    $("#rmFile").addEventListener("click", () => { S.file = null; $("#fileInput").value = ""; renderFileZone(); });
  } else {
    z.innerHTML = `<div class="drop" id="drop" role="button" tabindex="0">${icon("upload")}<div><b>Ou envoie une vidéo</b> depuis ${S.info.sur_pc ? "ton PC (glisse-la ici)" : "ta galerie"}</div><div class="small faint">MP4, MOV, MKV, WEBM…</div></div>`;
    const d = $("#drop");
    d.addEventListener("click", () => $("#fileInput").click());
    d.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") $("#fileInput").click(); });
  }
}

async function launch() {
  const btn = $("#go");
  const links = $("#links").value.split(/\s+/).map((s) => s.trim()).filter(Boolean);
  if (!S.file && !links.length) { toast("Colle un lien ou choisis une vidéo.", "err"); $("#links").focus(); return; }
  btn.disabled = true;
  try {
    if (S.file) await uploadFile(S.file);
    if (links.length) {
      const r = await api("POST", "/api/projets", { liens: links, options: S.opts });
      if (r.refuses && r.refuses.length) toast(`${r.refuses.length} ligne(s) ignorée(s) : ce n'étaient pas des liens.`, "err");
      $("#links").value = ""; store.del("sessionStorage", "cf_links");
      toast(r.projets.length > 1 ? `${r.projets.length} vidéos ajoutées à la file d'attente` : "C'est parti !", "ok");
      location.hash = r.projets.length === 1 && !S.lastUploadId ? `#projet-${r.projets[0].id}` : "#projets";
    } else if (S.lastUploadId) {
      location.hash = `#projet-${S.lastUploadId}`;
    }
    S.lastUploadId = null;
    pollJobs();
  } catch (e) {
    toast(e.message, "err");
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
      txt.textContent = `Envoi de la vidéo… ${Math.round(p * 100)} % · ${fmtSize(speed)}/s`;
    };
    xhr.onload = () => {
      bar.classList.add("hidden");
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch { /* */ }
      if (xhr.status >= 200 && xhr.status < 300) {
        S.file = null; renderFileZone();
        S.lastUploadId = data.projet.id;
        toast("Vidéo reçue, c'est parti !", "ok");
        resolve();
      } else reject(new Error((data && data.detail) || "L'envoi a échoué."));
    };
    xhr.onerror = () => { bar.classList.add("hidden"); reject(new Error("L'envoi a été coupé. Vérifie le Wi-Fi puis réessaie.")); };
    txt.textContent = "Envoi de la vidéo…";
    xhr.send(file);
  });
}

/* ------------------------------------------------------------------ PROJETS */
async function pollJobs() {
  clearTimeout(S.timers.jobs);
  try {
    const r = await api("GET", "/api/projets");
    S.jobs = r.projets;
    const active = S.jobs.filter((j) => j.etat === "en_cours" || j.etat === "attente").length;
    $$("[data-badge]").forEach((b) => { b.textContent = active; b.classList.toggle("hidden", !active); });
    if (S.route === "projets") drawJobs();
    S.timers.jobs = setTimeout(pollJobs, active ? 2000 : 6000);
  } catch {
    S.timers.jobs = setTimeout(pollJobs, 5000);
  }
}

function renderJobs() {
  app.innerHTML = `<div class="row" style="margin-bottom:14px"><h1 class="grow" style="margin:0">Projets</h1><a class="btn btn-primary btn-sm" href="#creer">${icon("plus")}Nouveau</a></div><div id="jobList"></div>`;
  drawJobs();
  pollJobs();
}

function drawJobs() {
  const list = $("#jobList");
  if (!list) return;
  if (!S.jobs.length) {
    list.innerHTML = `<div class="empty"><div class="big">${icon("film")}</div><h2>Aucun projet pour l'instant</h2><p>Colle un lien de vidéo pour créer tes premiers clips.</p><a class="btn btn-primary" href="#creer">${icon("plus")}Créer des clips</a></div>`;
    return;
  }
  list.innerHTML = `<div class="jobs">${S.jobs.map(jobCard).join("")}</div>`;
}

function jobCard(j) {
  const active = j.etat === "en_cours" || j.etat === "attente";
  const thumb = j.miniature ? `style="background-image:url('${URLS.thumb(j.id, parseInt(j.miniature.slice(5, 7), 10))}')"` : "";
  let line = "";
  if (j.etat === "en_cours") line = `<div class="progress"><i style="width:${(j.progression * 100).toFixed(1)}%"></i></div><div class="msg">${esc(STEP_NAMES[j.etape] || "")} · ${esc(j.message)}</div>`;
  else if (j.etat === "attente") line = `<div class="msg">${j.position ? `Position ${j.position} dans la file d'attente` : esc(j.message)}</div>`;
  else if (j.etat === "erreur") line = `<div class="err">${esc(j.erreur)}</div>`;
  else if (j.etat === "termine") line = `<div class="msg">${j.nb_clips} clips · meilleur score ${j.meilleur_score ?? "–"}</div>`;
  return `<a class="job" href="#projet-${j.id}">
    <div class="thumb" ${thumb}>${j.miniature ? "" : icon(active ? "refresh" : "film")}</div>
    <div class="body">
      <div class="row" style="gap:8px"><span class="state ${j.etat}">${STATE_NAMES[j.etat] || j.etat}</span><span class="small faint">${dateFr(j.cree_le)}</span></div>
      <div class="title">${esc(j.titre)}</div>
      <div class="meta">${host(j.source) ? `<span>${esc(host(j.source))}</span>` : ""}${j.duree ? `<span>${fmtTime(j.duree)}</span>` : ""}</div>
      ${line}
    </div></a>`;
}

/* ------------------------------------------------------------------ UN PROJET */
async function renderJob(id) {
  app.innerHTML = `<a class="back" href="#projets">${icon("left")}Projets</a><div id="jobView"><div class="empty">Chargement…</div></div>`;
  S.jobId = id;
  await loadJob(id, true);
}

async function loadJob(id, first = false) {
  clearTimeout(S.timers.job);
  if (S.jobId !== id || !location.hash.replace(/^#\/?/, "").startsWith("projet-")) return;
  let job;
  try { job = await api("GET", `/api/projets/${encodeURIComponent(id)}`); } catch (e) {
    if (first) $("#jobView").innerHTML = `<div class="empty"><h2>Projet introuvable</h2><p>${esc(e.message)}</p></div>`;
    S.timers.job = setTimeout(() => loadJob(id), 5000);
    return;
  }
  S.job = job;
  const key = JSON.stringify([job.etat, job.etape, job.progression, job.message, job.erreur, job.notes, job.position, job.source_dispo, job.titre,
    job.clips.map((c) => [c.n, c.etat, Math.round((c.progression || 0) * 20), c.version, c.titre, c.score, c.note])]);
  if (key !== S.jobKey) { S.jobKey = key; drawJob(job); }
  if (S.sheet && S.sheet.type === "clip") refreshClipSheet();
  const busy = job.etat === "en_cours" || job.etat === "attente" || job.clips.some((c) => c.etat === "rendu" || c.etat === "attente");
  S.timers.job = setTimeout(() => loadJob(id), busy ? 1500 : 8000);
}

function drawJob(job) {
  const v = $("#jobView");
  if (!v) return;
  const active = job.etat === "en_cours" || job.etat === "attente";
  const ready = job.clips.filter((c) => c.etat === "pret").length;
  const stepKeys = Object.keys(STEP_NAMES);
  const cur = stepKeys.indexOf(job.etape);
  const src = job.source.url ? `<a href="${esc(job.source.url)}" target="_blank" rel="noopener" class="faint">${esc(host(job.source.url) || "lien")}</a>` : esc(job.source.nom || "fichier");
  v.innerHTML = `
    <div class="proj-head">
      <div class="row" style="gap:8px"><span class="state ${job.etat}">${STATE_NAMES[job.etat]}</span><span class="small faint">${src}${job.duree ? " · " + fmtTime(job.duree) : ""}${job.langue ? " · " + esc(job.langue.toUpperCase()) : ""}</span></div>
      <h1>${esc(job.titre)}</h1>
    </div>
    ${active ? `<div class="card">
        <div class="row"><b class="grow">${job.etat === "attente" ? (job.position ? `En attente · position ${job.position}` : "En attente…") : esc(STEP_NAMES[job.etape] || "Préparation")}</b><span class="muted small">${Math.round(job.progression * 100)} %</span></div>
        <div class="progress ${job.etat === "attente" ? "indeterminate" : ""}" style="margin-top:10px"><i style="width:${(job.progression * 100).toFixed(1)}%"></i></div>
        <p class="small muted" style="margin:8px 0 0">${esc(job.message)}</p>
        <div class="steps">${stepKeys.map((k, i) => `<div class="s ${i < cur ? "done" : i === cur ? "now" : ""}">${STEP_NAMES[k]}</div>`).join("")}</div>
        <div class="row" style="margin-top:12px"><button class="btn btn-sm btn-danger" data-act="cancel" type="button">${icon("x")}Annuler</button><span class="small faint">Tu peux fermer cette page : le travail continue sur le PC.</span></div>
      </div>` : ""}
    ${job.etat === "erreur" ? `<div class="note err">${icon("x")}<div><b>Ça n'a pas marché.</b><br>${esc(job.erreur)}</div></div>` : ""}
    ${(job.notes || []).map((n) => `<div class="note">${icon("spark")}<div>${esc(n)}</div></div>`).join("")}
    ${!active ? `<div class="proj-actions">
        ${ready ? `<a class="btn btn-primary" href="${URLS.zip(job.id)}">${icon("download")}Tout télécharger (${ready})</a>` : ""}
        ${job.source_dispo && job.clips.length ? `<button class="btn" data-act="regen" type="button">${icon("wand")}Refaire la sélection</button>` : ""}
        ${job.etat === "erreur" || job.etat === "annule" ? `<button class="btn" data-act="retry" type="button">${icon("refresh")}Réessayer</button>` : ""}
        ${S.info.sur_pc ? `<button class="btn" data-act="folder" type="button">${icon("folder")}Ouvrir le dossier</button>` : ""}
        ${job.source_dispo && job.etat === "termine" ? `<button class="btn btn-ghost" data-act="free" type="button" title="Supprime la vidéo source pour gagner de la place (les clips restent)">${icon("broom")}Libérer de l'espace</button>` : ""}
        <button class="btn btn-ghost" data-act="delete" type="button">${icon("trash")}Supprimer</button>
      </div>` : ""}
    ${job.clips.length ? `<div class="row" style="margin-top:18px"><h2 class="grow">${job.clips.length} clips · classés par score viral</h2></div>
      <div class="clips">${job.clips.map((c, i) => clipCard(job, c, i)).join("")}</div>` : ""}`;
  $$("[data-act]", v).forEach((b) => b.addEventListener("click", () => jobAction(b.dataset.act)));
  $$(".clip", v).forEach((el) => el.addEventListener("click", () => openSheet({ type: "clip", n: +el.dataset.n })));
}

function clipCard(job, c, i) {
  const ready = c.etat === "pret";
  const poster = ready ? `style="background-image:url('${URLS.thumb(job.id, c.n, c.version)}')"` : "";
  let busy = "";
  if (c.etat === "rendu") busy = `<div class="busy"><div><div class="ring" style="--v:${Math.round((c.progression || 0) * 100)}" data-l="${Math.round((c.progression || 0) * 100)}%"></div>Création…</div></div>`;
  else if (c.etat === "attente") busy = `<div class="busy"><div>${icon("refresh")}<br>En attente</div></div>`;
  else if (c.etat === "erreur") busy = `<div class="busy" style="color:#fca5a5">Échec<br><span class="small">Touche pour voir</span></div>`;
  return `<button class="clip" type="button" data-n="${c.n}">
    <div class="poster" ${poster}>
      <span class="score ${scoreClass(c.score)}">${c.score}</span>
      <span class="rank">#${i + 1}</span>
      <span class="dur">${fmtTime(c.duree)}</span>
      ${busy}
    </div>
    <div class="ctitle">${esc(c.titre)}</div></button>`;
}

async function jobAction(act) {
  const job = S.job;
  if (!job) return;
  try {
    if (act === "cancel") { await api("POST", `/api/projets/${job.id}/annuler`); toast("Annulation…"); }
    else if (act === "retry") { await api("POST", `/api/projets/${job.id}/relancer`); toast("Relancé", "ok"); }
    else if (act === "folder") { await api("POST", `/api/projets/${job.id}/dossier`); }
    else if (act === "regen") { openSheet({ type: "regen" }); return; }
    else if (act === "free") {
      if (!confirm("Supprimer la vidéo source de ce projet ?\nLes clips restent, mais tu ne pourras plus les modifier ni refaire la sélection.")) return;
      const r = await api("POST", `/api/projets/${job.id}/liberer`);
      toast(`${fmtSize(r.octets)} libérés`, "ok");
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

/* ------------------------------------------------------------------ FEUILLES (fenêtres) */
function openSheet(spec) {
  S.sheet = spec;
  const root = $("#sheetRoot");
  root.innerHTML = `<div class="sheet-wrap" id="sheetWrap"><div class="sheet" role="dialog" aria-modal="true" id="sheet"></div></div>`;
  $("#sheetWrap").addEventListener("click", (e) => { if (e.target.id === "sheetWrap") closeSheet(); });
  document.addEventListener("keydown", escClose);
  document.body.style.overflow = "hidden";
  if (spec.type === "clip") drawClipSheet();
  else if (spec.type === "regen") drawRegenSheet();
  else if (spec.type === "phone") drawPhoneSheet();
}
function escClose(e) { if (e.key === "Escape") closeSheet(); }
function closeSheet() {
  const vid = $("#sheet video");
  if (vid) { vid.pause(); vid.removeAttribute("src"); vid.load(); }
  $("#sheetRoot").innerHTML = "";
  S.sheet = null;
  document.body.style.overflow = "";
  document.removeEventListener("keydown", escClose);
}
function sheetBar(title, extra = "") {
  return `<div class="sheet-bar">${extra}<h2>${title}</h2><button class="btn btn-ghost btn-icon" type="button" data-close aria-label="Fermer">${icon("x")}</button></div>`;
}

/* ---- Clip ---- */
function currentClip() {
  return S.job && S.sheet ? S.job.clips.find((c) => c.n === S.sheet.n) : null;
}

function drawClipSheet() {
  const job = S.job, c = currentClip();
  if (!c) { closeSheet(); return; }
  const idx = job.clips.indexOf(c);
  const prev = job.clips[idx - 1], next = job.clips[idx + 1];
  const o = { ...job.options, ...(c.options || {}) };
  const allText = `${c.description}\n\n${(c.hashtags || []).join(" ")}`;
  const parts = Object.entries(c.details || {});
  const sh = $("#sheet");
  sh.innerHTML = `${sheetBar(`Clip #${idx + 1}`, `<button class="btn btn-ghost btn-icon" data-go="${prev ? prev.n : ""}" ${prev ? "" : "disabled"} aria-label="Clip précédent" type="button">${icon("left")}</button><button class="btn btn-ghost btn-icon" data-go="${next ? next.n : ""}" ${next ? "" : "disabled"} aria-label="Clip suivant" type="button">${icon("right")}</button>`)}
  <div class="clip-layout">
    <div>
      <div class="player" id="player">${playerInner(job, c)}</div>
      <div class="grid-2" style="margin-top:10px">
        <a class="btn btn-primary ${c.etat === "pret" ? "" : "hidden"}" id="dlBtn" href="${URLS.download(job.id, c.n, c.version)}" download>${icon("download")}Télécharger</a>
        <button class="btn" type="button" id="copyAll">${icon("copy")}Copier le texte</button>
      </div>
      <p class="small faint" style="text-align:center;margin:8px 0 0">Sur iPhone : ouvre la vidéo, puis Partager → Enregistrer la vidéo.</p>
    </div>
    <div class="stack">
      <div class="card">
        <div class="score-box">
          <div class="big-score ${scoreClass(c.score)}">${c.score}</div>
          <div class="bars">${parts.map(([k, v]) => `<div class="bar"><span>${PART_NAMES[k] || k}</span><div class="progress"><i style="width:${v}%"></i></div><b>${v}</b></div>`).join("")}</div>
        </div>
        <p class="small muted" style="margin:12px 0 0">Passage de la vidéo : <b>${fmtTime(c.debut_source ?? c.debut)} → ${fmtTime((c.debut_source ?? c.debut) + c.duree)}</b> · ${fmtTime(c.duree)}${c.ia ? ' · <span class="tag-ia">IA</span>' : ""}</p>
        ${c.note ? `<div class="note">${icon("spark")}<div>${esc(c.note)}</div></div>` : ""}
      </div>
      <div class="card stack">
        <label class="field"><span>Titre</span><div class="copy-field"><input class="input" id="fTitle" value="${esc(c.titre)}"><button class="btn btn-ghost btn-icon btn-sm" type="button" data-copy="fTitle" aria-label="Copier le titre">${icon("copy")}</button></div></label>
        <label class="field"><span>Description</span><div class="copy-field"><textarea class="input" id="fDesc" rows="5">${esc(c.description)}</textarea><button class="btn btn-ghost btn-icon btn-sm" type="button" data-copy="fDesc" aria-label="Copier la description">${icon("copy")}</button></div></label>
        <label class="field"><span>Hashtags</span><div class="copy-field"><input class="input" id="fTags" value="${esc((c.hashtags || []).join(" "))}"><button class="btn btn-ghost btn-icon btn-sm" type="button" data-copy="fTags" aria-label="Copier les hashtags">${icon("copy")}</button></div></label>
        <button class="btn btn-sm" type="button" id="saveMeta">${icon("check")}Enregistrer le texte</button>
      </div>
      <details class="card more" id="editBox" style="margin-top:12px;border-top:1px solid var(--border)">
        <summary style="padding:0">${icon("chev")}Modifier la vidéo du clip</summary>
        <div class="stack" style="margin-top:14px">
          <label class="field"><span>Accroche affichée au début</span><input class="input" id="fHook" value="${esc(c.hook)}" maxlength="90"></label>
          <div class="grid-2">
            <label class="field"><span>Style des sous-titres</span><select class="input" id="eStyle">${S.info.styles.map((s) => `<option value="${s.id}" ${o.style === s.id ? "selected" : ""}>${esc(s.nom)}</option>`).join("")}</select></label>
            <label class="field"><span>Recadrage</span><select class="input" id="eCrop">${CROP_MODES.map((m) => `<option value="${m.id}" ${o.recadrage === m.id ? "selected" : ""}>${m.t}</option>`).join("")}</select></label>
          </div>
          <div class="grid-2">
            <div class="field"><span>Début</span><div class="nudge"><button class="btn btn-sm btn-icon" type="button" data-nudge="debut:-1">−1</button><span class="val" id="vDeb">${fmtTime(c.debut_source ?? c.debut)}</span><button class="btn btn-sm btn-icon" type="button" data-nudge="debut:1">+1</button></div></div>
            <div class="field"><span>Fin</span><div class="nudge"><button class="btn btn-sm btn-icon" type="button" data-nudge="fin:-1">−1</button><span class="val" id="vFin">${fmtTime((c.debut_source ?? c.debut) + c.duree)}</span><button class="btn btn-sm btn-icon" type="button" data-nudge="fin:1">+1</button></div></div>
          </div>
          <label class="field"><span>Texte des sous-titres (corrige une faute, le minutage est conservé)</span><textarea class="input" id="fWords" rows="6" placeholder="Chargement…"></textarea></label>
          <button class="btn btn-primary" type="button" id="rerender">${icon("refresh")}Enregistrer et recréer le clip</button>
          ${job.source_dispo ? "" : `<p class="small" style="color:#fca5a5;margin:0">La vidéo source a été supprimée : seul le texte peut être modifié.</p>`}
        </div>
      </details>
    </div>
  </div>`;
  S.sheet.edit = { debut: c.debut, fin: c.fin };
  S.sheet.version = c.version; S.sheet.etat = c.etat;
  $("[data-close]", sh).addEventListener("click", closeSheet);
  $$("[data-go]", sh).forEach((b) => b.addEventListener("click", () => { if (b.dataset.go) { closePlayer(); S.sheet.n = +b.dataset.go; drawClipSheet(); } }));
  $$("[data-copy]", sh).forEach((b) => b.addEventListener("click", () => copyText($("#" + b.dataset.copy).value)));
  $("#copyAll").addEventListener("click", () => copyText(`${$("#fDesc").value}\n\n${$("#fTags").value}`, "Description + hashtags copiés"));
  $("#saveMeta").addEventListener("click", () => saveClip(false));
  $("#rerender").addEventListener("click", () => saveClip(true));
  $$("[data-nudge]", sh).forEach((b) => b.addEventListener("click", () => {
    const [k, d] = b.dataset.nudge.split(":");
    const e = S.sheet.edit, off = (c.debut_source ?? c.debut) - c.debut;
    e[k] = Math.max(0, +(e[k] + +d).toFixed(2));
    if (e.fin - e.debut < 3) e[k] = k === "debut" ? e.fin - 3 : e.debut + 3;
    $("#vDeb").textContent = fmtTime(e.debut + off); $("#vFin").textContent = fmtTime(e.fin + off);
  }));
  $("#editBox").addEventListener("toggle", loadWords, { once: true });
  void allText;
}

function playerInner(job, c) {
  if (c.etat === "pret") return `<video controls playsinline preload="metadata" poster="${URLS.thumb(job.id, c.n, c.version)}" src="${URLS.video(job.id, c.n, c.version)}"></video>`;
  if (c.etat === "erreur") return `<div class="busy" style="color:#fca5a5">${esc(c.note || "Ce clip n'a pas pu être créé.")}</div>`;
  const p = Math.round((c.progression || 0) * 100);
  return `<div class="busy"><div><div class="ring" style="--v:${p}" data-l="${p}%"></div>${c.etat === "rendu" ? "Création du clip…" : "En attente…"}</div></div>`;
}
function closePlayer() { const vid = $("#sheet video"); if (vid) vid.pause(); }

function refreshClipSheet() {
  const c = currentClip();
  if (!c || !S.sheet) return;
  if (c.version !== S.sheet.version || c.etat !== S.sheet.etat || c.etat === "rendu") {
    const changed = c.version !== S.sheet.version || c.etat !== S.sheet.etat;
    S.sheet.version = c.version; S.sheet.etat = c.etat;
    if (changed || c.etat === "rendu") $("#player").innerHTML = playerInner(S.job, c);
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
  const body = { titre: $("#fTitle").value, description: $("#fDesc").value, hashtags: $("#fTags").value, rendre: render };
  if (render) {
    body.hook = $("#fHook").value;
    body.options = { style: $("#eStyle").value, recadrage: $("#eCrop").value };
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
  sh.innerHTML = `${sheetBar("Refaire la sélection")}
    <p class="muted" style="margin-top:0">ClipForge garde la transcription (pas besoin de tout refaire) et choisit de nouveaux moments avec ces réglages. Les clips actuels seront remplacés.</p>
    <div class="stack">
      <div><h3>Nombre de clips</h3><div class="slider-row"><input type="range" id="rNb" min="7" max="30" value="${o.nb_clips}"><span class="val" id="rNbV">${o.nb_clips}</span></div></div>
      <div><h3>Durée</h3><div class="slider-row"><input type="range" id="rDur" min="15" max="90" step="5" value="${o.duree}"><span class="val" id="rDurV">${o.duree}<small> s</small></span></div></div>
      <div class="grid-2">
        <label class="field"><span>Recadrage</span><select class="input" id="rCrop">${CROP_MODES.map((m) => `<option value="${m.id}" ${o.recadrage === m.id ? "selected" : ""}>${m.t}</option>`).join("")}</select></label>
        <label class="field"><span>Sous-titres</span><select class="input" id="rStyle">${S.info.styles.map((s) => `<option value="${s.id}" ${o.style === s.id ? "selected" : ""}>${esc(s.nom)}</option>`).join("")}</select></label>
      </div>
      <button class="btn btn-primary btn-xl" id="rGo" type="button">${icon("wand")}Lancer la nouvelle sélection</button>
    </div>`;
  $("[data-close]", sh).addEventListener("click", closeSheet);
  const nb = $("#rNb"), dur = $("#rDur");
  [nb, dur].forEach(setRangeFill);
  nb.addEventListener("input", () => { $("#rNbV").textContent = nb.value; setRangeFill(nb); });
  dur.addEventListener("input", () => { $("#rDurV").innerHTML = `${dur.value}<small> s</small>`; setRangeFill(dur); });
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
  sh.innerHTML = `${sheetBar("Ouvrir sur ton téléphone")}
    ${u.telephone ? `<div class="qr"><img src="${URLS.qr()}" alt="QR code pour ouvrir ClipForge sur le téléphone"></div>
    <ol class="muted" style="padding-left:20px;line-height:1.7">
      <li>Connecte ton téléphone au <b>même Wi-Fi</b> que ce PC.</li>
      <li>Ouvre l'appareil photo et <b>scanne le QR code</b>.</li>
      <li>Astuce : « Ajouter à l'écran d'accueil » pour l'ouvrir comme une appli.</li>
    </ol>
    <div class="url-box">${esc(u.telephone)}</div>
    <p class="small faint">Ça ne s'ouvre pas ? Autorise Python dans le pare-feu Windows (réseau privé) puis réessaie. Le lien contient une clé secrète : ne le partage pas.</p>`
    : `<p class="muted">Aucun réseau Wi-Fi détecté sur ce PC. Connecte-le au Wi-Fi puis relance ClipForge.</p>`}`;
  $("[data-close]", sh).addEventListener("click", closeSheet);
}

/* ------------------------------------------------------------------ RÉGLAGES */
async function renderSettings() {
  app.innerHTML = `<h1>Réglages</h1><div id="setView"><div class="empty">Chargement…</div></div>`;
  let s;
  try { s = await api("GET", "/api/reglages"); } catch (e) { $("#setView").innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  const hw = S.info.materiel || {};
  $("#setView").innerHTML = `
  <div class="create-grid">
    <div class="create-col">
      <section class="card stack">
        <div class="card-head" style="margin:0"><h2 class="grow">${icon("spark")} Gemini (optionnel)</h2>${s.gemini_configuree ? `<span class="state termine">Clé active</span>` : `<span class="state">Désactivé</span>`}</div>
        <p class="muted small" style="margin:0">ClipForge marche à 100 % sans clé. Avec une clé <b>gratuite</b> Google Gemini, l'IA donne son avis sur les moments choisis et écrit des titres plus accrocheurs. Crée ta clé sur <b>aistudio.google.com</b> → « Get API key ».</p>
        <label class="field"><span>Clé API Gemini${s.gemini_configuree ? ` (enregistrée, finit par ${esc(s.gemini_fin)})` : ""}</span><input class="input" id="gKey" type="password" autocomplete="off" placeholder="${s.gemini_configuree ? "•••••••• (laisse vide pour garder)" : "Colle ta clé ici"}"></label>
        <label class="field"><span>Modèle (laisse vide pour automatique)</span><input class="input" id="gModel" value="${esc(s.gemini_model)}" placeholder="gemini-flash-latest" autocapitalize="off"></label>
        <div class="row"><button class="btn btn-primary btn-sm" id="gSave" type="button">${icon("check")}Enregistrer</button><button class="btn btn-sm" id="gTest" type="button">Tester</button>${s.gemini_configuree ? `<button class="btn btn-ghost btn-sm" id="gDel" type="button">${icon("trash")}Retirer la clé</button>` : ""}</div>
      </section>
      <section class="card stack">
        <h2>Téléchargements</h2>
        <label class="field"><span>Cookies du navigateur (vidéos qui demandent une connexion)</span>
          <select class="input" id="cookies">${[["", "Ne pas utiliser (conseillé)"], ["firefox", "Firefox"], ["edge", "Microsoft Edge"], ["chrome", "Google Chrome"], ["brave", "Brave"], ["opera", "Opera"]].map(([v, l]) => `<option value="${v}" ${s.cookies_navigateur === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <p class="small faint" style="margin:0">Utile si YouTube répond « confirme que tu n'es pas un robot ». Connecte-toi au site dans ce navigateur (Firefox marche le mieux ; Chrome doit être fermé).</p>
      </section>
    </div>
    <div class="create-col">
      <section class="card">
        <h2 style="margin-bottom:12px">Ton PC</h2>
        <dl class="kv">
          <dt>Transcription</dt><dd>${esc(hw.transcription || "Détection…")}</dd>
          <dt>Encodage vidéo</dt><dd>${esc(hw.encodage || "Détection…")}</dd>
          ${hw.gpu ? `<dt>Carte graphique</dt><dd>${esc(hw.gpu)}</dd>` : ""}
          <dt>Processeur</dt><dd>${hw.threads || "?"} cœurs</dd>
          <dt>Version</dt><dd>ClipForge ${esc(S.info.version)}</dd>
        </dl>
        ${hw.cuda || (hw.encoder && hw.encoder !== "libx264") ? "" : `<p class="small faint" style="margin:12px 0 0">Aucune carte graphique compatible trouvée : tout fonctionne sur le processeur, juste plus lentement. Astuce : choisis la transcription « Rapide ».</p>`}
      </section>
      ${S.info.sur_pc ? `<section class="card"><h2 style="margin-bottom:6px">Sur ton téléphone</h2><p class="muted small" style="margin:0 0 6px">Scanne ce QR code avec ton téléphone connecté au même Wi-Fi.</p><div class="qr" style="width:200px"><img src="${URLS.qr()}" alt="QR code d'accès"></div></section>` : ""}
    </div>
  </div>`;
  $("#gSave").addEventListener("click", async () => {
    const key = $("#gKey").value.trim();
    const body = { gemini_model: $("#gModel").value.trim() };
    if (key) body.gemini_key = key;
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
}

/* ------------------------------------------------------------------ illustrations */
function phone(inner) {
  return `<svg viewBox="0 0 60 100" xmlns="http://www.w3.org/2000/svg"><defs><clipPath id="cp${inner.length}"><rect x="4" y="4" width="52" height="92" rx="8"/></clipPath></defs><g clip-path="url(#cp${inner.length})">${inner}</g><rect x="4" y="4" width="52" height="92" rx="8" fill="none" stroke="#9b9bb0" stroke-width="2.5"/></svg>`;
}
function svgFace() {
  return phone(`<rect x="0" y="0" width="60" height="100" fill="#242432"/><circle cx="30" cy="40" r="11" fill="#ff8a1f"/><path d="M10 92c2-18 12-26 20-26s18 8 20 26z" fill="#ff8a1f"/><path d="M14 22h-4v-4M46 22h4v-4M14 60h-4v4M46 60h4v4" stroke="#fff" stroke-width="2" fill="none"/>`);
}
function svgBlur() {
  return phone(`<rect x="0" y="0" width="60" height="100" fill="#3b2a4a"/><circle cx="18" cy="24" r="14" fill="#5b3a6e" opacity=".8"/><circle cx="44" cy="78" r="16" fill="#5b3a6e" opacity=".8"/><rect x="4" y="36" width="52" height="29" fill="#ff8a1f"/><circle cx="30" cy="47" r="5" fill="#fff"/><path d="M20 65c2-7 6-10 10-10s8 3 10 10z" fill="#fff"/>`);
}
function svgSplit() {
  return phone(`<rect x="0" y="0" width="60" height="58" fill="#2d5a87"/><path d="M22 26h16a6 6 0 0 1 0 12H22a6 6 0 0 1 0-12z" fill="#fff"/><circle cx="25" cy="32" r="1.8" fill="#2d5a87"/><circle cx="35" cy="32" r="1.8" fill="#2d5a87"/><rect x="0" y="58" width="60" height="42" fill="#ff8a1f"/><circle cx="30" cy="74" r="7" fill="#fff"/><path d="M18 100c2-10 7-14 12-14s10 4 12 14z" fill="#fff"/><rect x="0" y="57" width="60" height="2" fill="#0a0a0f"/>`);
}
function svgCenter() {
  return phone(`<rect x="0" y="0" width="60" height="100" fill="#242432"/><rect x="14" y="4" width="32" height="92" fill="#ff8a1f" opacity=".3"/><circle cx="30" cy="44" r="9" fill="#ff8a1f"/><path d="M14 92c2-16 9-24 16-24s14 8 16 24z" fill="#ff8a1f"/><path d="M30 8v8M30 84v8" stroke="#fff" stroke-width="2" stroke-dasharray="2 2"/>`);
}

boot();

/* Pépite — interface. Accueil -> import -> attente -> réglages -> découpe -> clips. Aucune bibliothèque. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const icon = (n, cls = "") => `<svg class="i ${cls}"><use href="#i-${n}"/></svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* navigation privée */ } },
};
const LOGO = `<img class="mark" src="/static/logo.svg" alt="">`;
const WORDMARK = `<img src="/static/logo.svg" alt="" width="24" height="24"><span class="wordmark">pépite</span>`;

const S = {
  info: null, projets: [], jid: null, job: null, n: null, upload: null,
  view: "", flowKey: "", homeKey: "", rightKey: "", centerKey: "", clipsKey: "", topKey: "",
  live: false, raf: 0, dragging: false, editingWord: -1, form: null,
};

/* ------------------------------------------------------------------ outils */
function tc(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
function tcf(sec) { sec = Math.max(0, sec || 0); const m = Math.floor(sec / 60), s = sec - m * 60; return `${m}:${s.toFixed(1).padStart(4, "0").replace(".", ",")}`; }
function size(b) { return b > 1e9 ? `${(b / 1e9).toFixed(1).replace(".", ",")} Go` : `${Math.max(1, Math.round(b / 1e6))} Mo`; }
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
  try { res = await fetch(url, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined }); }
  catch { throw new Error("Pépite ne répond plus. Vérifie que la fenêtre noire de Pépite est toujours ouverte sur le PC, puis recharge la page."); }
  let data = null;
  try { data = await res.json(); } catch { /* vide */ }
  if (!res.ok) throw new Error((data && data.detail) || `Erreur ${res.status}`);
  return data;
}
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const clip = () => (S.job && S.job.clips || []).find((c) => c.n === S.n) || null;
const isActive = (j) => j && (j.etat === "attente" || j.etat === "en_cours");
const cutting = () => S.job && S.job.export && S.job.export.etat === "en_cours";

/* ------------------------------------------------------------------ démarrage et navigation */
async function boot() {
  try { S.info = await api("GET", "/api/info"); } catch (e) { toast(e.message, "err"); setTimeout(boot, 3000); return; }
  bindGlobal();
  window.addEventListener("hashchange", route);
  await route();
  setInterval(refresh, 1500);
}

async function route() {
  const h = location.hash;
  const m = h.match(/^#projet-(.+)$/);
  S.jid = m ? m[1] : null;
  if (!m) { S.job = null; S.n = null; }
  S.flowKey = S.centerKey = S.rightKey = S.clipsKey = "";
  S.topKey = null;
  await refresh();
  if (!m && /^#(importer|mes-videos)$/.test(h)) setTimeout(() => { const el = $(h); if (el) el.scrollIntoView({ behavior: "smooth" }); }, 60);
}

async function refresh() {
  try {
    const r = await api("GET", "/api/projets");
    S.projets = r.projets;
    if (S.jid) {
      const j = await api("GET", `/api/projets/${S.jid}`);
      if (j.id === S.jid) S.job = j;
      if (S.job.clips.length && !clip()) S.n = S.job.clips[0].n;
    }
    render();
    refresh.failed = false;
  } catch (e) {
    if (S.jid && /n'existe plus/.test(e.message)) { location.hash = "#accueil"; return; }
    if (!refresh.failed) toast(e.message, "err");
    refresh.failed = true;
  }
}

function show(view) {
  if (S.view === view) return;
  S.view = view;
  $("#vHome").classList.toggle("hidden", view !== "home");
  $("#vFlow").classList.toggle("hidden", view !== "flow");
  $("#app").classList.toggle("hidden", view !== "editor");
  document.body.classList.toggle("editor", view === "editor" && innerWidth > 860);
  if (view !== "editor") cancelAnimationFrame(S.raf);
  if (view !== "home") { clearInterval(S.phoneTimer); S.phoneTimer = 0; }
  window.scrollTo(0, 0);
}

function render() {
  if (S.upload && !S.jid) { show("flow"); renderUploadWait(); return; }
  if (!S.jid || !S.job) { show("home"); renderHome(); return; }
  const j = S.job;
  if (j.etat === "termine" && j.clips.length) { show("editor"); renderTop(); renderClips(); renderCenter(); renderRight(); return; }
  show("flow"); renderFlow();
}

/* ------------------------------------------------------------------ 1. accueil */
const SPEAKER = (id, key, fill) => `<svg viewBox="0 0 200 230" preserveAspectRatio="xMidYMax meet"><defs>
  <linearGradient id="bd${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2b231b"/><stop offset="1" stop-color="#090705"/></linearGradient>
  <linearGradient id="rm${id}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="${key}"/><stop offset=".32" stop-color="${key}" stop-opacity="0"/><stop offset=".7" stop-color="${fill}" stop-opacity="0"/><stop offset="1" stop-color="${fill}"/></linearGradient></defs>
  <path d="M8 230c6-62 46-96 92-96s86 34 92 96z" fill="url(#bd${id})" stroke="url(#rm${id})" stroke-width="3"/>
  <path d="M84 112h32v28H84z" fill="#100c09"/>
  <ellipse cx="100" cy="78" rx="40" ry="47" fill="url(#bd${id})" stroke="url(#rm${id})" stroke-width="3"/></svg>`;
const PHONES = [
  { cls: "p1", score: 87, bg: "radial-gradient(120% 70% at 20% 10%, #2E4B48 0%, #142321 45%, #0C1312 100%)", rim: ["#A6E3D8", "#3E6A64"], cap: "box",
    lines: [["L'erreur", "que", "tout"], ["le", "monde", "fait"], ["avec", "son", "salaire"]], handle: "@toncompte", desc: "L'erreur que tout le monde fait…" },
  { cls: "p2", score: 94, bg: "radial-gradient(110% 65% at 70% 12%, #7A5323 0%, #33220F 48%, #150E07 100%)", rim: ["#8C6A3A", "#FFD27A"], cap: "",
    lines: [["Le", "secret,", "c'est", "de"], ["commencer", "petit"], ["et", "de", "tenir", "bon"]], handle: "@toncompte", desc: "Le vrai secret pour économiser", hook: "Le vrai secret pour économiser" },
  { cls: "p3", score: 81, bg: "radial-gradient(120% 70% at 30% 8%, #5B2B21 0%, #2A130E 50%, #120907 100%)", rim: ["#FFB394", "#6E3427"], cap: "up",
    lines: [["Personne", "ne"], ["te", "dit", "ça"], ["mais", "écoute"]], handle: "@toncompte", desc: "Personne ne te dit ça" },
];

function phonesHtml() {
  return PHONES.map((p, i) => `<div class="mphone ${p.cls}"><div class="scr">
      <div class="scene" style="background:${p.bg}">${SPEAKER(i, p.rim[0], p.rim[1])}</div>
      <span class="bar" style="animation-delay:-${i * 2.7}s"></span><span class="notch"></span>
      ${p.hook ? `<div class="hook"><span>${p.hook}</span></div>` : ""}
      <div class="cap ${p.cap}" data-phone="${i}"></div>
      <div class="side"><i></i><i></i><i></i></div>
      <div class="handle">${p.handle}<span>${p.desc}</span></div>
    </div><span class="score-chip"><img src="/static/logo.svg" alt="">${p.score}</span></div>`).join("");
}

function animatePhones() {
  clearInterval(S.phoneTimer);
  const state = PHONES.map(() => ({ g: 0, w: 0 }));
  const step = () => {
    if (S.view !== "home") return;
    PHONES.forEach((p, i) => {
      const el = document.querySelector(`.cap[data-phone="${i}"]`);
      if (!el) return;
      const st = state[i], words = p.lines[st.g];
      el.innerHTML = words.map((w, k) => `<span class="${k === st.w ? "on" : ""}">${esc(w)}</span>`).join(" ");
      el.style.transform = "";
      const r = el.clientWidth / Math.max(1, el.scrollWidth);
      if (r < 1) { el.style.transformOrigin = "50% 100%"; el.style.transform = `scale(${r})`; }
      st.w++;
      if (st.w >= words.length) { st.w = 0; st.g = (st.g + 1) % p.lines.length; }
    });
  };
  step();
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) S.phoneTimer = setInterval(step, 420);
}

function waveHtml() {
  let x = 7, out = "";
  for (let i = 0; i < 64; i++) {
    x = (x * 9301 + 49297) % 233280;
    const r = x / 233280;
    const hot = (i >= 9 && i <= 15) || (i >= 30 && i <= 35) || (i >= 48 && i <= 55);
    const h = Math.round((hot ? 55 : 18) + r * (hot ? 45 : 38));
    out += `<i class="${hot ? "hot" : ""}" style="height:${h}%"></i>`;
  }
  return out;
}

function renderHome() {
  const home = $("#vHome");
  if (!S.homeKey) {
    const a = S.info.reglages.analyse;
    home.className = "view home";
    home.innerHTML = `
      <header class="home-top" id="homeTop"><div class="in">
        <a class="brand" href="#accueil"><img src="/static/logo.svg" alt="" width="28" height="28"><span class="wordmark">pépite</span></a>
        <span class="spacer"></span>
        <a class="navlink hide-sm" href="#importer">Importer</a>
        <a class="navlink hide-sm hidden" href="#mes-videos" id="navVideos">Mes vidéos</a>
        ${S.info.sur_pc && S.info.urls.telephone ? `<button class="btn" id="phoneBtn" type="button">${icon("phone")}<span class="hide-sm">Sur mon téléphone</span></button>` : ""}
      </div></header>

      <section class="hero">
        <div class="hero-copy">
          <span class="eyebrow"><i></i>Gratuit · sur ton PC · sans abonnement</span>
          <h1>Trouve les <em>pépites</em> de tes vidéos.</h1>
          <p class="lead">Donne une vidéo longue : Pépite repère les meilleurs moments, les met en vertical et ajoute des sous-titres animés. Tes clips sont prêts pour TikTok, Reels et Shorts.</p>
          <div class="cta-row">
            <a class="btn btn-primary btn-lg" href="#importer" id="goImport">${icon("upload")}Importer une vidéo</a>
            <a class="btn btn-lg" href="#importer" data-focus="link">${icon("link")}Coller un lien YouTube</a>
          </div>
          <a class="idea-link" href="#importer" data-goto="idee">ou crée une vidéo à partir d'une idée ${icon("arrow-down")}</a>
          <ul class="proof"><li><b>10</b>clips par vidéo</li><li><b>5</b>styles de sous-titres</li><li><b>0 €</b>par mois</li></ul>
        </div>
        <div class="stage3" aria-hidden="true">${phonesHtml()}</div>
      </section>

      <div class="band" id="importer"><section class="section">
        <div class="section-head"><span class="kicker">Étape 1</span><h2 id="importTitle">Importe ta vidéo</h2>
          <p id="importLead">Un fichier de ton ${S.info.sur_pc ? "PC" : "téléphone"} ou un lien. Ensuite, tu choisis le format et les sous-titres pendant que Pépite écoute la vidéo.</p></div>
        <div class="tabs2" role="tablist" aria-label="Type de création">
          <button type="button" role="tab" data-tab="video" aria-selected="true" class="on">${icon("scissors")}Clips d'une vidéo</button>
          <button type="button" role="tab" data-tab="idee" aria-selected="false">${icon("captions")}Vidéo d'une idée</button>
        </div>
        ${ideaHtml()}
        <div class="importer" id="tabVideo">
          <div>
            <h3>Depuis ${S.info.sur_pc ? "ton PC" : "ton téléphone"}</h3>
            <div class="drop" id="dropBox" role="button" tabindex="0" aria-label="Choisir une vidéo">
              <div style="display:grid;gap:10px;justify-items:center"><span class="up">${icon("upload")}</span><b>${S.info.sur_pc ? "Glisse ta vidéo ici" : "Choisis une vidéo"}</b>
                <span class="hint">MP4, MOV, MKV ou WEBM · même très longue</span>
                <button class="btn btn-primary" id="pickBtn" type="button">Choisir une vidéo</button></div>
            </div>
          </div>
          <div>
            <h3>Depuis un lien</h3>
            <div class="linkbox"><input type="text" id="linkIn" placeholder="https://youtube.com/watch?v=…" autocomplete="off" autocapitalize="off" spellcheck="false" inputmode="url" aria-label="Lien de la vidéo"><button class="btn btn-primary" id="linkGo" type="button">Importer</button></div>
            <div class="sites"><span>YouTube</span><span>TikTok</span><span>Twitch</span><span>Kick</span><span>X</span></div>
            <div id="linkCard" class="hidden"></div>
            <details class="adv"><summary>Transcription : ${a.modele === "medium" ? "précise" : "rapide"}, langue ${a.langue === "fr" ? "français" : "automatique"} ${icon("chev")}</summary>
              <div class="form-grid">
                <label class="field"><span>Modèle</span><select data-a="modele"><option value="small" ${a.modele === "small" ? "selected" : ""}>Rapide (small)</option><option value="medium" ${a.modele === "medium" ? "selected" : ""}>Précis (medium)</option></select></label>
                <label class="field"><span>Langue</span><select data-a="langue"><option value="auto" ${a.langue === "auto" ? "selected" : ""}>Automatique</option><option value="fr" ${a.langue === "fr" ? "selected" : ""}>Français</option></select></label>
              </div></details>
          </div>
          ${quickHtml()}
        </div>
      </section></div>

      <section class="section hidden" id="mes-videos"></section>

      <section class="section">
        <div class="section-head"><span class="kicker">Comment ça marche</span><h2>De la vidéo longue aux clips, en quatre étapes</h2></div>
        <ol class="howline" style="padding:0;margin:0">
          <li><b>Importe</b><span>Un fichier ou un lien YouTube, TikTok, Twitch.</span></li>
          <li><b>Règle</b><span>Format, style des sous-titres, nombre de clips. Pendant ce temps, Pépite écoute.</span></li>
          <li><b>Pépite coupe</b><span>Il trouve les meilleurs moments et monte chaque clip tout seul.</span></li>
          <li><b>Publie</b><span>Regarde, retouche si tu veux, enregistre et poste.</span></li>
        </ol>
      </section>

      <section class="section">
        <div class="rows">
          <div class="frow">
            <div><h3>Il trouve les moments qui accrochent</h3>
              <p>Pépite écoute toute la vidéo et note chaque passage sur 100 : énergie, phrase d'accroche, mots forts, rythme, rires.</p>
              <ul><li>Chaque clip commence et finit sur une phrase complète</li><li>Pour un lien YouTube, les passages les plus revus comptent aussi</li></ul></div>
            <div class="fvis" aria-hidden="true"><div class="wavebox">${waveHtml()}</div>
              <div class="marks"><span><b>94</b> 2:31 → 3:12</span><span><b>87</b> 7:58 → 8:40</span><span><b>81</b> 12:05 → 12:44</span></div></div>
          </div>
          <div class="frow">
            <div><h3>Des sous-titres qui donnent envie de rester</h3>
              <p>Cinq styles animés, mot par mot, avec ta police et tes couleurs. Toujours lisibles et jamais cachés par les boutons de TikTok.</p>
              <ul><li>Titre d'accroche en haut pendant 3 secondes</li><li>Un mot mal compris se corrige en un clic</li></ul></div>
            <div class="fvis capstack" aria-hidden="true">
              <div style="font:800 22px Montserrat,sans-serif;-webkit-text-stroke:3px #000;paint-order:stroke fill">Le <span style="color:var(--accent)">secret</span> c'est</div>
              <div style="font:800 22px Inter,sans-serif">Le <span style="background:var(--accent);color:#1a1406;border-radius:4px;padding:0 5px">secret</span> c'est</div>
              <div style="font:900 22px Montserrat,sans-serif;text-transform:uppercase;-webkit-text-stroke:4px #000;paint-order:stroke fill;text-shadow:3px 3px 0 #000">Personne <span style="color:var(--accent)">ne</span> sait</div>
              <div style="font:700 18px Inter,sans-serif;text-shadow:0 1px 3px #000">Le secret, c'est de commencer petit.</div>
            </div>
          </div>
          <div class="frow">
            <div><h3>Toujours bien cadré en vertical</h3>
              <p>Le cadre suit la personne qui parle. Ou choisis le split-screen avec un gameplay en bas, ou la vidéo entière sur un fond flou.</p>
              <ul><li>Coupe automatique des blancs et des hésitations</li><li>Musique de fond qui baisse quand on parle</li></ul></div>
            <div class="fvis" aria-hidden="true"><div class="cropdemo"><span class="lbl">16:9 → 9:16</span>
              <span class="who" style="left:12%">${SPEAKER("c1", "#A6E3D8", "#3E6A64")}</span>
              <span class="who" style="left:66%">${SPEAKER("c2", "#8C6A3A", "#FFD27A")}</span><span class="win"></span></div></div>
          </div>
        </div>
      </section>

      <section class="section cta-final">
        <h2>Ta prochaine vidéo cache sûrement une pépite.</h2>
        <a class="btn btn-primary btn-lg" href="#importer">${icon("upload")}Importer une vidéo</a>
      </section>
      <footer class="home-foot"><a class="brand" href="#accueil"><img src="/static/logo.svg" alt="" width="20" height="20"><span class="wordmark">pépite</span></a>
        <span>Version ${esc(S.info.version)} · tout tourne sur ton PC, gratuitement</span></footer>`;
    S.homeKey = "x";
    bindHome();
  }
  if (!S.phoneTimer || S.phonesFor !== S.view) { S.phonesFor = S.view; animatePhones(); }
  const list = S.projets.slice().reverse();
  const html = list.length ? `<div class="section-head"><span class="kicker">Tes vidéos</span><h2>Mes vidéos</h2></div><div class="videos">${list.map((p) => {
    let meta, pill;
    if (p.etat === "en_cours" || p.etat === "attente") { meta = esc(p.message || "En attente"); pill = `<span class="pill">${icon("loader", "spin")}En cours</span>`; }
    else if (p.etat === "erreur") { meta = "Ouvre-la pour voir la solution"; pill = `<span class="pill err">Erreur</span>`; }
    else if (p.etat === "annule") { meta = "Annulée"; pill = `<span class="pill">Annulée</span>`; }
    else {
      const cut = p.export && p.export.etat === "en_cours";
      meta = `${tc(p.duree)} · ${p.nb_clips} clip${p.nb_clips > 1 ? "s" : ""}`;
      pill = cut ? `<span class="pill">${icon("loader", "spin")}Découpe ${Math.round((p.export.progression || 0) * 100)} %</span>` : `<span class="pill ok">${icon("check")}Prête</span>`;
    }
    const bar = isActive(p) ? `<div class="bar"><i style="width:${Math.round(p.progression * 100)}%"></i></div>` : "";
    return `<a class="vrow" href="#projet-${p.id}"><img src="/api/projets/${p.id}/fichier/miniature.jpg" alt="" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'ph'}))">
      <div style="min-width:0"><div class="t">${esc(p.nom || p.titre)}</div><div class="m">${meta}</div>${bar}</div>
      <span style="display:flex;gap:8px;align-items:center">${pill}<button class="btn btn-ghost btn-sm btn-icon" data-rm="${p.id}" type="button" aria-label="Retirer de la liste" title="Retirer de la liste">${icon("x")}</button></span></a>`;
  }).join("")}</div>` : "";
  if (html !== S.homeListKey) {
    S.homeListKey = html;
    const box = $("#mes-videos");
    box.innerHTML = html;
    box.classList.toggle("hidden", !html);
    $("#navVideos").classList.toggle("hidden", !html);
    $$("[data-rm]", box).forEach((b) => b.onclick = (e) => { e.preventDefault(); removeVideo(b.dataset.rm); });
  }
}

/* « Vidéo d'une idée » : tu écris une idée ou ton texte, Pépite fait la voix off, le fond, les sous-titres */
const IDEA_FONDS = [["anime", "Fonds animés"], ["stock", "Vidéos d'illustration"]];
function ideaHtml() {
  const c = S.info.reglages.clip;
  const st = (() => { try { return JSON.parse(store.get("pepite_idee") || "{}"); } catch { return {}; } })();
  const voix = st.voix || "henri", duree = st.duree || 45, fond = st.fond || "anime";
  const opt = (v, label, cur) => `<option value="${v}" ${String(cur) === String(v) ? "selected" : ""}>${label}</option>`;
  return `<div class="ideabox hidden" id="tabIdee">
    <div class="in">
      <textarea id="ideaText" placeholder="Décris ton idée, par exemple : 3 erreurs d'argent à éviter à 20 ans.&#10;Ou colle directement le texte de ta voix off." aria-label="Ton idée ou ton texte">${esc(store.get("pepite_idee_texte") || "")}</textarea>
      <div class="idea-meta"><span><b id="ideaCount">0</b> mot</span><span class="grow" id="ideaHint"></span>
        <button type="button" class="keybtn" data-key="gemini"><span class="ok ${S.info.cles.gemini ? "on" : ""}"></span>Clé Gemini</button>
        <button type="button" class="keybtn" data-key="pexels"><span class="ok ${S.info.cles.pexels ? "on" : ""}"></span>Clé Pexels</button></div>
    </div>
    <footer class="quick" role="group" aria-label="Réglages de la vidéo">
      <label class="chip" title="Voix off">${icon("mic")}<select data-i="voix" aria-label="Voix off">${S.info.voix.map((v) => opt(v.id, `Voix : ${v.nom} (${v.type})`, voix)).join("")}</select></label>
      <label class="chip" title="Durée">${icon("clock")}<select data-i="duree" aria-label="Durée">${[30, 45, 60].map((d) => opt(d, `Environ ${d} s`, duree)).join("")}</select></label>
      <label class="chip" title="Fond">${icon("film")}<select data-i="fond" aria-label="Fond">${IDEA_FONDS.map(([v, l]) => opt(v, l, fond)).join("")}</select></label>
      <label class="chip" title="Style des sous-titres">${icon("captions")}<select data-q="style" aria-label="Style des sous-titres">${S.info.styles.map((s) => opt(s.id, `Sous-titres ${s.nom}`, c.style)).join("")}</select></label>
    </footer>
    <div class="idea-go"><button class="btn btn-primary btn-lg" id="ideaGo" type="button">${icon("scissors")}Générer la vidéo</button></div>
  </div>`;
}

function ideaState() {
  const get = (k) => { const el = document.querySelector(`[data-i="${k}"]`); return el ? el.value : ""; };
  return { voix: get("voix"), duree: +get("duree") || 45, fond: get("fond") || "anime" };
}

function updateIdeaHint() {
  const t = ($("#ideaText") || {}).value || "";
  const n = t.trim() ? t.trim().split(/\s+/).length : 0;
  $("#ideaCount").textContent = n;
  $("#ideaCount").nextSibling.textContent = n > 1 ? " mots" : " mot";
  let hint;
  if (!n) hint = "Une idée courte (avec la clé Gemini) ou ton texte complet de 40 mots ou plus.";
  else if (n < 40 && !S.info.cles.gemini) hint = "Texte court : écris au moins 40 mots, ou ajoute ta clé Gemini gratuite pour qu'une simple idée suffise.";
  else if (n < 40) hint = "Gemini va écrire le texte de la voix off à partir de ton idée.";
  else hint = `Ton texte sera lu tel quel, environ ${Math.round(n / 2.6)} secondes.`;
  $("#ideaHint").textContent = hint;
}

function setTab(tab) {
  $$("[data-tab]").forEach((b) => { const on = b.dataset.tab === tab; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
  $("#tabVideo").classList.toggle("hidden", tab !== "video");
  $("#tabIdee").classList.toggle("hidden", tab !== "idee");
  $("#importTitle").textContent = tab === "idee" ? "Crée une vidéo à partir d'une idée" : "Importe ta vidéo";
  $("#importLead").textContent = tab === "idee"
    ? "Écris ton idée ou colle ton texte : Pépite fait la voix off, le fond animé, les transitions, les sous-titres et la musique."
    : `Un fichier de ton ${S.info.sur_pc ? "PC" : "téléphone"} ou un lien. Ensuite, tu choisis le format et les sous-titres pendant que Pépite écoute la vidéo.`;
  store.set("pepite_onglet", tab);
}

function bindIdea() {
  $$("[data-tab]").forEach((b) => b.onclick = () => setTab(b.dataset.tab));
  $$("[data-goto=idee]").forEach((a) => a.addEventListener("click", () => { setTab("idee"); setTimeout(() => $("#ideaText").focus({ preventScroll: true }), 450); }));
  if (store.get("pepite_onglet") === "idee") setTab("idee");
  const ta = $("#ideaText");
  ta.oninput = () => { store.set("pepite_idee_texte", ta.value); updateIdeaHint(); };
  updateIdeaHint();
  $$("[data-i]").forEach((el) => el.onchange = () => {
    store.set("pepite_idee", JSON.stringify(ideaState()));
    if (el.dataset.i === "fond" && el.value === "stock" && !S.info.cles.pexels) showKey("pexels");
  });
  $$("[data-key]").forEach((b) => b.onclick = () => showKey(b.dataset.key));
  $("#ideaGo").onclick = async () => {
    const btn = $("#ideaGo");
    btn.disabled = true;
    try {
      const r = await api("POST", "/api/idees", { texte: ta.value, ...ideaState(), options: { style: S.info.reglages.clip.style }, credit: S.info.reglages.credit });
      store.set("pepite_idee_texte", "");
      ta.value = "";
      location.hash = `#projet-${r.projet.id}`;
    } catch (e) { toast(e.message, "err"); }
    btn.disabled = false;
  };
}

const KEYS = {
  gemini: {
    titre: "Clé Gemini gratuite", but: "Elle permet d'écrire le texte de la vidéo à partir d'une simple idée.",
    etapes: [`Ouvre <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener">aistudio.google.com/apikey</a> et connecte-toi avec ton compte Google.`,
      "Clique sur « Create API key » (Créer une clé), puis copie la clé.", "Colle-la ici et clique sur Enregistrer. Elle reste sur ton PC."],
  },
  pexels: {
    titre: "Clé Pexels gratuite", but: "Elle permet d'illustrer chaque phrase avec une vraie vidéo libre de droits.",
    etapes: [`Ouvre <a href="https://www.pexels.com/api/" target="_blank" rel="noopener">pexels.com/api</a> et crée un compte gratuit.`,
      "Demande ta clé (« Your API Key »), puis copie-la.", "Colle-la ici et clique sur Enregistrer. Elle reste sur ton PC."],
  },
};
function showKey(kind) {
  const k = KEYS[kind], m = $("#modal");
  m.innerHTML = `<div class="box left"><h2>${k.titre}</h2><p>${k.but}</p><ol>${k.etapes.map((e) => `<li>${e}</li>`).join("")}</ol>
    <input type="password" id="keyIn" placeholder="${S.info.cles[kind] ? "Une clé est déjà enregistrée : colle une nouvelle clé pour la changer" : "Colle ta clé ici"}" autocomplete="off" aria-label="${k.titre}">
    <div class="row-btns">${S.info.cles[kind] ? `<button class="btn btn-danger" type="button" id="keyDel">Retirer la clé</button>` : ""}
      <button class="btn" type="button" id="keyClose">Fermer</button><button class="btn btn-primary" type="button" id="keySave">Enregistrer</button></div></div>`;
  m.classList.remove("hidden");
  const close = () => m.classList.add("hidden");
  $("#keyClose").onclick = close;
  m.onclick = (e) => { if (e.target === m) close(); };
  const send = async (cle) => {
    const b = $("#keySave"); b.disabled = true; b.textContent = cle ? "Vérification…" : "…";
    try {
      const r = await api("POST", `/api/cles/${kind}`, { cle });
      S.info.cles[kind] = !!cle;
      toast(r.message);
      $$(`[data-key="${kind}"] .ok`).forEach((o) => o.classList.toggle("on", !!cle));
      updateIdeaHint();
      close();
    } catch (e) { toast(e.message, "err"); b.disabled = false; b.textContent = "Enregistrer"; }
  };
  $("#keySave").onclick = () => { const v = $("#keyIn").value.trim(); if (!v) { toast("Colle d'abord ta clé.", "err"); return; } send(v); };
  const del = $("#keyDel"); if (del) del.onclick = () => send("");
  setTimeout(() => $("#keyIn").focus(), 50);
}

/* pastilles de réglages rapides (sous l'import) : format, durée, style des sous-titres */
const DUREES = [[15, 30, "Courts · 15 à 30 s"], [25, 60, "Moyens · 25 à 60 s"], [45, 90, "Longs · 45 à 90 s"]];
function quickHtml() {
  const c = S.info.reglages.clip, a = S.info.reglages.analyse;
  const opt = (v, label, cur) => `<option value="${v}" ${String(cur) === String(v) ? "selected" : ""}>${label}</option>`;
  const dur = `${a.duree_min}-${a.duree_max}`;
  const known = DUREES.some(([x, y]) => `${x}-${y}` === dur);
  return `<footer class="quick" role="group" aria-label="Réglages rapides">
    <span class="quick-lbl">Tes clips</span>
    <label class="chip" title="Format">${icon("phone")}<select data-q="format" aria-label="Format des clips">
      ${opt("visage", "Plein écran", c.format)}${opt("split", "Split-screen", c.format)}${opt("flou", "Fond flou", c.format)}</select></label>
    <label class="chip" title="Durée des clips">${icon("clock")}<select data-q="duree" aria-label="Durée des clips">
      ${DUREES.map(([x, y, l]) => opt(`${x}-${y}`, l, dur)).join("")}${known ? "" : opt(dur, `${a.duree_min} à ${a.duree_max} s`, dur)}</select></label>
    <label class="chip" title="Style des sous-titres">${icon("captions")}<select data-q="style" aria-label="Style des sous-titres">
      ${S.info.styles.map((s) => opt(s.id, `Sous-titres ${s.nom}`, c.style)).join("")}</select></label>
    <span class="quick-note">Tu pourras tout ajuster juste après l'import.</span>
  </footer>`;
}
function bindQuick() {
  $$("[data-q]").forEach((el) => el.onchange = async () => {
    const k = el.dataset.q;
    let body;
    if (k === "duree") { const [x, y] = el.value.split("-").map(Number); body = { analyse: { duree_min: x, duree_max: y } }; }
    else body = { clip: { [k]: el.value } };
    try {
      const s = await api("PUT", "/api/reglages", body);
      S.info.reglages.clip = s.clip; S.info.reglages.analyse = s.analyse;
    } catch (e) { toast(e.message, "err"); }
  });
}

function bindHome() {
  bindQuick();
  bindIdea();
  $("#pickBtn").onclick = (e) => { e.stopPropagation(); addVideo(); };
  const box = $("#dropBox");
  box.onclick = () => addVideo();
  box.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); addVideo(); } };
  box.ondragover = (e) => { e.preventDefault(); box.classList.add("over"); };
  box.ondragleave = () => box.classList.remove("over");
  const pb = $("#phoneBtn"); if (pb) pb.onclick = showPhone;
  $$("[data-focus=link]").forEach((a) => a.addEventListener("click", () => setTimeout(() => $("#linkIn").focus({ preventScroll: true }), 450)));
  const top = $("#homeTop");
  window.addEventListener("scroll", () => top.classList.toggle("scrolled", scrollY > 8), { passive: true });
  const li = $("#linkIn");
  const preview = debounce(async () => {
    const v = li.value.trim(), card = $("#linkCard");
    if (!/^https?:\/\/\S+\.\S+/.test(v)) { card.classList.add("hidden"); return; }
    card.classList.remove("hidden");
    card.innerHTML = `<div class="link-card"><div class="sk" style="width:112px;height:63px"></div><div><div class="sk l" style="width:70%;height:10px"></div></div></div>`;
    try {
      const r = await api("GET", "/api/lien?url=" + encodeURIComponent(v));
      if (li.value.trim() !== v) return;
      card.innerHTML = `<div class="link-card">${r.miniature ? `<img src="${esc(r.miniature)}" alt="" referrerpolicy="no-referrer">` : `<div class="ph"></div>`}<div style="min-width:0"><b>${esc(r.titre)}</b><span class="muted num">${r.duree ? tc(r.duree) : ""}${r.auteur ? ` · ${esc(r.auteur)}` : ""}</span></div></div>`;
    } catch (e) { card.innerHTML = `<div class="notice err">${icon("alert")}<div>${esc(e.message)}</div></div>`; }
  }, 500);
  li.oninput = preview;
  li.onkeydown = (e) => { if (e.key === "Enter") importLink(); };
  $("#linkGo").onclick = importLink;
  $$("[data-a]", $("#importer")).forEach((el) => el.onchange = async () => {
    S.info.reglages.analyse[el.dataset.a] = el.value;
    try { const s = await api("PUT", "/api/reglages", { analyse: { [el.dataset.a]: el.value } }); S.info.reglages.analyse = s.analyse; } catch (e) { toast(e.message, "err"); }
  });
}

async function importLink() {
  const v = $("#linkIn").value.trim();
  if (!v) { toast("Colle d'abord le lien de la vidéo.", "err"); $("#linkIn").focus(); return; }
  try {
    const r = await api("POST", "/api/projets", { lien: v, credit: S.info.reglages.credit, analyse: S.info.reglages.analyse });
    $("#linkIn").value = "";
    location.hash = `#projet-${r.projet.id}`;
  } catch (e) { toast(e.message, "err"); }
}

async function removeVideo(id) {
  const p = S.projets.find((x) => x.id === id);
  if (!confirm(`Retirer « ${p ? p.nom || p.titre : "cette vidéo"} » de la liste ?\nTa vidéo d'origine et tes clips déjà créés ne sont pas supprimés.`)) return;
  try { await api("DELETE", `/api/projets/${id}`); S.homeListKey = ""; refresh(); } catch (e) { toast(e.message, "err"); }
}

function showPhone() {
  const m = $("#modal");
  m.innerHTML = `<div class="box"><h2>Ouvrir Pépite sur ton téléphone</h2>
    <img src="/api/qr.svg?${Date.now()}" alt="QR code">
    <p>Ton téléphone doit être sur le même Wi-Fi que ce PC. Scanne le code avec l'appareil photo.</p>
    <code>${esc(S.info.urls.telephone)}</code>
    <button class="btn" type="button" id="closeModal">Fermer</button></div>`;
  m.classList.remove("hidden");
  const close = () => m.classList.add("hidden");
  $("#closeModal").onclick = close;
  m.onclick = (e) => { if (e.target === m) close(); };
}

/* ------------------------------------------------------------------ ajout d'une vidéo */
async function addVideo() {
  if (S.info.dialogue) {
    try {
      const r = await api("POST", "/api/choisir", { credit: S.info.reglages.credit, analyse: S.info.reglages.analyse });
      (r.erreurs || []).forEach((m) => toast(m, "err"));
      if (r.projets.length) location.hash = `#projet-${r.projets[0].id}`;
      return;
    } catch (e) { toast(e.message, "err"); return; }
  }
  $("#fileInput").click();
}

function uploadFile(file) {
  if (!/\.(mp4|mov|mkv|webm|m4v|avi)$/i.test(file.name)) { toast("Ce fichier n'est pas une vidéo prise en charge. Choisis un MP4, MOV, MKV ou WEBM.", "err"); return; }
  if (S.upload) { toast("Une vidéo est déjà en cours d'envoi. Attends la fin.", "err"); return; }
  S.upload = { name: file.name, p: 0, loaded: 0, total: file.size, t0: Date.now() };
  location.hash = "#envoi";
  render();
  const q = new URLSearchParams({ nom: file.name, credit: S.info.reglages.credit || "", analyse: JSON.stringify(S.info.reglages.analyse) });
  const xhr = new XMLHttpRequest();
  xhr.open("PUT", "/api/envoi?" + q);
  xhr.upload.onprogress = (e) => { if (e.lengthComputable) { Object.assign(S.upload, { p: e.loaded / e.total, loaded: e.loaded, total: e.total }); renderUploadWait(); } };
  xhr.onload = () => {
    let d = null; try { d = JSON.parse(xhr.responseText); } catch { /* */ }
    S.upload = null;
    if (xhr.status >= 200 && xhr.status < 300) location.hash = `#projet-${d.projet.id}`;
    else { toast((d && d.detail) || "L'envoi a échoué. Réessaie.", "err"); location.hash = "#importer"; }
  };
  xhr.onerror = () => { S.upload = null; toast("L'envoi a été coupé. Vérifie le Wi-Fi et que la fenêtre de Pépite est ouverte sur le PC.", "err"); location.hash = "#importer"; };
  xhr.send(file);
}

/* ------------------------------------------------------------------ 2. attente, réglages, découpe */
function flowTop(name) {
  return `<div class="flow-top"><div class="in"><a class="brand" href="#accueil" title="Accueil">${WORDMARK}</a><span class="name" style="padding-left:8px;border-left:1px solid var(--line)">${esc(name)}</span>
    ${S.jid ? `<button class="btn btn-sm" type="button" id="cancelFlow">${icon("x")}Annuler</button>` : ""}</div></div>`;
}
function waitHtml(title, sub, p, pct) {
  return `<div class="wait"><div class="in">${LOGO}<h1>${esc(title)}</h1><p id="wSub">${esc(sub)}</p>
    <div class="bar"><i id="wBar" style="width:${Math.round(p * 100)}%"></i></div><span class="pct" id="wPct">${pct}</span></div></div>`;
}

function renderUploadWait() {
  const u = S.upload;
  if (!u) return;
  const speed = u.loaded / Math.max(0.5, (Date.now() - u.t0) / 1000);
  const left = speed > 0 ? (u.total - u.loaded) / speed : 0;
  const pct = `${Math.round(u.p * 100)} %${u.loaded ? ` · ${size(u.loaded)} / ${size(u.total)}${u.p > 0.03 ? ` · encore ${tc(left)}` : ""}` : ""}`;
  if (S.flowKey !== "upload") {
    S.flowKey = "upload";
    $("#vFlow").innerHTML = flowTop(u.name) + waitHtml("Envoi de ta vidéo…", "Garde cette page ouverte pendant l'envoi.", u.p, pct);
  } else { $("#wBar").style.width = `${Math.round(u.p * 100)}%`; $("#wPct").textContent = pct; }
}

function received(j) {
  // la vidéo est là quand on connaît sa durée (téléchargement ou envoi terminé)
  return j.duree > 0 && j.etape !== "telechargement";
}

function renderFlow() {
  const j = S.job;
  const f = $("#vFlow");
  let key;
  if (j.etat === "erreur" || j.etat === "annule" || j.etat === "termine") key = `err-${j.id}-${j.etat}`;
  else if (j.source.type === "idee") key = `cut-${j.id}`;
  else if (!received(j)) key = `wait-${j.id}`;
  else if (!j.valide) key = `form-${j.id}`;
  else key = `cut-${j.id}`;
  const p = j.progression || 0;
  if (key !== S.flowKey) {
    S.flowKey = key;
    if (key.startsWith("err")) {
      f.innerHTML = flowTop(j.source.nom || j.titre) + `<div class="wait"><div class="in">${LOGO}<h1>${j.etat === "annule" ? "Annulé" : j.etat === "termine" ? "Aucun moment trouvé" : "Ça n'a pas marché"}</h1>
        ${j.etat === "termine" ? `<p>Pépite n'a pas trouvé assez de paroles dans cette vidéo pour faire des clips.</p>` : ""}
        ${j.erreur ? `<div class="notice err" style="text-align:left">${icon("alert")}<div>${esc(j.erreur)}</div></div>` : ""}
        <button class="btn btn-primary" id="retry" type="button">${icon("redo")}Réessayer</button><a class="btn" href="#accueil">Retour à l'accueil</a></div></div>`;
      $("#retry").onclick = () => api("POST", `/api/projets/${j.id}/relancer`, { analyse: j.analyse }).then(() => { S.flowKey = ""; refresh(); }).catch((e) => toast(e.message, "err"));
    } else if (key.startsWith("wait")) {
      const lien = j.source.type === "lien";
      f.innerHTML = flowTop(j.source.nom || j.titre) + waitHtml(lien ? "Téléchargement de ta vidéo…" : "Préparation de ta vidéo…", j.message || "Un instant…", j.etape === "telechargement" ? p / 0.2 : 0, "");
    } else if (key.startsWith("form")) {
      f.innerHTML = flowTop(j.source.nom || j.titre) + statusHtml(j) + formHtml(j);
      bindForm(j);
    } else {
      f.innerHTML = flowTop(j.source.nom || j.titre) + `<div class="wait"><div class="in">${LOGO}<h1>${j.source.type === "idee" ? "Pépite crée ta vidéo" : "Pépite coupe ta vidéo"}</h1><p>Tu peux fermer cette page : le travail continue sur le PC.</p>
        <div class="cut-steps" id="cutSteps"></div><div class="bar"><i id="wBar" style="width:0"></i></div><span class="pct" id="wPct"></span></div></div>`;
    }
    const cf = $("#cancelFlow");
    if (cf) cf.onclick = async () => { if (!confirm("Annuler le travail sur cette vidéo ?")) return; try { await api("POST", `/api/projets/${j.id}/annuler`); refresh(); } catch (e) { toast(e.message, "err"); } };
  }
  // mises à jour en direct
  if (key.startsWith("wait")) {
    const frac = j.etape === "telechargement" ? Math.min(1, p / 0.2) : 0;
    $("#wSub").textContent = j.message || "Un instant…";
    $("#wBar").style.width = `${Math.round(frac * 100)}%`;
    $("#wPct").textContent = j.etape === "telechargement" ? `${Math.round(frac * 100)} %` : "";
  } else if (key.startsWith("form")) {
    const st = $("#statusLine"); if (st) st.textContent = statusText(j);
    const sb = $("#statusBar"); if (sb) sb.style.width = `${Math.round(transcriptFrac(j) * 100)}%`;
  } else if (key.startsWith("cut")) {
    const idea = j.source.type === "idee";
    const steps = idea ? [["Écriture du texte"], ["Voix off"], ["Fond, animations et transitions"], ["Montage et sous-titres"]]
      : [["Transcription"], ["Recherche des meilleurs moments"], ["Découpe des clips"]];
    const doneIdx = idea ? ({ telechargement: 0, transcription: 1, analyse: 2 }[j.etape] ?? 0)
      : j.etape === "analyse" ? 1 : (j.etape === "transcription" || j.etape === "preparation") ? 0 : 1;
    $("#cutSteps").innerHTML = steps.map(([t], i) => `<div class="${i < doneIdx ? "done" : i === doneIdx ? "now" : ""}"><span class="dot">${i < doneIdx ? icon("check") : i === doneIdx ? icon("loader", "spin") : ""}</span>${t}</div>`).join("");
    $("#wBar").style.width = `${Math.round(p * 100)}%`;
    $("#wPct").textContent = `${Math.round(p * 100)} % · ${j.message || ""}`;
  }
}

function transcriptFrac(j) {
  if (j.etape === "transcription") return Math.max(0, Math.min(1, (j.progression - 0.23) / 0.65));
  if (j.etape === "reglages" || j.etape === "analyse") return 1;
  return 0;
}
function statusText(j) {
  if (j.etape === "reglages") return "Transcription terminée : il ne manque que tes réglages.";
  if (j.etat === "attente") return j.position > 1 ? `En attente : ${j.position - 1} vidéo${j.position > 2 ? "s" : ""} avant la tienne.` : "La transcription va commencer…";
  return j.message || "Transcription…";
}
function statusHtml(j) {
  return `<div class="status"><div class="row1"><span>Pendant que tu choisis, Pépite écoute ta vidéo</span><span id="statusLine">${esc(statusText(j))}</span></div>
    <div class="bar"><i id="statusBar" style="width:${Math.round(transcriptFrac(j) * 100)}%"></i></div></div>`;
}

const FORMATS = [
  ["visage", "Plein écran", "suit le visage de la personne qui parle", `<div class="fmt"><span class="face" style="top:18px"></span></div>`],
  ["split", "Split-screen", "la personne en haut, un gameplay en bas", `<div class="fmt"><span class="face" style="top:8px"></span><span class="gp"></span></div>`],
  ["flou", "Fond flou", "la vidéo entière, fond flouté derrière", `<div class="fmt"><span class="fg"></span></div>`],
];

function formHtml(j) {
  const o = S.form = { options: { ...S.info.reglages.clip }, analyse: { ...S.info.reglages.analyse, ...(j.analyse || {}) }, credit: j.credit || S.info.reglages.credit || "" };
  const opt = o.options;
  return `<div class="form-wrap"><div class="form" id="form">
    <div class="group"><h2>Format de la vidéo</h2>
      <div class="choices">${FORMATS.map(([v, t, d, pic]) => `<button type="button" class="choice ${opt.format === v ? "on" : ""}" data-f="format" data-v="${v}">${pic}<b>${t}</b><span>${d}</span></button>`).join("")}</div>
      <div id="fmtExtra"></div></div>
    <div class="group"><h2>Sous-titres</h2>
      <div class="style-row" id="styleRow"></div>
      <div class="inline"><label class="row" style="flex:1"><span class="lbl">Police</span><select data-f="police">${S.info.polices.map((p) => `<option value="${p.id}" ${opt.police === p.id ? "selected" : ""}>${p.nom}</option>`).join("")}</select></label>
        <label class="row" style="flex:1"><span class="lbl">Position</span><select data-f="position"><option value="bas" ${opt.position === "bas" ? "selected" : ""}>En bas</option><option value="milieu" ${opt.position === "milieu" ? "selected" : ""}>Au milieu</option><option value="haut" ${opt.position === "haut" ? "selected" : ""}>En haut</option></select></label></div>
      <div class="inline"><label class="row" style="flex:1"><span class="lbl">Couleur du texte</span><input type="color" data-f="couleur_texte" value="${opt.couleur_texte}"></label>
        <label class="row" style="flex:1"><span class="lbl">Couleur du mot prononcé</span><input type="color" data-f="couleur_active" value="${opt.couleur_active}"></label></div>
      <div class="row"><span class="lbl">Taille<b class="num" id="tailleVal">${opt.taille} px</b></span><input type="range" min="40" max="130" step="2" data-f="taille" value="${opt.taille}"></div></div>
    <div class="group"><h2>Clips</h2>
      <div class="inline"><label class="row" style="flex:1"><span class="lbl">Nombre de clips</span><input type="number" min="3" max="20" data-a="nb_clips" value="${o.analyse.nb_clips}"></label>
        <label class="row" style="flex:1"><span class="lbl">Durée min (s)</span><input type="number" min="10" max="120" step="5" data-a="duree_min" value="${o.analyse.duree_min}"></label>
        <label class="row" style="flex:1"><span class="lbl">Durée max (s)</span><input type="number" min="15" max="180" step="5" data-a="duree_max" value="${o.analyse.duree_max}"></label></div></div>
    <div class="group"><h2>Montage</h2>
      ${tog("accroche", "Titre d'accroche en haut (3 premières secondes)", opt.accroche)}
      ${tog("jump_cuts", "Couper les blancs et les hésitations", opt.jump_cuts)}
      ${tog("zoom_punch", "Petit zoom sur les mots forts", opt.zoom_punch)}
      ${tog("barre_progression", "Barre de progression en haut", opt.barre_progression)}
      ${tog("credit_afficher", "Afficher le crédit du créateur", opt.credit_afficher)}
      <label class="row"><span class="lbl">Crédit du créateur</span><input type="text" id="creditIn" placeholder="@nomducreateur" value="${esc(o.credit)}"></label>
      <label class="row"><span class="lbl">Musique de fond</span><select data-f="musique"><option value="">Aucune</option>${(S.info.musiques || []).map((m) => `<option value="${esc(m)}" ${opt.musique === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>
      ${S.info.musiques && S.info.musiques.length ? "" : `<p class="hint">Pour avoir de la musique, mets tes fichiers MP3 dans le dossier « musique » de Pépite.</p>`}</div>
  </div>
  <aside class="form-preview" aria-hidden="true"><div class="mphone big" id="fPhone"><div class="scr" id="fScr"></div></div>
    <p class="hint">Aperçu du format et des sous-titres</p></aside></div>
  <div class="sticky-go"><div class="in"><p>Tu pourras tout modifier clip par clip ensuite.</p><button class="btn btn-primary" id="goCut" type="button">${icon("scissors")}Couper ma vidéo</button></div></div>`;
}
/* téléphone d'aperçu de la page des réglages : format + style de sous-titres choisis */
const PREVIEW_LINES = [["Le", "secret,", "c'est", "de"], ["commencer", "petit"], ["et", "de", "tenir", "bon"]];
function formPhone(o) {
  const scr = $("#fScr");
  if (!scr) return;
  const sp = SPEAKER("f", "#8C6A3A", "#FFD27A");
  const bg = "radial-gradient(110% 65% at 70% 12%, #7A5323 0%, #33220F 48%, #150E07 100%)";
  let scene;
  if (o.format === "split") {
    const top = o.split_ratio === "50/50" ? 50 : 60;
    scene = `<div class="scene" style="background:${bg};bottom:${100 - top}%;overflow:hidden">${sp}</div>
      <div class="scene gp" style="top:${top}%"></div>${o.split_ligne ? `<div class="split" style="top:${top}%"></div>` : ""}`;
  } else if (o.format === "flou") {
    const z = (o.flou_zoom || 100) / 100;
    scene = `<div class="scene" style="background:${bg};filter:blur(10px) brightness(.55);transform:scale(1.2)">${sp}</div>
      <div class="scene fgv" style="background:${bg};top:${50 - 15.8 * z}%;bottom:${50 - 15.8 * z}%;left:${50 - 50 * z}%;right:${50 - 50 * z}%">${sp}</div>`;
  } else scene = `<div class="scene" style="background:${bg}">${sp}</div>`;
  const posBottom = { bas: 27, milieu: 47, haut: 64 }[o.position] ?? 27;
  scr.innerHTML = `${scene}<span class="notch"></span>${o.barre_progression ? `<span class="bar"></span>` : ""}
    ${o.accroche ? `<div class="hook"><span>Le vrai secret pour économiser</span></div>` : ""}
    <div class="cap" id="fCap" style="bottom:${posBottom}%"></div>
    ${o.credit_afficher ? `<div class="credit">@nomducreateur</div>` : ""}<div class="side"><i></i><i></i><i></i></div>`;
  clearInterval(S.formTimer);
  let g = 0, w = 0;
  const st = STYLE_DEF[o.style] || STYLE_DEF.karaoke;
  const fam = FONT_FAM[o.police] || "Montserrat";
  const cap = $("#fCap");
  const size = 7.6 * (o.taille / 78) * (o.style === "sobre" ? 0.8 : 1);
  const stroke = ((o.contour * st.contour) / 6) * 1.4;
  Object.assign(cap.style, {
    fontFamily: `${fam}, sans-serif`, fontWeight: st.poids, fontSize: `${size}cqw`, color: o.couleur_texte,
    webkitTextStroke: stroke ? `${stroke}cqw #000` : "0", textTransform: st.maj ? "uppercase" : "none",
    textShadow: st.ombre ? `${st.ombre / 4}cqw ${st.ombre / 4}cqw 0 rgba(0,0,0,${o.style === "impact" ? 1 : 0.6})` : "none",
    whiteSpace: o.style === "sobre" ? "normal" : "nowrap",
  });
  const step = () => {
    if (!cap.isConnected) { clearInterval(S.formTimer); return; }
    const words = o.style === "sobre" ? PREVIEW_LINES.flat().slice(0, 7) : PREVIEW_LINES[g];
    if (st.pop) cap.innerHTML = `<span style="display:inline-block;animation:popin .17s ease-out">${esc(words[w])}</span>`;
    else cap.innerHTML = words.map((x, k) => {
      if (!st.surligne || k !== w) return esc(x);
      return st.boite
        ? `<span style="background:${o.couleur_active};color:${isLight(o.couleur_active) ? "#111" : "#fff"};border-radius:1.4cqw;padding:0 1.4cqw;margin:0 -1.4cqw">${esc(x)}</span>`
        : `<span style="color:${o.couleur_active}">${esc(x)}</span>`;
    }).join(" ");
    // comme à l'export : une ligne trop large rétrécit pour rester hors des boutons
    cap.style.transform = "";
    const r = cap.clientWidth / Math.max(1, cap.scrollWidth);
    if (r < 1) { cap.style.transformOrigin = "50% 100%"; cap.style.transform = `scale(${r})`; }
    w++;
    if (w >= words.length) { w = 0; g = (g + 1) % PREVIEW_LINES.length; }
  };
  step();
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) S.formTimer = setInterval(step, 420);
}

function tog(k, label, v) { return `<label class="toggle"><span>${label}</span><input type="checkbox" data-f="${k}" ${v ? "checked" : ""}></label>`; }

function bindForm(j) {
  const o = S.form;
  const drawExtra = () => {
    const opt = o.options, el = $("#fmtExtra");
    if (opt.format === "split") el.innerHTML = `<div class="inline"><label class="row" style="flex:1"><span class="lbl">Proportions (personne / gameplay)</span><select data-f="split_ratio"><option value="60/40" ${opt.split_ratio === "60/40" ? "selected" : ""}>60 / 40</option><option value="50/50" ${opt.split_ratio === "50/50" ? "selected" : ""}>50 / 50</option></select></label></div>
      <p class="hint">${S.info.gameplay ? `${S.info.gameplay} vidéo${S.info.gameplay > 1 ? "s" : ""} de gameplay prête${S.info.gameplay > 1 ? "s" : ""}.` : "Le dossier « gameplay » de Pépite est vide : mets-y tes vidéos de jeu, sinon le fond flou sera utilisé."}</p>`;
    else if (opt.format === "flou") el.innerHTML = `<div class="row"><span class="lbl">Taille de la vidéo au centre<b class="num" id="zoomVal">${opt.flou_zoom} %</b></span><input type="range" min="100" max="130" step="5" data-f="flou_zoom" value="${opt.flou_zoom}"></div>`;
    else el.innerHTML = "";
    bindFields(el);
  };
  const drawStyles = () => { $("#styleRow").innerHTML = S.info.styles.map((s) => styleBtn(s, o.options)).join(""); $$("[data-style]").forEach((b) => b.onclick = () => { o.options.style = b.dataset.style; drawStyles(); drawPhone(); }); };
  const drawPhone = () => formPhone(o.options);
  const bindFields = (root) => {
    $$("[data-f]", root).forEach((el) => {
      const k = el.dataset.f;
      if (el.tagName === "BUTTON") el.onclick = () => { o.options[k] = el.dataset.v; $$(`[data-f="${k}"]`).forEach((b) => b.classList.toggle("on", b === el)); if (k === "format") drawExtra(); drawPhone(); };
      else if (el.type === "checkbox") el.onchange = () => { o.options[k] = el.checked; drawPhone(); };
      else if (el.type === "range") el.oninput = () => { o.options[k] = +el.value; const v = $(k === "taille" ? "#tailleVal" : "#zoomVal"); if (v) v.textContent = `${el.value}${k === "taille" ? " px" : " %"}`; drawPhone(); };
      else el.onchange = el.oninput = () => { o.options[k] = el.value; if (k === "police" || k.startsWith("couleur")) drawStyles(); drawPhone(); };
    });
  };
  bindFields($("#form"));
  $$("[data-a]", $("#form")).forEach((el) => el.onchange = () => { o.analyse[el.dataset.a] = +el.value; });
  $("#creditIn").onchange = (e) => { o.credit = e.target.value; };
  drawExtra(); drawStyles(); drawPhone();
  $("#goCut").onclick = async () => {
    const btn = $("#goCut"); btn.disabled = true;
    try {
      await api("POST", `/api/projets/${j.id}/valider`, { options: o.options, analyse: o.analyse, credit: $("#creditIn").value });
      const s = await api("GET", "/api/info"); S.info = s;
      S.flowKey = ""; refresh();
    } catch (e) { toast(e.message, "err"); btn.disabled = false; }
  };
}

/* ------------------------------------------------------------------ 3. les clips */
function renderTop() {
  const j = S.job;
  $("#topVideo").innerHTML = `<b>${esc(j.source.nom || j.titre)}</b><span class="muted num">${j.duree ? tc(j.duree) : ""}</span>`;
  const e = j.export;
  const todo = j.clips.filter((c) => c.a_refaire).length;
  let html = "";
  if (e && e.etat === "en_cours") {
    const p = Math.round((e.progression || 0) * 100);
    html = `<div class="export-bar"><span class="txt">Découpe ${Math.min(e.total, (e.fait || 0) + 1)}/${e.total} · ${p} %${e.reste != null ? ` · encore ${tc(e.reste)}` : ""}</span>
      <div class="bar"><i style="width:${p}%"></i></div><button class="btn" id="cancelExport" type="button">${icon("x")}Annuler</button></div>`;
  } else {
    if (todo) html += `<button class="btn btn-primary" id="redoAll" type="button">${icon("redo")}Refaire les clips modifiés (${todo})</button>`;
    else if (j.clips.some((c) => (c.export || {}).etat !== "pret")) html += `<button class="btn btn-primary" id="cutAll" type="button">${icon("scissors")}Couper les clips restants</button>`;
    if (S.info.sur_pc) html += `<button class="btn" id="openOut" type="button">${icon("folder")}Ouvrir le dossier</button>`;
  }
  if (html === S.topKey) return;
  S.topKey = html;  // (null au changement de vidéo : la barre est toujours redessinée)
  $("#topRight").innerHTML = html;
  const ce = $("#cancelExport"); if (ce) ce.onclick = () => api("POST", `/api/projets/${S.jid}/export/annuler`).then(() => toast("Découpe arrêtée.")).catch((err) => toast(err.message, "err"));
  const oo = $("#openOut"); if (oo) oo.onclick = () => api("POST", `/api/projets/${S.jid}/export/dossier`).catch((err) => toast(err.message, "err"));
  const ra = $("#redoAll"); if (ra) ra.onclick = () => cut(j.clips.filter((c) => c.a_refaire).map((c) => c.n));
  const ca = $("#cutAll"); if (ca) ca.onclick = () => cut(j.clips.filter((c) => (c.export || {}).etat !== "pret").map((c) => c.n));
}

async function cut(ns) {
  try { await api("POST", `/api/projets/${S.jid}/export`, { clips: ns }); S.live = false; S.centerKey = ""; toast(ns.length > 1 ? `${ns.length} clips en cours de découpe.` : "Le clip est en train d'être refait."); refresh(); }
  catch (e) { toast(e.message, "err"); }
}

function renderClips() {
  const j = S.job;
  const html = j.clips.map((c) => {
    const ex = c.export || {};
    let state = "";
    if (ex.etat === "en_cours") state = `<div class="bar"><i style="width:${Math.round((ex.progression || 0) * 100)}%"></i></div>`;
    else if (ex.etat === "attente") state = `<div class="state">En attente de découpe</div>`;
    else if (c.a_refaire) state = `<div class="state">Modifié : à refaire</div>`;
    else if (ex.etat === "pret") state = `<div class="state ok">${icon("check")} Prêt</div>`;
    else if (ex.etat === "erreur") state = `<div class="state err">${esc(ex.erreur)}</div>`;
    return `<div class="clip ${c.n === S.n ? "sel" : ""}" data-n="${c.n}" role="option" aria-selected="${c.n === S.n}" tabindex="-1" style="grid-template-columns:40px minmax(0,1fr)">
      <img src="/api/projets/${j.id}/fichier/${c.miniature}" alt="" loading="lazy">
      <div style="min-width:0">
        <div class="top"><span class="name">${esc(c.nom)}</span>${c.score != null ? `<span class="score num" title="Score sur 100">${c.score}</span>` : ""}</div>
        <div class="dur num">${tc(c.fin - c.debut)} · ${tc(c.debut)} → ${tc(c.fin)}</div>
        <div class="first">${esc(c.premiere_phrase)}</div>
        <div class="why">${esc((c.raisons || []).join(" · "))}</div>
        ${state}
      </div></div>`;
  }).join("");
  const key = html + "|" + S.n;
  if (key === S.clipsKey) return;
  S.clipsKey = key;
  $("#clipsTitle").textContent = `Clips (${j.clips.length})`;
  const wrap = $("#clips");
  wrap.innerHTML = html;
  $$(".clip", wrap).forEach((el) => el.onclick = () => selectClip(+el.dataset.n));
}

function selectClip(n) {
  if (S.n === n) return;
  S.n = n; S.live = false; S.editingWord = -1;
  S.rightKey = S.centerKey = "";
  render();
  const el = $(`.clip[data-n="${n}"]`);
  if (el) el.scrollIntoView({ block: "nearest" });
  if (innerWidth <= 860) $("#center").scrollIntoView({ behavior: "smooth" });
}

/* --- centre : clip final, ou aperçu en direct pendant qu'on le modifie --- */
function renderCenter() {
  const j = S.job, c = clip();
  if (!c) return;
  const ex = c.export || {};
  const final = ex.etat === "pret" && !c.a_refaire && !S.live;
  const o = c.options || {};
  const key = final ? `final-${c.n}-${ex.signature}` : `live-${c.n}-${o.format}-${o.split_ratio}-${o.split_ligne}-${o.flou_zoom}-${(c.apercu || {}).version}-${S.preview ? 1 : 0}-${ex.etat}`;
  if (key === S.centerKey) { updateCenter(c); return; }
  S.centerKey = key;
  cancelAnimationFrame(S.raf);
  if (final) buildFinal(j, c); else buildPlayer(j, c);
}

function updateCenter(c) {
  const ex = c.export || {};
  const w = $("#cutting");
  if (w) {
    const p = Math.round((ex.progression || 0) * 100);
    w.classList.toggle("hidden", !["en_cours", "attente"].includes(ex.etat));
    $("b", w).textContent = ex.etat === "attente" ? "En attente de découpe…" : `Découpe du clip · ${p} %`;
    $(".bar i", w).style.width = `${p}%`;
  }
}

function buildFinal(j, c) {
  const url = `/api/projets/${j.id}/clips/${c.n}/video`;
  $("#center").innerHTML = `
    <div class="stage"><div class="frame"><video class="final" src="${url}?v=${c.export.signature}" playsinline controls preload="metadata" style="object-fit:contain"></video></div></div>
    <div class="transport"><div class="trow">
      <span class="muted">Clip final · ${tc(c.export.duree || (c.fin - c.debut))}</span><span class="spacer"></span>
      <a class="btn btn-primary" href="${url}?telecharger=1" download>${icon("download")}Enregistrer</a>
      <button class="btn" id="editBtn" type="button">Modifier</button></div>
      ${!S.info.sur_pc ? `<p class="hint">iPhone : après « Enregistrer », touche Partager puis « Enregistrer la vidéo » pour la mettre dans ta galerie.</p>` : ""}
      ${c.export.note ? `<p class="hint">${esc(c.export.note)}</p>` : ""}</div>`;
  $("#editBtn").onclick = () => { S.live = true; S.centerKey = ""; renderCenter(); const r = $("#right"); if (innerWidth <= 860 && r) r.scrollIntoView({ behavior: "smooth" }); };
}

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
      <div class="bottom-half" style="top:${top}%;bottom:0">${S.info.gameplay ? `<video class="gp" src="/api/gameplay/0" muted loop playsinline preload="auto"></video>` : `<div class="gp-empty">Mets des vidéos de gameplay dans le dossier « gameplay » de Pépite.</div>`}</div>
      ${o.split_ligne ? `<div class="split-line" style="top:calc(${top}% - 1px)"></div>` : ""}`;
  } else layers = `<video class="master" src="${src}" playsinline preload="auto"></video>`;
  const ap = c.apercu || {};
  const real = S.preview && ap.etat === "pret" ? `<video class="real" src="/api/projets/${j.id}/fichier/${ap.fichier}?v=${ap.version}" playsinline autoplay loop></video><span class="badge">Aperçu réel · 5 s</span>` : "";
  const ex = c.export || {};
  const pr = Math.round((ex.progression || 0) * 100);
  $("#center").innerHTML = `
    <div class="stage"><div class="frame" id="frame">${layers}<div class="caps" id="caps"></div>${real}
      <div class="shade ${["en_cours", "attente"].includes(ex.etat) ? "" : "hidden"}" id="cutting"><div style="display:grid;gap:8px;justify-items:center;width:80%"><b>${ex.etat === "attente" ? "En attente de découpe…" : `Découpe du clip · ${pr} %`}</b><div class="bar" style="width:100%;height:4px"><i style="width:${pr}%"></i></div></div></div></div></div>
    <div class="transport">
      <div class="trow">
        <button class="btn btn-icon" id="playBtn" type="button" aria-label="Lecture (Espace)" title="Lecture / pause (Espace)">${icon("play")}</button>
        <span class="time" id="time"><b>0:00</b> / ${tc(c.fin - c.debut)}</span>
        <div class="scrub" id="scrub"><div class="track"></div><div class="fill" id="fill"></div><div class="knob" id="knob"></div></div>
        <button class="btn" id="previewBtn" type="button" title="Rendu réel des 5 premières secondes">${ap.etat === "en_cours" ? icon("loader", "spin") + "Aperçu…" : icon("eye") + "Aperçu 5 s"}</button>
      </div>
      <div class="range" id="range"></div>
      <div class="trow">
        <span class="muted" style="font-size:12px">Début</span>
        <div class="nudge"><button class="btn btn-sm btn-icon" data-nudge="debut:-0.5" aria-label="Début moins 0,5 s">${icon("minus")}</button><span class="val num" id="vDeb">${tcf(c.debut)}</span><button class="btn btn-sm btn-icon" data-nudge="debut:0.5" aria-label="Début plus 0,5 s">${icon("plus")}</button></div>
        <span class="spacer"></span><span class="muted num" id="vDur" style="font-size:12px">${tcf(c.fin - c.debut)}</span><span class="spacer"></span>
        <span class="muted" style="font-size:12px">Fin</span>
        <div class="nudge"><button class="btn btn-sm btn-icon" data-nudge="fin:-0.5" aria-label="Fin moins 0,5 s">${icon("minus")}</button><span class="val num" id="vFin">${tcf(c.fin)}</span><button class="btn btn-sm btn-icon" data-nudge="fin:0.5" aria-label="Fin plus 0,5 s">${icon("plus")}</button></div>
      </div>
      <div class="dirty">${c.a_refaire || ex.etat !== "pret" ? `<span>${c.a_refaire ? "Tu as modifié ce clip." : "Ce clip n'est pas encore coupé."} Refais-le pour appliquer les changements.</span><button class="btn btn-primary" id="redoOne" type="button" ${cutting() ? "disabled" : ""}>${icon("redo")}Refaire ce clip</button>`
        : `<span>Aperçu en direct : les changements s'affichent ici.</span><button class="btn" id="backFinal" type="button">Voir le clip final</button>`}</div>
      ${ap.etat === "erreur" ? `<div class="notice err">${icon("alert")}<div>${esc(ap.erreur)}</div></div>` : ""}
    </div>`;
  const rd = $("#redoOne"); if (rd) rd.onclick = () => cut([c.n]);
  const bf = $("#backFinal"); if (bf) bf.onclick = () => { S.live = false; S.preview = false; S.centerKey = ""; renderCenter(); };
  const master = $("video.master");
  const slaves = $$("#frame video:not(.master):not(.real)");
  if (o.format !== "flou" && j.largeur && j.hauteur && j.hauteur < j.largeur * 1.2) {
    const boxAspect = o.format === "split" ? 9 / (16 * (o.split_ratio === "50/50" ? 0.5 : 0.6)) : 9 / 16;
    const r = Math.min(1, boxAspect / (j.largeur / j.hauteur));
    const cx = c.visage_x ?? 0.5;
    master.style.objectPosition = `${r >= 1 ? 50 : Math.max(0, Math.min(1, (cx - r / 2) / (1 - r))) * 100}% 50%`;
  }
  master.addEventListener("loadedmetadata", () => { master.currentTime = c.debut; slaves.forEach((v) => { if (!v.classList.contains("gp")) v.currentTime = c.debut; }); });
  master.addEventListener("play", () => { $("#playBtn").innerHTML = icon("pause"); slaves.forEach((v) => v.play().catch(() => {})); });
  master.addEventListener("pause", () => { $("#playBtn").innerHTML = icon("play"); slaves.forEach((v) => v.pause()); });
  $("#playBtn").onclick = togglePlay;
  $("#previewBtn").onclick = makePreview;
  bindScrub(master);
  drawRange();
  $$("[data-nudge]").forEach((b) => b.onclick = () => { const [k, d] = b.dataset.nudge.split(":"); setBounds(k, clip()[k] + +d); });
  const loop = () => {
    const cc = clip();
    if (!cc || !master.isConnected) return;
    if (!S.dragging && master.currentTime >= cc.fin) master.currentTime = cc.debut;
    if (!S.dragging && master.currentTime < cc.debut - 0.3) master.currentTime = cc.debut;
    for (const v of slaves) if (!v.classList.contains("gp") && Math.abs(v.currentTime - master.currentTime) > 0.25) v.currentTime = master.currentTime;
    const t = master.currentTime - cc.debut, dur = cc.fin - cc.debut;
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
  const v = $("video.real") || $("video.final") || $("video.master");
  if (!v) return;
  if (v.paused) v.play().catch(() => {}); else v.pause();
}
function bindScrub(master) {
  const sc = $("#scrub");
  const seek = (e) => { const r = sc.getBoundingClientRect(), cc = clip(); master.currentTime = cc.debut + Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * (cc.fin - cc.debut); };
  sc.onpointerdown = (e) => { sc.setPointerCapture(e.pointerId); seek(e); sc.onpointermove = seek; };
  sc.onpointerup = () => { sc.onpointermove = null; };
}
function rangeWin() { const c = clip(), dur = S.job.duree || c.fin + 15; const a = Math.max(0, c.debut - 15), b = Math.min(dur, c.fin + 15); return [a, Math.max(a + 1, b)]; }
function rangePos(t) { const [a, b] = rangeWin(); return ((t - a) / (b - a)) * 100; }
function drawRange() {
  const el = $("#range"), c = clip(), j = S.job;
  if (!el || !c) return;
  const [a, b] = rangeWin(), en = j.energie || [];
  let wave = "";
  if (en.length && j.duree) { const i0 = Math.floor((a / j.duree) * en.length), i1 = Math.ceil((b / j.duree) * en.length); wave = en.slice(i0, Math.max(i0 + 1, i1)).map((v) => `<i style="height:${Math.round(8 + v * 80)}%"></i>`).join(""); }
  el.innerHTML = `<div class="wave">${wave}</div><div class="sel" style="left:${rangePos(c.debut)}%;width:${rangePos(c.fin) - rangePos(c.debut)}%"></div>
    <div class="h" data-h="debut" style="left:${rangePos(c.debut)}%" title="Glisser pour changer le début"></div><div class="h" data-h="fin" style="left:${rangePos(c.fin)}%" title="Glisser pour changer la fin"></div><div class="play"></div>`;
  $$(".h", el).forEach((h) => {
    h.onpointerdown = (e) => {
      e.preventDefault(); h.setPointerCapture(e.pointerId); S.dragging = true;
      const [wa, wb] = rangeWin(), rect = el.getBoundingClientRect();
      h.onpointermove = (ev) => {
        const t = wa + Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width)) * (wb - wa), cc = clip();
        if (h.dataset.h === "debut") cc.debut = Math.min(t, cc.fin - 3); else cc.fin = Math.max(t, cc.debut + 3);
        cc.debut = Math.round(cc.debut * 10) / 10; cc.fin = Math.round(cc.fin * 10) / 10;
        const sel = $(".sel", el);
        sel.style.left = `${((cc.debut - wa) / (wb - wa)) * 100}%`; sel.style.width = `${((cc.fin - cc.debut) / (wb - wa)) * 100}%`;
        h.style.left = `${((cc[h.dataset.h] - wa) / (wb - wa)) * 100}%`;
        updateBoundsText(cc);
        const m = $("video.master"); if (m) m.currentTime = cc[h.dataset.h];
      };
      h.onpointerup = () => { h.onpointermove = null; S.dragging = false; setBounds(h.dataset.h, clip()[h.dataset.h]); };
    };
  });
}
function updateBoundsText(c) { const d = $("#vDeb"), f = $("#vFin"), u = $("#vDur"); if (d) d.textContent = tcf(c.debut); if (f) f.textContent = tcf(c.fin); if (u) u.textContent = tcf(c.fin - c.debut); }
async function setBounds(key, value) {
  const c = clip();
  try {
    const r = await api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, { [key]: Math.round(value * 100) / 100 });
    Object.assign(c, r.clip); c.a_refaire = true; S.live = true;
    updateBoundsText(c); drawRange(); S.clipsKey = ""; renderClips(); S.rightKey = ""; renderRight();
    const m = $("video.master"); if (m) m.currentTime = c.debut;
    refresh();
  } catch (e) { toast(e.message, "err"); drawRange(); }
}
async function makePreview() {
  const c = clip();
  try {
    await api("POST", `/api/projets/${S.jid}/clips/${c.n}/apercu`);
    const old = (c.apercu || {}).version || 0;
    $("#previewBtn").innerHTML = icon("loader", "spin") + "Aperçu…";
    for (let i = 0; i < 240; i++) {
      await new Promise((r) => setTimeout(r, 700));
      if (S.n !== c.n || !S.job) return;
      const j = await api("GET", `/api/projets/${S.jid}`);
      const cc = j.clips.find((x) => x.n === c.n);
      if (cc.apercu.etat === "pret" && cc.apercu.version !== old) { S.job = j; S.preview = true; S.live = true; S.centerKey = ""; renderCenter(); return; }
      if (cc.apercu.etat === "erreur") { S.job = j; toast(cc.apercu.erreur, "err"); S.centerKey = ""; renderCenter(); return; }
    }
  } catch (e) { toast(e.message, "err"); }
}

/* --- sous-titres en direct (même mise en page que le fichier .ass de l'export) --- */
const STYLE_DEF = {
  karaoke: { mots: 4, lignes: 1, poids: 800, maj: false, contour: 1.0, ombre: 2, surligne: true },
  pop: { mots: 1, lignes: 1, poids: 900, maj: true, contour: 1.2, ombre: 3, pop: true },
  boite: { mots: 3, lignes: 1, poids: 800, maj: false, contour: 0, ombre: 0, surligne: true, boite: true },
  impact: { mots: 3, lignes: 1, poids: 900, maj: true, contour: 1.6, ombre: 6, surligne: true },
  sobre: { mots: 10, lignes: 2, poids: 700, maj: false, contour: 0.35, ombre: 2 },
};
const FONT_FAM = { inter: "Inter", montserrat: "Montserrat", manrope: "Manrope" };
const cleanWord = (w, up) => { const t = w.trim().replace(/[.,;:…]+$/, "").replace(/ ,/g, ","); return up ? t.toUpperCase() : t; };
function wrapLines(toks, max = 28) {
  const lines = [[]]; let len = 0;
  toks.forEach((t, i) => { const add = t.length + (lines.at(-1).length ? 1 : 0); if (lines.at(-1).length && len + add > max) { lines.push([i]); len = t.length; } else { lines.at(-1).push(i); len += add; } });
  return lines.filter((l) => l.length);
}
function groupsFor(c) {
  const o = c.options, st = STYLE_DEF[o.style] || STYLE_DEF.karaoke;
  const per = o.style === "karaoke" ? +o.mots_karaoke || 4 : st.mots;
  const key = JSON.stringify([c.n, c.debut, c.mots.length, c.texte, o.style, per]);
  if (c._gk === key) return c._groups;
  const groups = []; let cur = [];
  const flush = () => { if (cur.length) { groups.push({ words: cur }); cur = []; } };
  for (const w of c.mots) {
    if (!cleanWord(w.w, st.maj)) continue;
    if (cur.length) {
      const gap = w.s - cur.at(-1).e, len = [...cur, w].map((x) => cleanWord(x.w, st.maj)).join(" ").length;
      if (cur.length >= per || gap > 0.6 || len > 28 * st.lignes || /[.!?…]$/.test(cur.at(-1).w.trim())) flush();
    }
    cur.push(w);
  }
  flush();
  groups.forEach((g, i) => {
    g.toks = g.words.map((w) => cleanWord(w.w, st.maj)); g.lines = wrapLines(g.toks).slice(0, st.lignes);
    g.start = g.words[0].s; g.end = g.words.at(-1).e + 0.35;
    if (i > 0) groups[i - 1].end = Math.max(groups[i - 1].start + 0.2, Math.min(groups[i - 1].end, g.start));
  });
  c._gk = key; c._groups = groups;
  return groups;
}
function isLight(hex) { const h = (hex || "#ffffff").replace("#", ""); return 0.299 * parseInt(h.slice(0, 2), 16) + 0.587 * parseInt(h.slice(2, 4), 16) + 0.114 * parseInt(h.slice(4, 6), 16) > 150; }
function drawCaps(c, t) {
  const el = $("#caps");
  if (!el) return;
  const o = c.options, st = STYLE_DEF[o.style] || STYLE_DEF.karaoke;
  const g = groupsFor(c).find((x) => t >= x.start && t < x.end);
  let ai = -1;
  if (g) { for (let i = 0; i < g.words.length; i++) if (t >= g.words[i].s - 0.001) ai = i; if (ai < 0) ai = 0; }
  const pb = el.querySelector(".pbar");
  if (pb) pb.style.width = `${Math.max(0, Math.min(1, t / (c.fin - c.debut))) * 100}%`;
  const k = JSON.stringify([g ? g.start : -1, ai, o, t < 3, c.accroche, S.job.credit]);
  if (k === el.dataset.k) return;
  el.dataset.k = k;
  const H = 1920, unit = (px) => `${(px / H) * 100}cqh`;
  const size = +o.taille * (o.style === "sobre" ? 0.86 : 1) * (st.pop ? 1.12 : 1), lineH = size * 1.18, stroke = +o.contour * st.contour;
  const shadow = st.ombre ? `${unit(st.ombre)} ${unit(st.ombre)} 0 rgba(0,0,0,${o.style === "impact" ? 1 : 0.62})` : "none";
  let html = "";
  if (g) {
    const n = g.lines.length;
    const cy = o.position === "haut" ? 470 + (n * lineH) / 2 : o.position === "milieu" ? H / 2 : H - 250 - 30 - (n * lineH) / 2;
    g.lines.forEach((ln, li) => {
      const y = cy + (li - (n - 1) / 2) * lineH;
      const words = (st.pop ? [ln.find((i) => i === ai) ?? ln[0]] : ln).map((i) => {
        const active = i === ai && (st.surligne || st.pop);
        let style = "";
        if (active && st.boite) style = `background:${o.couleur_active};color:${isLight(o.couleur_active) ? "#111" : "#fff"};padding:0 ${unit(size * 0.16)};margin:0 -${unit(size * 0.16)};`;
        else if (active && st.surligne) style = `color:${o.couleur_active};`;
        return `<span class="w ${active && st.boite ? "box" : ""} ${st.pop ? "popw" : ""}" style="${style}">${esc(g.toks[i])}</span>`;
      }).join(" ");
      html += `<div class="line" style="top:${unit(y)};font:${st.poids} ${unit(size)}/1.18 ${FONT_FAM[o.police]},sans-serif;color:${o.couleur_texte};-webkit-text-stroke:${stroke ? unit(stroke * 2) + " #000" : "0"};paint-order:stroke fill;text-shadow:${shadow}">${words}</div>`;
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
  el.querySelectorAll(".line").forEach((l) => { const r = l.clientWidth / l.scrollWidth; if (r < 1) l.style.transform = `translateY(-50%) scale(${r})`; });
  if (st.pop) { const w = el.querySelector(".popw"); if (w && w.animate) w.animate([{ transform: "scale(.8)" }, { transform: "scale(1.1)", offset: 0.53 }, { transform: "scale(1)" }], { duration: 170, easing: "ease-out" }); }
}

/* --- panneau droit : modifier le clip --- */
const SEC_OPEN = (() => { try { return JSON.parse(store.get("pepite_sections") || "null") || { clip: true, format: true, soustitres: true, montage: false }; } catch { return { clip: true, format: true, soustitres: true, montage: false }; } })();
function section(id, title, body) { return `<details class="sec" data-sec="${id}" ${SEC_OPEN[id] ? "open" : ""}><summary>${title}${icon("chev")}</summary><div class="sec-body">${body}</div></details>`; }
function seg(key, value, options) { return `<div class="seg" role="group">${options.map(([v, l]) => `<button type="button" data-opt="${key}" data-val="${v}" class="${String(value) === String(v) ? "on" : ""}" aria-pressed="${String(value) === String(v)}">${l}</button>`).join("")}</div>`; }
function toggle(key, label, value) { return `<label class="toggle"><span>${label}</span><input type="checkbox" data-opt="${key}" ${value ? "checked" : ""}></label>`; }
function styleBtn(s, o) {
  const st = STYLE_DEF[s.id], fam = FONT_FAM[o.police];
  const sample = { karaoke: `Le <span style="color:${o.couleur_active}">secret</span> c'est`, pop: "SECRET", boite: `Le <span style="background:${o.couleur_active};color:${isLight(o.couleur_active) ? "#111" : "#fff"};padding:0 3px;border-radius:2px">secret</span>`, impact: `LE <span style="color:${o.couleur_active}">SECRET</span>`, sobre: "Le secret c'est…" }[s.id];
  const strokeW = Math.max(0, Math.min(3, (+o.contour * st.contour) / 3));
  return `<button type="button" class="style-btn ${o.style === s.id ? "on" : ""}" data-style="${s.id}" title="${esc(s.description)}"><span class="s" style="font-family:${fam};font-weight:${st.poids};color:${o.couleur_texte};-webkit-text-stroke:${strokeW}px #000;paint-order:stroke fill">${sample}</span><span class="n">${esc(s.nom)}</span></button>`;
}
function wordsHtml(c) { return c.mots.map((w, i) => i === S.editingWord ? `<input type="text" data-wi="${i}" value="${esc(w.w)}" size="${Math.max(3, w.w.length + 1)}">` : `<button type="button" data-w="${i}" title="${tcf(w.s)}">${esc(w.w)}</button>`).join(""); }

function renderRight() {
  const j = S.job, c = clip();
  if (!c) return;
  const key = `clip-${j.id}-${c.n}`;
  if (key === S.rightKey) return;
  S.rightKey = key;
  const o = c.options, fav = S.info.reglages.favori, musics = S.info.musiques || [];
  $("#right").innerHTML = [
    section("clip", "Clip", `
      <label class="row"><span class="lbl">Nom</span><input type="text" id="fNom" value="${esc(c.nom)}" maxlength="60"></label>
      <label class="row"><span class="lbl">Titre d'accroche (8 mots maximum)<b id="hookCount">${(c.accroche || "").split(/\s+/).filter(Boolean).length}/8</b></span><input type="text" id="fHook" value="${esc(c.accroche)}"></label>
      <div class="row"><span class="lbl">Texte : touche un mot mal écrit pour le corriger</span><div class="words" id="words">${wordsHtml(c)}</div></div>
      <label class="row"><span class="lbl">Description</span><textarea id="fDesc" rows="3">${esc(c.description)}</textarea></label>
      <label class="row"><span class="lbl">Hashtags</span><input type="text" id="fTags" value="${esc((c.hashtags || []).join(" "))}"></label>
      <button class="btn" id="copyTxt" type="button">${icon("copy")}Copier la description et les hashtags</button>`),
    section("format", "Format", `
      ${seg("format", o.format, [["visage", "Plein écran"], ["split", "Split-screen"], ["flou", "Fond flou"]])}
      ${o.format === "split" ? `${seg("split_ratio", o.split_ratio, [["60/40", "60 / 40"], ["50/50", "50 / 50"]])}${toggle("split_ligne", "Ligne de séparation", o.split_ligne)}` : ""}
      ${o.format === "flou" ? `<div class="row"><span class="lbl">Taille de la vidéo au centre<b>${o.flou_zoom} %</b></span><input type="range" min="100" max="130" step="5" data-opt="flou_zoom" value="${o.flou_zoom}"></div>` : ""}`),
    section("soustitres", "Sous-titres", `
      <div class="styles">${S.info.styles.map((s) => styleBtn(s, o)).join("")}</div>
      <div class="inline"><label class="row" style="flex:1"><span class="lbl">Police</span><select data-opt="police">${S.info.polices.map((p) => `<option value="${p.id}" ${o.police === p.id ? "selected" : ""}>${p.nom}</option>`).join("")}</select></label>
        ${o.style === "karaoke" ? `<div class="row" style="flex:1"><span class="lbl">Mots à l'écran</span>${seg("mots_karaoke", o.mots_karaoke, [[3, "3"], [4, "4"]])}</div>` : ""}</div>
      <div class="row"><span class="lbl">Taille<b class="num">${o.taille} px</b></span><input type="range" min="40" max="130" step="2" data-opt="taille" value="${o.taille}"></div>
      <div class="inline"><label class="row" style="flex:1"><span class="lbl">Texte</span><input type="color" data-opt="couleur_texte" value="${o.couleur_texte}"></label>
        <label class="row" style="flex:1"><span class="lbl">Mot prononcé</span><input type="color" data-opt="couleur_active" value="${o.couleur_active}"></label></div>
      <div class="row"><span class="lbl">Contour<b class="num">${o.contour} px</b></span><input type="range" min="0" max="14" step="1" data-opt="contour" value="${o.contour}"></div>
      <div class="row"><span class="lbl">Position</span>${seg("position", o.position, [["haut", "Haut"], ["milieu", "Milieu"], ["bas", "Bas"]])}</div>
      <div class="inline"><button class="btn" id="saveFav" type="button" style="flex:1">${icon("star")}Garder ce style</button><button class="btn" id="useFav" type="button" style="flex:1" ${fav ? "" : "disabled"}>Mon style</button></div>`),
    section("montage", "Montage", `
      ${toggle("accroche", "Titre d'accroche en haut", o.accroche)}
      ${toggle("jump_cuts", "Couper les blancs", o.jump_cuts)}
      ${toggle("zoom_punch", "Zoom sur les mots forts", o.zoom_punch)}
      ${toggle("barre_progression", "Barre de progression", o.barre_progression)}
      ${toggle("credit_afficher", "Afficher le crédit", o.credit_afficher)}
      <label class="row"><span class="lbl">Crédit du créateur</span><input type="text" id="fCredit" placeholder="@nomducreateur" value="${esc(j.credit || "")}"></label>
      <label class="row"><span class="lbl">Musique de fond</span><select data-opt="musique"><option value="">Aucune</option>${musics.map((m) => `<option value="${esc(m)}" ${o.musique === m ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>
      ${o.musique ? `<div class="row"><span class="lbl">Volume de la musique<b class="num">${o.musique_volume} %</b></span><input type="range" min="2" max="40" step="1" data-opt="musique_volume" value="${o.musique_volume}"></div>` : ""}
      <button class="btn" id="applyAll" type="button">${icon("copy")}Mettre ces réglages sur tous les clips</button>`),
  ].join("");
  $$(".sec", $("#right")).forEach((d) => d.addEventListener("toggle", () => { SEC_OPEN[d.dataset.sec] = d.open; store.set("pepite_sections", JSON.stringify(SEC_OPEN)); }));
  bindRight(c);
}

const saveOpts = debounce(async (n, patch) => {
  try { const r = await api("PATCH", `/api/projets/${S.jid}/clips/${n}`, { options: patch }); const c = S.job.clips.find((x) => x.n === n); if (c) c.options = r.clip.options; refresh(); }
  catch (e) { toast(e.message, "err"); }
}, 300);
function changed(c) { c.a_refaire = (c.export || {}).etat === "pret" || c.a_refaire; S.live = true; S.preview = false; }
function setOpt(k, v, rerender = true) {
  const c = clip();
  c.options = { ...c.options, [k]: v };
  saveOpts(c.n, { [k]: v });
  changed(c);
  if (rerender) { S.rightKey = ""; renderRight(); }
  S.centerKey = ""; renderCenter();
  const caps = $("#caps"); if (caps) caps.dataset.k = "";
}
function bindRight(c) {
  const r = $("#right");
  $$("[data-opt]", r).forEach((el) => {
    const k = el.dataset.opt;
    if (el.tagName === "BUTTON") el.onclick = () => setOpt(k, (k === "mots_karaoke") ? +el.dataset.val : el.dataset.val);
    else if (el.type === "checkbox") el.onchange = () => setOpt(k, el.checked);
    else if (el.type === "range") { el.oninput = () => { const b = el.closest(".row").querySelector(".lbl b"); if (b) b.textContent = `${el.value}${k === "flou_zoom" || k === "musique_volume" ? " %" : " px"}`; setOpt(k, +el.value, false); }; el.onchange = () => { S.rightKey = ""; renderRight(); }; }
    else if (el.type === "color") { el.oninput = () => setOpt(k, el.value, false); el.onchange = () => { S.rightKey = ""; renderRight(); }; }
    else el.onchange = () => setOpt(k, el.value);
  });
  $$("[data-style]", r).forEach((b) => b.onclick = () => setOpt("style", b.dataset.style));
  const patch = async (body, visual = true) => {
    try { const res = await api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, body); Object.assign(c, res.clip); if (visual) { changed(c); S.centerKey = ""; renderCenter(); } S.clipsKey = ""; renderClips(); renderTop(); return true; }
    catch (e) { toast(e.message, "err"); return false; }
  };
  const nom = $("#fNom");
  nom.onchange = () => patch({ nom: nom.value }, false);
  nom.onkeydown = (e) => { if (e.key === "Enter") nom.blur(); };
  const hook = $("#fHook");
  hook.oninput = () => { const n = hook.value.split(/\s+/).filter(Boolean).length; $("#hookCount").textContent = `${n}/8`; $("#hookCount").style.color = n > 8 ? "var(--danger)" : ""; };
  hook.onchange = async () => { if (await patch({ accroche: hook.value })) hook.value = c.accroche; };
  $("#fDesc").onchange = (e) => patch({ description: e.target.value }, false);
  $("#fTags").onchange = async (e) => { if (await patch({ hashtags: e.target.value }, false)) e.target.value = c.hashtags.join(" "); };
  $("#copyTxt").onclick = async () => {
    const txt = `${c.description}\n\n${(c.hashtags || []).join(" ")}`;
    try { await navigator.clipboard.writeText(txt); toast("Description et hashtags copiés."); }
    catch { const t = $("#fDesc"); t.select(); toast("Sélectionne le texte et copie-le à la main.", "err"); }
  };
  const cr = $("#fCredit");
  cr.onchange = async () => {
    try { await api("PATCH", `/api/projets/${S.jid}`, { credit: cr.value }); S.job.credit = cr.value ? (cr.value.startsWith("@") ? cr.value : "@" + cr.value) : ""; cr.value = S.job.credit; if (c.options.credit_afficher) { changed(c); S.centerKey = ""; renderCenter(); } refresh(); }
    catch (e) { toast(e.message, "err"); }
  };
  bindWords(c, patch);
  $("#saveFav").onclick = async () => { try { const s = await api("PUT", "/api/reglages", { favori: c.options }); S.info.reglages.favori = s.favori; toast("Style gardé : tu peux le remettre sur n'importe quel clip."); S.rightKey = ""; renderRight(); } catch (e) { toast(e.message, "err"); } };
  $("#useFav").onclick = () => { const fav = S.info.reglages.favori; if (!fav) return; c.options = { ...c.options, ...fav }; saveOpts(c.n, fav); changed(c); S.rightKey = ""; renderRight(); S.centerKey = ""; renderCenter(); };
  $("#applyAll").onclick = async () => {
    try {
      await api("PATCH", `/api/projets/${S.jid}/clips/${c.n}`, { options: c.options });
      const res = await api("POST", `/api/projets/${S.jid}/clips/${c.n}/tous`);
      toast(`Réglages mis sur les ${res.nb} clips. Clique sur « Refaire les clips modifiés » en haut.`);
      refresh();
    } catch (e) { toast(e.message, "err"); }
  };
}
function bindWords(c, patch) {
  const box = $("#words");
  $$("[data-w]", box).forEach((b) => b.onclick = () => { S.editingWord = +b.dataset.w; box.innerHTML = wordsHtml(c); bindWords(c, patch); const inp = $("input", box); inp.focus(); inp.select(); });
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

/* ------------------------------------------------------------------ clavier, glisser-déposer */
function bindGlobal() {
  $("#fileInput").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) uploadFile(f); };
  let depth = 0;
  const ov = $("#dropOverlay");
  window.addEventListener("dragenter", (e) => { if ([...(e.dataTransfer.types || [])].includes("Files")) { depth++; ov.classList.remove("hidden"); } });
  window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) ov.classList.add("hidden"); });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => { e.preventDefault(); depth = 0; ov.classList.add("hidden"); const f = e.dataTransfer.files[0]; if (f) uploadFile(f); });
  window.addEventListener("resize", () => document.body.classList.toggle("editor", S.view === "editor" && innerWidth > 860));
  document.addEventListener("keydown", (e) => {
    if (S.view !== "editor" || e.target.closest("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
    const j = S.job;
    if (e.key === " " || e.code === "Space") { e.preventDefault(); togglePlay(); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && j && j.clips.length) {
      e.preventDefault();
      const i = j.clips.findIndex((c) => c.n === S.n);
      selectClip(j.clips[Math.max(0, Math.min(j.clips.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))].n);
    }
  });
}

window.addEventListener("unhandledrejection", (e) => { toast((e.reason && e.reason.message) || "Erreur inattendue.", "err"); });
boot();

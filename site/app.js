// Site statique tpnote : accueil (dossier, projets récents), compatibilité, pont vers le worker Python.
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const INFO = window.TPNOTE_INFO || { version: "dev", canal: "dev" };

// ------------------------------------------------------------------ compatibilité
function compatibilite() {
  const manques = [];
  if (!("showDirectoryPicker" in window)) manques.push("l'accès aux dossiers de l'ordinateur (File System Access API)");
  if (typeof WebAssembly === "undefined" || !("Suspending" in WebAssembly)) manques.push("WebAssembly JSPI (attente des programmes Pascal)");
  if (!("DecompressionStream" in window)) manques.push("DecompressionStream");
  const ua = navigator.userAgentData;
  const chromium = ua ? ua.brands.some(b => /Chromium|Google Chrome|Microsoft Edge/.test(b.brand)) : /Chrome\//.test(navigator.userAgent) && !/Firefox/.test(navigator.userAgent);
  return { ok: manques.length === 0, manques, chromium };
}

// ------------------------------------------------------------------ projets récents (IndexedDB)
const BD = "tpnote", MAGASIN = "recents";
function bd() {
  return new Promise((ok, ko) => {
    const r = indexedDB.open(BD, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(MAGASIN, { keyPath: "nom" });
    r.onsuccess = () => ok(r.result); r.onerror = () => ko(r.error);
  });
}
async function magasin(mode, f) {
  const d = await bd();
  return new Promise((ok, ko) => {
    const t = d.transaction(MAGASIN, mode), r = f(t.objectStore(MAGASIN));
    t.oncomplete = () => ok(r && r.result); t.onerror = () => ko(t.error);
  });
}
const recents = async () => ((await magasin("readonly", s => s.getAll())) || []).sort((a, b) => b.ouvert - a.ouvert);
async function memoriser(handle) {
  // même nom mais autre dossier : isSameEntry distingue
  for (const r of await recents()) if (r.nom === handle.name && !(await r.handle.isSameEntry(handle))) await oublier(r.nom);
  await magasin("readwrite", s => s.put({ nom: handle.name, handle, ouvert: Date.now() }));
}
const oublier = nom => magasin("readwrite", s => s.delete(nom));

// ------------------------------------------------------------------ worker Python
let worker = null, suivant = 0;
const attentes = new Map(), progressions = new Map();
function envoyer(msg, transfert = []) {
  if (!worker) {
    worker = new Worker(new URL("./py-worker.js", import.meta.url), { type: "module" });
    worker.onmessage = ({ data }) => {
      if (data.type === "progression") { const f = progressions.get(data.id); if (f) f(data); return; }
      const a = attentes.get(data.id); if (!a) return;
      attentes.delete(data.id);
      data.erreur !== undefined ? a.ko(new Error(data.erreur)) : a.ok(data.resultat);
    };
    worker.onerror = e => { for (const a of attentes.values()) a.ko(new Error(e.message || "erreur du worker")); attentes.clear(); };
  }
  const id = ++suivant;
  return new Promise((ok, ko) => { attentes.set(id, { ok, ko }); worker.postMessage({ ...msg, id }, transfert); });
}

// API de l'interface (mêmes routes que `tpnote web`). Les corrections tournent dans le worker ;
// /api/tache est servi ici à partir des messages de progression.
const taches = new Map();
window.tpnoteApi = async (url, corps) => {
  const u = new URL(url, location.href), chemin = u.pathname.replace(/^.*(\/api\/)/, "$1");
  const q = Object.fromEntries(u.searchParams);
  if (chemin === "/api/tache") return taches.get(q.id);
  if (chemin === "/api/groupe/corriger" || chemin === "/api/sujet/test") {      // longues : suivies comme des tâches
    const tid = "t" + Date.now();
    const etat = { id: tid, fait: 0, total: 0, courant: "", fini: false, erreur: null, resultat: null };
    taches.set(tid, etat);
    const id = suivant + 1;
    progressions.set(id, d => Object.assign(etat, { fait: d.fait, total: d.total, courant: d.courant }));
    envoyer({ type: "requete", methode: "POST", chemin, q, corps })
      .then(r => { etat.resultat = r; }, e => { etat.erreur = e.message; })
      .finally(() => { etat.fini = true; progressions.delete(id); });
    return { tache: tid };
  }
  return envoyer({ type: "requete", methode: corps === undefined ? "GET" : "POST", chemin, q, corps });
};

// ------------------------------------------------------------------ accueil
const accueil = document.createElement("div");
accueil.id = "accueil";
document.body.append(accueil);

async function dessinerAccueil(message = "") {
  const c = compatibilite();
  const rs = c.ok ? await recents() : [];
  accueil.innerHTML = `<div class="carte-accueil">
    <h2>tpnote — correction des TP notés Pascal</h2>
    <p class="petit">Tout se passe dans votre navigateur : les copies et les notes restent dans le dossier choisi sur votre ordinateur,
      rien n'est envoyé sur Internet. Compilation par Free Pascal (WebAssembly) — <a href="differences.html" target="_blank">différences avec fpc</a>.</p>
    ${c.ok ? "" : `<div class="alerte"><b>Navigateur non compatible${c.chromium ? " (version trop ancienne)" : ""}.</b>
      Utilisez <b>Google Chrome</b> ou <b>Microsoft Edge</b> récent (version 137 ou plus) sur ordinateur.
      Firefox et Safari ne permettent pas à une page de modifier un dossier de l'ordinateur.<br>
      <span class="petit">Manque : ${c.manques.map(esc).join(", ")}.</span></div>`}
    ${message ? `<div class="alerte">${esc(message)}</div>` : ""}
    ${c.ok ? `<p><button class="primaire" id="acOuvrir">Ouvrir un dossier…</button></p>
      <ul class="petit">
        <li><b>un dépôt Moodle</b> (dossier « … Dépôt groupe B … » avec un sous-dossier par étudiant) : le site propose de créer un sujet
          et d'importer les copies dans un dossier de travail, <b>sans rien écrire dans le dépôt</b> ;</li>
        <li><b>un atelier tpnote</b> (<code>sujets/</code>, <code>depots/</code>, <code>tpnote.db</code>, le même dossier que la commande <code>tpnote</code>) ;</li>
        <li><b>un dossier vide</b> pour commencer un atelier.</li>
      </ul>
      ${rs.length ? `<h3>Récents</h3><ul class="recents">${rs.map(r => `<li><button data-recent="${esc(r.nom)}">${esc(r.nom)}</button>
        <span class="petit">${new Date(r.ouvert).toLocaleString("fr-FR")}</span> <button class="lien" data-oublier="${esc(r.nom)}" title="Retirer de la liste">✕</button></li>`).join("")}</ul>` : ""}` : ""}
    <p class="petit version">Version ${esc(INFO.version)}${INFO.canal === "preprod" ? ` — <b>préproduction</b> (branche main, pour les tests) · <a href="../">version stable</a>` : INFO.canal === "stable" ? ` · <a href="preprod/">préproduction</a>` : ""}</p>
  </div>`;
  accueil.hidden = false;
  if (!c.ok) return;
  $("#acOuvrir").onclick = async () => {
    let h;
    try { h = await window.showDirectoryPicker({ id: "tpnote-atelier", mode: "readwrite" }); } catch { return; }
    choisir(h);
  };
  accueil.querySelectorAll("[data-recent]").forEach(b => b.onclick = async () => {
    const r = (await recents()).find(x => x.nom === b.dataset.recent);
    if ((await r.handle.requestPermission({ mode: "readwrite" })) !== "granted") return dessinerAccueil("Accès refusé au dossier « " + r.nom + " ».");
    ouvrir(r.handle);
  });
  accueil.querySelectorAll("[data-oublier]").forEach(b => b.onclick = async () => { await oublier(b.dataset.oublier); dessinerAccueil(); });
}

let surveillance = null;
// Nature d'un dossier choisi : atelier tpnote, dépôt Moodle (un sous-dossier par étudiant), vide ou autre.
const COPIE = /_\d+_assign/;
async function nature(h) {
  let atelier = false, copies = 0, autres = 0;
  for await (const [n, e] of h.entries()) {
    if (n === "tpnote.db" || (n === "sujets" && e.kind === "directory")) atelier = true;
    else if (e.kind === "directory" && COPIE.test(n)) copies++;
    else if (!n.startsWith(".") && n !== "depots") autres++;
  }
  if (copies) return { type: "depot", copies, restes: atelier };      // un dépôt prime (même si un atelier y a été créé par erreur)
  if (atelier) return { type: "atelier" };
  return { type: autres ? "autre" : "vide" };
}

async function choisir(handle) {
  let n;
  try { n = await nature(handle); } catch (e) { return dessinerAccueil("Lecture impossible : " + e.message); }
  if (n.type === "depot") return dessinerDepot(handle, n);
  if (n.type === "autre") return dessinerAutre(handle);
  return ouvrir(handle);
}

function dessinerAutre(handle) {
  accueil.innerHTML = `<div class="carte-accueil"><h2>« ${esc(handle.name)} » n'est pas un atelier tpnote</h2>
    <p>Ce dossier ne contient ni <code>tpnote.db</code> ni <code>sujets/</code>, et aucune copie Moodle
      (sous-dossiers « Prénom NOM_1234567_assignsubmission_file »).</p>
    <p>Pour corriger un dépôt Moodle, ouvrez le dossier du dépôt lui-même. Pour commencer un atelier, choisissez un dossier vide.
      Vous pouvez aussi créer un atelier ici : le site y ajoutera <code>sujets/</code>, <code>depots/</code> et <code>tpnote.db</code>.</p>
    <p><button class="primaire" id="auAutre">Choisir un autre dossier…</button> <button id="auIci">Créer l'atelier ici</button>
      <button class="lien" id="auRetour">Retour</button></p></div>`;
  $("#auAutre").onclick = async () => { try { choisir(await showDirectoryPicker({ id: "tpnote-atelier", mode: "readwrite" })); } catch {} };
  $("#auIci").onclick = () => ouvrir(handle);
  $("#auRetour").onclick = () => dessinerAccueil();
}

// Dépôt Moodle ouvert directement : on ne touche pas au dépôt ; on crée un sujet (sans tests) dans un
// dossier de travail choisi à part, on y importe les copies puis on les compile toutes.
function dessinerDepot(depot, n) {
  const groupe = (depot.name.match(/groupe\s*([A-Za-z0-9]+)/i) || [])[1] || "A";
  const annee = (depot.name.match(/20\d\d/) || [""])[0];
  accueil.innerHTML = `<div class="carte-accueil"><h2>Dépôt Moodle : ${n.copies} copie(s)</h2>
    <p class="petit">« ${esc(depot.name)} » contient les copies des étudiants. Le site n'écrit <b>rien</b> dans ce dossier :
      les copies sont importées (copiées) dans un <b>dossier de travail</b> que vous choisissez, avec le sujet et les notes.</p>
    ${n.restes ? `<div class="alerte petit">Une ouverture précédente a créé <code>tpnote.db</code>, <code>sujets/</code> et <code>depots/</code>
      dans ce dépôt. Ils ne servent pas : vous pouvez les supprimer.</div>` : ""}
    <form id="fDepot" class="grille">
      <label>Titre du sujet <input id="dTitre" value="TP noté${annee ? " " + esc(annee) : ""}" required></label>
      <label>Groupe <input id="dGroupe" value="${esc(groupe)}" required pattern="[A-Za-z0-9_.\\-]+" style="width:80px"></label>
      <label>Nombre d'exercices <input id="dNb" type="number" min="1" max="9" value="2" style="width:60px"></label>
      <div id="dExos"></div>
      <p class="petit">Sans tests : chaque copie est compilée, puis vous saisissez commentaires et notes. Chaque fichier est rattaché à un exercice
        par son nom (« exo1 », « ex2 », « Exercice 1 »…), sinon par un mot-clé de son code (facultatif, ex. le nom de la fonction demandée),
        sinon par élimination. Des tests pourront être ajoutés ensuite au sujet.</p>
      <p><button class="primaire" id="dOk">Choisir le dossier de travail et importer…</button> <button type="button" class="lien" id="dRetour">Retour</button></p>
      <p class="petit">Dossier de travail : un dossier vide (créez-le dans la fenêtre de choix, par ex. « Correction TP groupe ${esc(groupe)} »)
        ou un atelier existant. Pas à l'intérieur du dépôt.</p>
      <div id="dMsg"></div>
    </form></div>`;
  const lignes = () => {
    const k = Math.max(1, Math.min(9, +$("#dNb").value || 1)), anciens = [...document.querySelectorAll("#dExos .exo")];
    $("#dExos").innerHTML = Array.from({ length: k }, (_, i) => `<div class="exo ligne">Exercice ${i + 1}
      <input class="t" placeholder="intitulé (facultatif)" value="${esc(anciens[i]?.querySelector(".t").value || "")}">
      <input class="m" placeholder="mots-clés du code, ex. SommeChiffresPairs (facultatif)" value="${esc(anciens[i]?.querySelector(".m").value || "")}" style="flex:1"></div>`).join("");
  };
  lignes(); $("#dNb").oninput = lignes;
  $("#dRetour").onclick = () => dessinerAccueil();
  $("#fDepot").onsubmit = async ev => {
    ev.preventDefault();
    const msg = t => { $("#dMsg").innerHTML = t ? `<div class="alerte">${esc(t)}</div>` : ""; };
    let atelier;
    try { atelier = await showDirectoryPicker({ id: "tpnote-atelier", mode: "readwrite" }); } catch { return; }
    if (await atelier.isSameEntry(depot) || (await depot.resolve(atelier)) !== null)
      return msg("Choisissez un dossier de travail en dehors du dépôt.");
    const na = await nature(atelier);
    if (na.type === "depot" || na.type === "autre") return msg(`« ${atelier.name} » n'est ni vide ni un atelier tpnote : choisissez ou créez un dossier vide.`);
    const exercices = [...document.querySelectorAll("#dExos .exo")].map(d => ({ titre: d.querySelector(".t").value, mots_cles: d.querySelector(".m").value }));
    const titre = $("#dTitre").value, g = $("#dGroupe").value.trim();
    if (!await ouvrir(atelier, false)) return;
    let sujets = [];
    try { sujets = await tpnoteApi("/api/sujets"); } catch {}
    if (!sujets.length) return importerDepot(depot, { titre, exercices }, g);
    dessinerAjoutDepot(depot, atelier, sujets, { titre, exercices }, g);
  };
}

// L'atelier choisi contient déjà un ou des sujets : on propose d'y ajouter ce dépôt comme un autre groupe
// (même sujet, mêmes tests), et de nommer à ce moment les groupes existants et le nouveau.
function dessinerAjoutDepot(depot, atelier, sujets, nouveau, g) {
  accueil.hidden = false;
  const avecGroupes = sujets.filter(s => s.groupes.length), defaut = (avecGroupes[0] || sujets[0]).id;
  accueil.innerHTML = `<div class="carte-accueil"><h2>Ajouter « ${esc(depot.name)} » à « ${esc(atelier.name)} »</h2>
    <form id="fAjout" class="grille">
      <p class="petit">Plusieurs groupes d'un même sujet partagent les exercices et les tests : un test ajouté ou corrigé est relancé sur les copies de tous les groupes.</p>
      ${sujets.map(s => `<label class="ligne"><input type="radio" name="aSujet" value="${esc(s.id)}" ${s.id === defaut ? "checked" : ""} style="width:auto">
        <b>${esc(s.titre)}</b> <span class="petit">(${s.groupes.length ? s.groupes.map(x => esc(x.nom)).join(", ") : "aucun groupe"})</span></label>`).join("")}
      <label class="ligne"><input type="radio" name="aSujet" value="" style="width:auto"> nouveau sujet « ${esc(nouveau.titre)} »</label>
      <div id="aGroupes"></div>
      <label>Nom de ce groupe <input id="aGroupe" value="${esc(g)}" required pattern="[A-Za-z0-9_.\\-]+" style="width:160px"></label>
      <p><button class="primaire" id="aOk">Importer ce groupe</button> <button type="button" class="lien" id="aRetour">Retour</button></p>
      <div id="aMsg"></div>
    </form></div>`;
  const choix = () => (document.querySelector("[name=aSujet]:checked") || {}).value;
  const maj = () => { etat.sujets = sujets; choix() ? dessinerRenommages($("#aGroupes"), choix()) : ($("#aGroupes").innerHTML = ""); };
  document.querySelectorAll("[name=aSujet]").forEach(r => r.onchange = maj); maj();
  $("#aRetour").onclick = () => dessinerAccueil();
  $("#fAjout").onsubmit = async ev => {
    ev.preventDefault();
    const sujet = choix(), groupe = $("#aGroupe").value.trim();
    try {
      if (sujet) {
        // noms après renommage, sans tenir compte de la casse (même dossier sur macOS / Windows)
        const finaux = [...document.querySelectorAll("#aGroupes [data-groupe]")].map(i => i.value.trim().toLowerCase());
        if (finaux.includes(groupe.toLowerCase()))
          throw new Error(`le groupe « ${groupe} » existe déjà pour ce sujet (casse comprise) : donnez un autre nom à l'un des deux`);
        await appliquerRenommages($("#aGroupes"), sujet);
      }
      accueil.hidden = true;
      await importerDepot(depot, sujet ? { sujet } : nouveau, groupe);
    } catch (e) { accueil.hidden = false; $("#aMsg").innerHTML = `<div class="alerte">${esc(e.message)}</div>`; }
  };
}

async function importerDepot(depot, quoi, g) {
  try {
    const sujet = quoi.sujet || (await tpnoteApi("/api/sujet/rapide", { titre: quoi.titre, exercices: quoi.exercices })).sujet;
    const r = await tpnoteApi("/api/groupe/importer", { sujet, groupe: g, source: depot });
    history.replaceState(null, "", "#" + new URLSearchParams({ sujet, groupe: g }));
    window.dispatchEvent(new Event("tpnote-pret"));
    toast(`${r.etudiants} copie(s) importée(s) : compilation…`);
    setTimeout(() => corriger(null), 500);
  } catch (e) { toast("Erreur : " + e.message); window.dispatchEvent(new Event("tpnote-pret")); throw e; }
}

async function ouvrir(handle, pret = true) {
  accueil.innerHTML = `<div class="carte-accueil"><h2>Ouverture de « ${esc(handle.name)} »…</h2>
    <p class="petit">Premier chargement : Python et Free Pascal (~20 Mo, gardés ensuite en cache par le navigateur).</p></div>`;
  try {
    const info = await envoyer({ type: "ouvrir", handle });
    await memoriser(handle);
    accueil.hidden = true;
    $("#nomDossier").textContent = handle.name;
    if (pret) {
      if (!info.sujets.length) proposerDemo();
      window.dispatchEvent(new Event("tpnote-pret"));
    }
    // modifications faites ailleurs (CLI, autre onglet) : rechargement automatique
    clearInterval(surveillance);
    surveillance = setInterval(async () => {
      if (document.hidden || document.querySelector("dialog[open]") || $("#btCorriger").disabled) return;
      try { if ((await envoyer({ type: "verifier" })).externe) { window.dispatchEvent(new Event("tpnote-pret")); toast("Dossier modifié ailleurs (CLI ?) : rechargé"); } } catch {}
    }, 4000);
    return true;
  } catch (e) {
    dessinerAccueil("Impossible d'ouvrir le dossier : " + e.message);
    return false;
  }
}

function proposerDemo() {
  const l = $("#liste");
  const b = document.createElement("div");
  b.className = "vide";
  b.innerHTML = `Ce dossier ne contient aucun sujet. Créez-en un avec « Sujets… » (sans tests au départ),
    ou <button id="btDemo">ajoutez le sujet de démonstration</button>.`;
  setTimeout(() => { l.prepend(b); $("#btDemo").onclick = async () => {
    try { await envoyer({ type: "demo" }); window.dispatchEvent(new Event("tpnote-pret")); } catch (e) { toast("Erreur : " + e.message); }
  }; }, 300);
}

function toast(m) { const t = $("#toast"); t.textContent = m; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 2600); }

// ------------------------------------------------------------------ en-tête et import
const h1 = document.querySelector("header h1");
h1.insertAdjacentHTML("afterend", `<button class="lien" id="btDossier" title="Changer de dossier">📁 <span id="nomDossier"></span></button>
  ${INFO.canal === "preprod" ? `<span class="badge b-att" title="Version de test (branche main)">préprod</span>` : ""}
  <a class="petit" href="differences.html" target="_blank" title="Free Pascal WebAssembly : différences avec fpc natif">≠ fpc</a>`);
$("#btDossier").onclick = () => { clearInterval(surveillance); dessinerAccueil(); };

$("#impChemin").hidden = true; $("#impChemin").required = false; $("#impNav").hidden = false;
const choisi = (src, txt) => { window.tpnoteSourceImport = src; $("#impChoix").textContent = txt; };
$("#btImporter").addEventListener("click", () => choisi(null, "aucun choix"));
const groupeDuNom = n => (n.match(/groupe\s*([A-Za-z0-9]+)/i) || [])[1] || "";
$("#impDossier").onclick = async () => { try { const h = await showDirectoryPicker({ id: "tpnote-depot" }); choisi(h, "📁 " + h.name);
  if (!$("#impGroupe").value.trim()) $("#impGroupe").value = groupeDuNom(h.name); } catch {} };
$("#impZip").onclick = async () => {
  try { const [h] = await showOpenFilePicker({ id: "tpnote-depot", types: [{ description: "Archive zip", accept: { "application/zip": [".zip"] } }] });
    const f = await h.getFile(); choisi(f, "🗜 " + f.name); } catch {}
};

dessinerAccueil();
window.tpnoteTest = { ouvrir, envoyer, choisir, nature, dessinerAjoutDepot };   // tests automatiques (tests/site)

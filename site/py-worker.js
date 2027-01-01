// Worker principal du site : Python (Pyodide) + tpnote + Free Pascal WebAssembly.
// Le dossier de l'atelier (choisi par l'utilisateur) est monté en /atelier (File System Access API).
import { loadPyodide } from "./pyodide/pyodide.mjs";
import * as pascal from "./pascal.js";

const RACINE = "/atelier";
let py, nav, monte = null, dossier = null, signature = null;

async function demarrer() {
  const [p] = await Promise.all([
    loadPyodide({ indexURL: new URL("./pyodide/", import.meta.url).href }),
    pascal.initialiser(new URL("./fpc/", import.meta.url).href),
  ]);
  py = p;
  globalThis.tpnotePascal = { compiler: pascal.compiler, executer: pascal.executer };
  const zip = await (await fetch(new URL("./tpnote.zip", import.meta.url))).arrayBuffer();
  py.unpackArchive(zip, "zip", { extractDir: "/lib/tpnote_site" });
  py.runPython("import sys; sys.path.insert(0, '/lib/tpnote_site')");
  nav = py.pyimport("tpnote.navigateur");
}
const pret = demarrer();

// --------------------------------------------------------- dossier local
// Signature des fichiers partagés avec la CLI : si elle change, quelqu'un d'autre a écrit
// dans le dossier (CLI, autre onglet) et on remonte le dossier avant de lire ou d'écrire
// (sinon syncfs() réécrirait sur le disque des versions périmées).
// Surveillés : tpnote.db et sujets/ avant chaque requête (peu de fichiers) ; depots/ en entier
// (toutes les copies) seulement avant une écriture et lors de la vérification périodique.
async function parcourir(h, chemin, parties) {
  for await (const [nom, e] of h.entries()) {
    if (e.kind === "directory") { if (nom !== "__pycache__") await parcourir(e, `${chemin}${nom}/`, parties); continue; }
    const f = await e.getFile();
    parties.push(`${chemin}${nom}:${f.size}:${f.lastModified}`);
  }
}
async function signatureDe(dossiers) {
  const parties = [];
  for (const d of dossiers) {
    if (d === "tpnote.db") {
      try { const f = await (await dossier.getFileHandle(d)).getFile(); parties.push(`${d}:${f.size}:${f.lastModified}`); }
      catch { parties.push(d + ":absent"); }
      continue;
    }
    try { await parcourir(await dossier.getDirectoryHandle(d), d + "/", parties); } catch { parties.push(d + ":absent"); }
  }
  return parties.sort().join("|");
}
const lireSignature = async () => ({ legere: await signatureDe(["tpnote.db", "sujets"]), depots: await signatureDe(["depots"]) });

async function monter() {
  if (monte) { nav.fermer(); py.FS.unmount(RACINE); monte = null; }
  try { py.FS.mkdir(RACINE); } catch {}
  monte = await py.mountNativeFS(RACINE, dossier);
  const info = JSON.parse(nav.ouvrir(RACINE));
  await monte.syncfs();                    // crée sujets/, depots/, tpnote.db si besoin
  signature = await lireSignature();
  return info;
}

async function rechargerSiExterne(complet = true) {
  const legere = await signatureDe(["tpnote.db", "sujets"]);
  const depots = complet ? await signatureDe(["depots"]) : signature.depots;
  if (legere === signature.legere && depots === signature.depots) return false;
  await monter();
  return true;
}

async function enregistrer() {
  await monte.syncfs();
  signature = await lireSignature();
}

// --------------------------------------------------------- copies de fichiers choisis dans la page
async function copierDossier(handle, dest) {
  py.FS.mkdirTree(dest);
  for await (const [nom, h] of handle.entries()) {
    if (h.kind === "directory") await copierDossier(h, `${dest}/${nom}`);
    else py.FS.writeFile(`${dest}/${nom}`, new Uint8Array(await (await h.getFile()).arrayBuffer()));
  }
}
let compteur = 0;
async function versTmp(source) {
  const dest = `/tmp/import_${++compteur}`;
  py.FS.mkdirTree(dest);
  if (source.kind === "directory") { await copierDossier(source, `${dest}/${source.name}`); return `${dest}/${source.name}`; }
  py.FS.writeFile(`${dest}/${source.name}`, new Uint8Array(await source.arrayBuffer()));
  return `${dest}/${source.name}`;
}

// --------------------------------------------------------- requêtes (une à la fois)
let file_ = Promise.resolve();
function enFile(f) { const p = file_.then(f, f); file_ = p.catch(() => {}); return p; }

async function traiter({ type, ...m }) {
  await pret;
  if (type === "ouvrir") { dossier = m.handle; return await monter(); }
  if (type === "verifier") return monte ? { externe: await rechargerSiExterne() } : { externe: false };
  if (type === "demo") {
    await rechargerSiExterne();
    const base = new URL("./demo/", import.meta.url);
    const liste = await (await fetch(new URL("fichiers.json", base))).json();
    for (const f of liste) {
      const chemin = `/tmp/demo/${f}`;
      py.FS.mkdirTree(chemin.slice(0, chemin.lastIndexOf("/")));
      py.FS.writeFile(chemin, new Uint8Array(await (await fetch(new URL(f, base))).arrayBuffer()));
    }
    const r = nav.demo(RACINE, "/tmp/demo");
    await enregistrer();
    return { dossier: r };
  }
  if (type === "requete") {
    if (!monte) throw new Error("aucun dossier ouvert");
    await rechargerSiExterne(m.methode === "POST");     // écriture : vérification complète (syncfs)
    const corps = m.corps ? { ...m.corps } : null;
    if (corps && corps.source) { corps.chemin = await versTmp(corps.source); delete corps.source; }
    const prog = (fait, total, courant) => postMessage({ type: "progression", id: m.id, fait, total, courant });
    const r = await nav.requete.callPromising(m.methode, m.chemin, JSON.stringify(m.q || {}),
                                               JSON.stringify(corps || {}), prog);
    if (m.methode === "POST") await enregistrer();
    return JSON.parse(r);
  }
  throw new Error("message inconnu : " + type);
}

onmessage = ({ data }) => enFile(() => traiter(data))
  .then(resultat => postMessage({ id: data.id, resultat }))
  .catch(e => postMessage({ id: data.id, erreur: nettoyer(e) }));

function nettoyer(e) {
  const m = String(e && e.message || e);
  // exception Python : garder la dernière ligne (« KeyError: 'sujet inconnu …' »)
  const l = m.trim().split("\n").pop();
  return l.replace(/^\w+(Error|Exception): /, "").replace(/^'(.*)'$/, "$1");
}

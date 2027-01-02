// Test de bout en bout du site statique dans Chrome (headless) :
// import d'un dépôt, compilation/tests en WebAssembly, puis synchronisation avec la CLI Python
// (même dossier : le dossier d'atelier est dans l'OPFS du navigateur, recopié sur disque pour la CLI).
//   node tests/site/e2e.mjs <dossier du site construit>   (CHROME=/chemin/chrome si besoin)
import puppeteer from "puppeteer-core";
import { createServer } from "node:http";
import { readFileSync, writeFileSync, mkdirSync, rmSync, existsSync } from "node:fs";
import { join, extname, dirname } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const SITE = process.argv[2];
const RACINE = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const SOL = join(RACINE, "exemple/sujets/demo/solutions");
const FAC = readFileSync(join(SOL, "factorielle.pas"), "latin1"), VOY = readFileSync(join(SOL, "voyelles.pas"), "latin1");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".wasm": "application/wasm", ".json": "application/json" };
const srv = createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (p.endsWith("/")) p += "index.html";
  const f = join(SITE, p);
  if (!existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": TYPES[extname(f)] || "application/octet-stream" });
  res.end(readFileSync(f));
}).listen(0);
const url = `http://127.0.0.1:${srv.address().port}/`;
const echecs = [];
const verifier = (cond, msg) => { console.log((cond ? "ok   " : "ÉCHEC ") + msg); if (!cond) echecs.push(msg); };

const navigateur = await puppeteer.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
try {
  const page = await navigateur.newPage();
  page.on("console", m => { if (m.type() === "error") console.log("[console]", m.text()); });
  page.on("pageerror", e => console.log("[page]", e.message));
  await page.goto(url);
  verifier(await page.waitForSelector("#acOuvrir", { timeout: 15000 }).then(() => true, () => false), "accueil : bouton « Ouvrir un dossier » (navigateur compatible)");

  const depot = {
    "Alice MARTIN_1_assignsubmission_file/exo1.pas": FAC,
    "Alice MARTIN_1_assignsubmission_file/exo2.pas": VOY,
    "Bob DURAND_2_assignsubmission_file/ex1.pas": FAC.replace("r := 1;", "r := 1"),          // ne compile pas
    "Bob DURAND_2_assignsubmission_file/exo2.pas": VOY.replace(", 'Y'", ""),                  // variante
    "Chloé PETIT_3_assignsubmission_file/exo1.pas": FAC.replace("for i := 2 to n do", "uses_crt_marker").replace("program factorielle;", "program factorielle;\nuses crt;").replace("uses_crt_marker", "for i := 2 to n do"),
    "Chloé PETIT_3_assignsubmission_file/exo2.pas": VOY.replace("nb := nb + 1;", "while true do nb := nb;"),   // boucle infinie
  };
  const t0 = Date.now();
  const r = await page.evaluate(async depot => {
    const racine = await navigator.storage.getDirectory();
    for (const n of ["atelier", "depot"]) await racine.removeEntry(n, { recursive: true }).catch(() => {});
    const atelier = await racine.getDirectoryHandle("atelier", { create: true });
    const dep = await racine.getDirectoryHandle("depot", { create: true });
    for (const [chemin, txt] of Object.entries(depot)) {
      const [d, f] = chemin.split("/");
      const dh = await dep.getDirectoryHandle(d, { create: true });
      const w = await (await dh.getFileHandle(f, { create: true })).createWritable();
      await w.write(new Uint8Array([...txt].map(c => c.charCodeAt(0)))); await w.close();
    }
    const pret = new Promise(ok => addEventListener("tpnote-pret", ok, { once: true }));
    await tpnoteTest.ouvrir(atelier); await pret;
    await tpnoteTest.envoyer({ type: "demo" });
    const verif = await tpnoteApi("/api/sujet/verifier", { sujet: "demo" });
    const imp = await tpnoteApi("/api/groupe/importer", { sujet: "demo", groupe: "C", source: dep });
    const { tache } = await tpnoteApi("/api/groupe/corriger", { sujet: "demo", groupe: "C" });
    let t; do { await new Promise(r => setTimeout(r, 200)); t = await tpnoteApi(`/api/tache?id=${tache}`); } while (!t.fini);
    const tab = await tpnoteApi("/api/groupe?sujet=demo&groupe=C");
    const chloe = tab.etudiants.find(l => l.nom === "PETIT");
    const det = await tpnoteApi(`/api/etudiant?id=${chloe.id}`);
    return { verif, imp, t, tab, det };
  }, depot);
  console.log(`(import + correction : ${((Date.now() - t0) / 1000).toFixed(1)} s)`);
  verifier(r.verif.ok, "sujet demo vérifié sur ses solutions : " + r.verif.exercices.map(e => e.tests).join(", "));
  verifier(r.imp.etudiants === 3 && r.t.erreur === null && r.t.resultat.corriges === 3, "import et correction de 3 copies");
  const L = n => r.tab.etudiants.find(l => l.nom === n);
  verifier(L("MARTIN").exos.exo1.tests_ok === 7 && L("MARTIN").exos.exo2.tests_ok === 6, "Alice : tous les tests OK");
  verifier(!L("DURAND").exos.exo1.compile && L("DURAND").exos.exo1.compilation === 0, "Bob : exo1 ne compile pas");
  const tests2 = JSON.stringify(r.det);
  verifier(L("DURAND").remarques_auto.includes("y non compté"), "Bob : variante signalée dans les remarques");
  verifier(L("PETIT").exos.exo1.compile && L("PETIT").exos.exo1.tests_ok === 7, "Chloé : « uses crt » compile et passe les tests");

  verifier(L("PETIT").exos.exo2.tests_echoues.includes("« Bonjour le monde »") && tests2.includes("timeout ; sortie : 'Phrase : '"),
           "Chloé : boucle infinie arrêtée au bout du timeout, sortie partielle conservée");

  // ---- synchronisation : la CLI lit le dossier écrit par le site, puis le site relit ce qu'écrit la CLI
  const fichiers = await page.evaluate(async () => {
    const out = {};
    async function lire(h, p) { for await (const [n, e] of h.entries()) {
      if (e.kind === "directory") await lire(e, p + n + "/");
      else out[p + n] = btoa(String.fromCharCode(...new Uint8Array(await (await e.getFile()).arrayBuffer()))); } }
    await lire(await (await navigator.storage.getDirectory()).getDirectoryHandle("atelier"), "");
    return out;
  });
  const disque = "/tmp/tpnote_e2e_atelier";
  rmSync(disque, { recursive: true, force: true });
  for (const [p, b] of Object.entries(fichiers)) { mkdirSync(dirname(join(disque, p)), { recursive: true }); writeFileSync(join(disque, p), Buffer.from(b, "base64")); }
  const py = (code) => execFileSync("python3", ["-c", `import sys, json; sys.path.insert(0, ${JSON.stringify(RACINE)})\nfrom tpnote.service import Atelier\nat = Atelier(${JSON.stringify(disque)})\n` + code], { encoding: "utf8" });
  const vuCli = JSON.parse(py(`print(json.dumps(at.tableau_groupe("demo", "C"), default=str))`));
  verifier(JSON.stringify(vuCli.etudiants.map(l => [l.nom, l.exos.exo1.tests_ok, l.exos.exo2.tests_ok])) ===
           JSON.stringify(r.tab.etudiants.map(l => [l.nom, l.exos.exo1.tests_ok, l.exos.exo2.tests_ok])), "la CLI lit les résultats écrits par le site");
  py(`i = [l for l in at.tableau_groupe("demo", "C")["etudiants"] if l["nom"] == "MARTIN"][0]["id"]\nat.evaluer(i, "exo1", qualite=7, commentaire="vu par la CLI", auteur="llm")`);
  const db = readFileSync(join(disque, "tpnote.db")).toString("base64");
  const apres = await page.evaluate(async b64 => {
    await new Promise(r => setTimeout(r, 1100));          // horodatage différent
    const at = await (await navigator.storage.getDirectory()).getDirectoryHandle("atelier");
    const w = await (await at.getFileHandle("tpnote.db")).createWritable();
    await w.write(Uint8Array.from(atob(b64), c => c.charCodeAt(0))); await w.close();
    const v = await tpnoteTest.envoyer({ type: "verifier" });
    const tab = await tpnoteApi("/api/groupe?sujet=demo&groupe=C");
    const al = tab.etudiants.find(l => l.nom === "MARTIN");
    await tpnoteApi("/api/etudiant", { id: al.id, penalite: 0.5 });
    // copie modifiée dans depots/ (par la CLI ou à la main) : détectée aussi
    await new Promise(r => setTimeout(r, 1100));
    const dep = await (await (await (await at.getDirectoryHandle("depots")).getDirectoryHandle("demo")).getDirectoryHandle("C"))
      .getDirectoryHandle("Alice MARTIN_1_assignsubmission_file");
    const w2 = await (await dep.getFileHandle("exo1.pas")).createWritable(); await w2.write("program vide; begin end."); await w2.close();
    const v2 = await tpnoteTest.envoyer({ type: "verifier" });
    return { externe: v.externe, exo1: al.exos.exo1, externeDepots: v2.externe };
  }, db);
  verifier(apres.externe && apres.exo1.qualite === 7 && apres.exo1.commentaire === "vu par la CLI" && apres.exo1.auteur === "llm",
           "le site recharge une modification faite par la CLI");
  verifier(apres.externeDepots, "le site détecte une copie modifiée dans depots/");

  // ---- dépôt Moodle ouvert directement (années passées : pas de sujet, noms libres, .o et exécutables)
  const brut = await page.evaluate(async (fac, voy) => {
    const racine = await navigator.storage.getDirectory();
    await racine.removeEntry("depotB", { recursive: true }).catch(() => {});
    const dep = await racine.getDirectoryHandle("depotB", { create: true });
    const ecrire = async (d, f, contenu) => { const dh = await dep.getDirectoryHandle(d, { create: true });
      const w = await (await dh.getFileHandle(f, { create: true })).createWritable(); await w.write(contenu); await w.close(); };
    await ecrire("Alice MARTIN_1000001_assignsubmission_file", "amartin_ex1.pas", fac);
    await ecrire("Alice MARTIN_1000001_assignsubmission_file", "amartin_ex1.o", new Uint8Array([0xcf, 0xfa, 0xed, 0xfe, 0, 0]));
    await ecrire("Alice MARTIN_1000001_assignsubmission_file", "amartin_ex1", new Uint8Array([0xcf, 0xfa, 0xed, 0xfe, 0, 0, 0]));
    await ecrire("Alice MARTIN_1000001_assignsubmission_file", "Exercice 2 amartin.pas", voy);
    await ecrire("Bob DURAND_1000002_assignsubmission_file", "exam.pas", fac.replaceAll("fact", "calc"));
    await ecrire("Bob DURAND_1000002_assignsubmission_file", "exo2bdurand.pas", voy);
    const natureDepot = await tpnoteTest.nature(dep);
    const natureAtelier = await tpnoteTest.nature(await racine.getDirectoryHandle("atelier"));
    await tpnoteTest.choisir(dep);
    const ecran = !!document.querySelector("#dOk") && document.querySelector("#dGroupe").value;
    const avant = []; for await (const [n] of dep.entries()) avant.push(n);
    // suite du parcours « Choisir le dossier de travail et importer » (sans la fenêtre de choix)
    const { sujet } = await tpnoteApi("/api/sujet/rapide", { titre: "TP noté 2025", exercices: [{}, { mots_cles: "nbVoyelles" }] });
    const imp = await tpnoteApi("/api/groupe/importer", { sujet, groupe: "B", source: dep });
    const { tache } = await tpnoteApi("/api/groupe/corriger", { sujet, groupe: "B" });
    let t; do { await new Promise(r => setTimeout(r, 200)); t = await tpnoteApi(`/api/tache?id=${tache}`); } while (!t.fini);
    const tab = await tpnoteApi(`/api/groupe?sujet=${sujet}&groupe=B`);
    const apres = []; for await (const [n] of dep.entries()) apres.push(n);
    return { natureDepot, natureAtelier, ecran, sujet, imp, tab, inchange: avant.sort().join() === apres.sort().join() };
  }, FAC, VOY);
  verifier(brut.natureDepot.type === "depot" && brut.natureDepot.copies === 2 && brut.natureAtelier.type === "atelier",
           "dépôt Moodle et atelier reconnus à l'ouverture");
  verifier(brut.ecran === "A", "écran « Dépôt Moodle » affiché (formulaire sujet + groupe)");
  verifier(brut.imp.etudiants === 2 && brut.tab.etudiants.every(l => l.exos.exo1.compile && l.exos.exo2.compile && l.exos.exo1.tests_total === 0),
           "sujet sans tests : les 2 copies sont importées et compilées (exercices reconnus par nom, mot-clé ou élimination)");
  verifier(brut.tab.etudiants.find(l => l.nom === "DURAND").remarques_auto.includes("élimination"), "fichier sans numéro rattaché par élimination");
  verifier(brut.inchange, "rien n'est écrit dans le dépôt");

  // ---- test ajouté pendant la correction, depuis l'interface : relancé seul sur toutes les copies
  const aj = await page.evaluate(async sujet => {
    const q = s => document.querySelector(s);
    await ouvrirTests("exo1", sujet);
    const vide = q("#tListe").textContent.includes("Aucun test");
    q("#tType").value = "execution"; q("#tType").dispatchEvent(new Event("change"));
    const champsVisibles = !q('[data-pour="execution"]').hidden && q('[data-pour="unitaire"]').hidden;
    q("#tNom").value = "5! = 120"; q("#tEntree").value = "5"; q("#tAttendus").value = "120";
    q("#tOk").click();
    for (let i = 0; i < 300 && !q("#tListe").textContent.includes("5! = 120"); i++) await new Promise(r => setTimeout(r, 200));
    const tab = await tpnoteApi(`/api/groupe?sujet=${sujet}&groupe=B`);
    const defs = await tpnoteApi(`/api/sujet/tests?sujet=${sujet}`);
    q("#dlgTests").close();
    return { vide, champsVisibles, tab, defs, etat: q("#tEtat").textContent };
  }, brut.sujet);
  verifier(aj.vide && aj.champsVisibles, "fenêtre « Tests » : exercice sans test, champs du type choisi");
  verifier(aj.defs.exercices[0].execution.length === 1 && aj.defs.exercices[0].ajustes.includes("execution") &&
           aj.tab.etudiants.every(l => l.exos.exo1.tests_total === 1 && l.exos.exo1.tests_ok === 1 && l.exos.exo2.tests_total === 0) &&
           !aj.etat.includes("Erreur"), "test ajouté depuis l'interface, relancé sur toutes les copies de exo1 seulement " + aj.etat);

  // ---- second dépôt Moodle ajouté au même sujet ; les groupes sont nommés à ce moment-là
  const deux = await page.evaluate(async (fac, voy, sujet) => {
    const q = s => document.querySelector(s), attendre = ms => new Promise(r => setTimeout(r, ms));
    const racine = await navigator.storage.getDirectory();
    await racine.removeEntry("depotC", { recursive: true }).catch(() => {});
    const dep = await racine.getDirectoryHandle("depotC", { create: true });
    for (const [d, f, c] of [["Eve NOEL_1000003_assignsubmission_file", "tp_ex1.pas", fac], ["Eve NOEL_1000003_assignsubmission_file", "tp_ex2.pas", voy],
                             ["Yan ROUX_1000004_assignsubmission_file", "exo1.pas", fac]]) {
      const w = await (await (await dep.getDirectoryHandle(d, { create: true })).getFileHandle(f, { create: true })).createWritable();
      await w.write(c); await w.close();
    }
    tpnoteTest.dessinerAjoutDepot(dep, await racine.getDirectoryHandle("atelier"), await tpnoteApi("/api/sujets"), { titre: "autre", exercices: [{}] }, "");
    q(`[name=aSujet][value="${sujet}"]`).checked = true; q(`[name=aSujet][value="${sujet}"]`).dispatchEvent(new Event("change"));
    const renommable = !!q('#aGroupes [data-groupe="B"]');
    q("#aGroupe").value = "b";                                           // même nom (casse près) sans renommer : refusé
    q("#fAjout").requestSubmit(); await attendre(300);
    const refus = q("#aMsg").textContent;
    q('#aGroupes [data-groupe="B"]').value = "C"; q("#aGroupe").value = "c";  // collision avec un nom renommé : refusé avant tout renommage
    q("#fAjout").requestSubmit(); await attendre(300);
    const refus2 = q("#aMsg").textContent.includes("existe déjà") && (await tpnoteApi("/api/sujets")).find(s => s.id === sujet).groupes.some(g => g.nom === "B");
    q('#aGroupes [data-groupe="B"]').value = "groupe_B"; q("#aGroupe").value = "groupe_C";
    q("#fAjout").requestSubmit();
    let tab;
    for (let i = 0; i < 300; i++) { await attendre(300);
      try { tab = await tpnoteApi(`/api/groupe?sujet=${sujet}&groupe=groupe_C`); if (tab.etudiants.every(l => l.exos.exo1.compile)) break; } catch {} }
    const groupes = (await tpnoteApi("/api/sujets")).find(s => s.id === sujet).groupes.map(g => `${g.nom}:${g.etudiants}`).join(",");
    const ancien = await tpnoteApi(`/api/groupe?sujet=${sujet}&groupe=groupe_B`);
    return { renommable, refus, refus2, groupes, tab, ancien };
  }, FAC, VOY, brut.sujet);
  verifier(deux.renommable && deux.refus.includes("existe déjà") && deux.refus2, "2e dépôt : groupe existant renommable, nom en double refusé (casse comprise, renommages compris)");
  verifier(deux.groupes === "groupe_B:2,groupe_C:2", "2e dépôt ajouté au même sujet, premier groupe renommé : " + deux.groupes);
  verifier(deux.tab.etudiants.length === 2 && deux.tab.etudiants.every(l => l.exos.exo1.compile && l.exos.exo1.tests_total === 1),
           "nouveau groupe compilé avec les tests ajustés du sujet");
  verifier(deux.ancien.etudiants.length === 2 && deux.ancien.etudiants.every(l => l.exos.exo1.tests_total === 1), "groupe renommé : copies et résultats conservés");
} finally {
  await navigateur.close(); srv.close();
}
if (echecs.length) { console.log(`\n${echecs.length} échec(s)`); process.exit(1); }
console.log("\ntout est OK");

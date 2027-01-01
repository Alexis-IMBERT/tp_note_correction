// Free Pascal dans le navigateur : compilateur FPC compilé en WebAssembly (wasm32-wasip1)
// exécuté avec browser_wasi_shim sur un système de fichiers en mémoire.
import { WASI, File, Directory, PreopenDirectory, OpenFile, ConsoleStdout } from "./vendor/browser_wasi_shim/index.js";

let compilo = null;      // WebAssembly.Module du compilateur
let unites = null;       // Directory : /unites/{rtl,rtl-objpas,crt}

async function chargerUnites(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`téléchargement impossible : ${url}`);
  const flux = r.body.pipeThrough(new DecompressionStream("gzip"));
  const brut = new Uint8Array(await new Response(flux).arrayBuffer());
  const n = new DataView(brut.buffer).getUint32(0, true);
  const index = JSON.parse(new TextDecoder().decode(brut.subarray(4, 4 + n)));
  const base = 4 + n, dossiers = new Map();
  for (const [chemin, [debut, taille]] of Object.entries(index)) {
    const [dossier, nom] = chemin.split("/");
    if (!dossiers.has(dossier)) dossiers.set(dossier, new Map());
    dossiers.get(dossier).set(nom, new File(brut.subarray(base + debut, base + debut + taille), { readonly: true }));
  }
  return new Directory(new Map([...dossiers].map(([k, v]) => [k, new Directory(v)])));
}

export async function initialiser(racine) {
  const [m, u] = await Promise.all([
    WebAssembly.compileStreaming(fetch(racine + "ppcwasm32.wasm")),
    chargerUnites(racine + "unites.bin.gz"),
  ]);
  compilo = m; unites = u;
}

const decodeur = new TextDecoder("latin1");

// Compile `source` (Uint8Array, latin-1) ; synchrone. Renvoie {ok, sortie, wasm}.
export function compiler(source, nom = "prog") {
  if (!compilo) throw new Error("compilateur non chargé");
  const travail = new Directory(new Map([[nom + ".pas", new File(source)]]));
  let sortie = "";
  const console_ = () => ConsoleStdout.lineBuffered(l => { sortie += l + "\n"; });
  const args = ["fpc", "-Twasip1", "-vewnh", "-Fu/unites/rtl", "-Fu/unites/rtl-objpas", "-Fu/unites/crt",
                "-FE/travail", `/travail/${nom}.pas`];
  // un seul répertoire préouvert « / » : FPC vérifie l'existence des chemins depuis la racine
  const racine = new PreopenDirectory("/", new Map([["unites", unites], ["travail", travail]]));
  const wasi = new WASI(args, [], [new OpenFile(new File([])), console_(), console_(), racine]);
  const inst = new WebAssembly.Instance(compilo, { wasi_snapshot_preview1: wasi.wasiImport });
  let code;
  try { code = wasi.start(inst); } catch (e) { sortie += `Fatal: erreur interne du compilateur (${e.message})\n`; code = -1; }
  // chemins internes retirés, lignes de configuration ignorées (comme fpc natif)
  sortie = sortie.split("\n").filter(l => !/config file/.test(l)).join("\n").replaceAll("/travail/", "");
  const exe = travail.contents.get(nom + ".wasm");
  return { ok: code === 0 && !!exe, sortie, wasm: exe ? exe.data : null };
}

// ---------------------------------------------------------------- exécution
// Chaque programme tourne dans un Worker, arrêté (terminate) s'il dépasse le timeout.
const pool = [];
function nouveauWorker() { return new Worker(new URL("./exec-worker.js", import.meta.url), { type: "module" }); }

export function executer(wasm, entree, timeout) {
  const w = pool.pop() || nouveauWorker();
  return new Promise(resolve => {
    const fin = (r, garder) => { clearTimeout(h); w.onmessage = w.onerror = null; if (garder) pool.push(w); else w.terminate(); resolve(r); };
    // le worker bloqué ne répond plus : on garde la sortie reçue en direct avant l'arrêt
    const h = setTimeout(() => fin({ sortie: partiel, statut: "timeout" }, false), timeout * 1000);
    let partiel = "";
    w.onmessage = e => {
      if (e.data.morceau !== undefined) { partiel += e.data.morceau; return; }
      fin(e.data, true);
    };
    w.onerror = e => fin({ sortie: partiel, statut: `crash (${e.message})` }, false);
    w.postMessage({ wasm, entree });
  });
}

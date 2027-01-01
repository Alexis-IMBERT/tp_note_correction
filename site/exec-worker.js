// Exécute un programme Pascal compilé (wasm32-wasip1) avec `entree` sur stdin.
// La sortie est envoyée au fur et à mesure (pour la garder en cas de timeout).
import { WASI, File, OpenFile, Fd, wasi as W } from "./vendor/browser_wasi_shim/index.js";

const dec = new TextDecoder("latin1");

// stdout/stderr déclarés comme terminal : le RTL de FPC vide alors la sortie à chaque writeln,
// comme fpc natif dans un terminal (sinon la sortie est perdue si le programme plante).
class Terminal extends Fd {
  constructor(envoyer) { super(); this.envoyer = envoyer; }
  fd_fdstat_get() {
    const s = new W.Fdstat(W.FILETYPE_CHARACTER_DEVICE, 0);
    s.fs_rights_base = BigInt(W.RIGHTS_FD_WRITE);
    return { ret: 0, fdstat: s };
  }
  fd_write(data) { this.envoyer(dec.decode(data)); return { ret: 0, nwritten: data.byteLength }; }
}

onmessage = async ({ data: { wasm, entree } }) => {
  let sortie = "", statut = "ok";
  const envoyer = t => { sortie += t; postMessage({ morceau: t }); };
  try {
    const m = await WebAssembly.compile(wasm);
    const stdin = new OpenFile(new File(new TextEncoder().encode(entree)));
    const w = new WASI(["prog"], [], [stdin, new Terminal(envoyer), new Terminal(envoyer)]);
    const inst = await WebAssembly.instantiate(m, { wasi_snapshot_preview1: w.wasiImport });
    const code = w.start(inst);
    if (code !== 0) statut = `crash (code ${code})`;
  } catch (e) {
    statut = `crash (${e.message})`;
  }
  postMessage({ sortie, statut });
};

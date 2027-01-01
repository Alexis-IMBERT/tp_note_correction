"""Interface web locale (bibliothèque standard uniquement) : `tpnote web`.

Écoute sur 127.0.0.1 par défaut : les copies contiennent des données personnelles.
"""

from __future__ import annotations

import json
import threading
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .api import modifier_test, router
from .service import Atelier

STATIQUE = Path(__file__).parent / "static"
HOTES_LOCAUX = {"127.0.0.1", "localhost", "::1"}


class Taches:
    """Corrections lancées en arrière-plan depuis l'interface."""

    def __init__(self):
        self.taches: dict[str, dict] = {}
        self.verrou = threading.Lock()

    def lancer(self, nom: str, fonction) -> str:
        tid = uuid.uuid4().hex[:8]
        etat = dict(id=tid, nom=nom, fait=0, total=0, courant="", fini=False, erreur=None, resultat=None)
        self.taches[tid] = etat

        def prog(i, n, courant):
            etat.update(fait=i, total=n, courant=courant)

        def run():
            try:
                etat["resultat"] = fonction(prog)
            except Exception as e:
                etat["erreur"] = str(e)
                traceback.print_exc()
            etat["fini"] = True

        threading.Thread(target=run, daemon=True).start()
        return tid


def creer_gestionnaire(at: Atelier):
    taches = Taches()

    class Gestionnaire(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _envoyer(self, code: int, corps: bytes, type_: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def _json(self, obj, code: int = 200) -> None:
            self._envoyer(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8")

        def _corps(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def _traiter(self, methode: str) -> None:
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if methode == "GET" and u.path in ("/", "/index.html"):
                    return self._envoyer(200, (STATIQUE / "index.html").read_bytes(), "text/html; charset=utf-8")
                # rebinding DNS : un domaine extérieur qui pointerait vers 127.0.0.1 n'est pas servi
                hote = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
                if hote not in HOTES_LOCAUX | {self.server.server_address[0]}:
                    return self._json({"erreur": "hôte refusé"}, 403)
                if methode == "POST" and self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}"):
                    return self._json({"erreur": "origine refusée"}, 403)   # pas d'écriture depuis un autre site
                r = self._route(methode, u.path, q)
                if isinstance(r, tuple):            # (octets, type, nom de fichier)
                    corps, type_, nom = r
                    self.send_response(200)
                    self.send_header("Content-Type", type_)
                    self.send_header("Content-Disposition", f'attachment; filename="{nom}"')
                    self.send_header("Content-Length", str(len(corps)))
                    self.end_headers()
                    self.wfile.write(corps)
                    return
                return self._json(r)
            except (KeyError, ValueError, FileNotFoundError, FileExistsError, RuntimeError) as e:
                return self._json({"erreur": str(e).strip("'\"")}, 400)
            except Exception as e:
                traceback.print_exc()
                return self._json({"erreur": repr(e)}, 500)

        def _route(self, m: str, chemin: str, q: dict):
            if m == "GET" and chemin == "/api/tache":
                return taches.taches[q["id"]]
            if m == "POST" and chemin == "/api/groupe/corriger":
                d = self._corps()
                ids = d.get("etudiants")
                tid = taches.lancer(f"correction {d['sujet']}/{d['groupe']}",
                                    lambda prog: at.corriger_groupe(d["sujet"], d["groupe"], ids, prog))
                return {"tache": tid}
            if m == "POST" and chemin == "/api/sujet/test":
                d = self._corps()
                tid = taches.lancer(f"test {d['sujet']}/{d['exo']}", lambda prog: modifier_test(at, d, prog))
                return {"tache": tid}
            return router(at, m, chemin, q, self._corps() if m == "POST" else {})

        def do_GET(self):
            self._traiter("GET")

        def do_POST(self):
            self._traiter("POST")

    return Gestionnaire


def servir(at: Atelier, hote: str = "127.0.0.1", port: int = 8765, navigateur: bool = True) -> None:
    srv = ThreadingHTTPServer((hote, port), creer_gestionnaire(at))
    url = f"http://{hote}:{port}/"
    print(f"tpnote : {url}  (dossier de travail {at.racine}) — Ctrl+C pour arrêter")
    if navigateur:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

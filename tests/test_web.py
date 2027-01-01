"""API de l'interface web (serveur lancé dans un thread)."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import fpc_requis
from test_service import faux_depot

pytestmark = fpc_requis


@pytest.fixture
def url(atelier, tmp_path):
    from tpnote.web import creer_gestionnaire
    atelier.importer_groupe("demo", "C", faux_depot(tmp_path))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), creer_gestionnaire(atelier))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(u):
    with urllib.request.urlopen(u) as r:
        return json.loads(r.read())


def post(u, d, origine=None):
    req = urllib.request.Request(u, json.dumps(d).encode(), {"Content-Type": "application/json", **({"Origin": origine} if origine else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_parcours_complet(url):
    import time
    assert urllib.request.urlopen(url + "/").read().startswith(b"<!DOCTYPE html>")
    assert get(url + "/api/sujets")[0]["groupes"][0]["nom"] == "C"
    code, r = post(url + "/api/groupe/corriger", {"sujet": "demo", "groupe": "C"})
    for _ in range(100):
        t = get(url + f"/api/tache?id={r['tache']}")
        if t["fini"]:
            break
        time.sleep(0.1)
    assert t["erreur"] is None and t["resultat"]["corriges"] == 4
    tab = get(url + "/api/groupe?sujet=demo&groupe=C")
    alice = next(l for l in tab["etudiants"] if l["nom"] == "MARTIN")
    assert post(url + "/api/evaluation", {"etudiant_id": alice["id"], "exo": "exo1", "qualite": 8, "valide": True})[0] == 200
    assert post(url + "/api/evaluation", {"etudiant_id": alice["id"], "exo": "exo1", "qualite": 99})[0] == 400
    assert post(url + "/api/evaluation", {"etudiant_id": alice["id"], "exo": "exo1"}, origine="http://autre.site")[0] == 403
    d = get(url + f"/api/etudiant?id={alice['id']}")
    assert d["exos"]["exo1"]["note"] == 10 and d["fichiers"][0]["source"].startswith("program")
    csv = urllib.request.urlopen(url + "/api/export.csv?sujet=demo&groupe=C").read().decode("utf-8-sig")
    assert csv.startswith("nom;prenom;")
    # test ajouté depuis l'interface : tâche de fond, relancé sur les copies, note manuelle conservée
    code, r = post(url + "/api/sujet/test", {"sujet": "demo", "exo": "exo1", "type": "statique",
                                              "test": {"nom": "writeln", "motif": r"\bwriteln\b"}})
    for _ in range(100):
        t = get(url + f"/api/tache?id={r['tache']}")
        if t["fini"]:
            break
        time.sleep(0.1)
    assert t["erreur"] is None and t["resultat"]["fichiers"] == 2
    assert get(url + "/api/sujet/tests?sujet=demo")["exercices"][0]["ajustes"] == ["statique"]
    d = get(url + f"/api/etudiant?id={alice['id']}")
    assert d["exos"]["exo1"]["note"] == 10 and d["exos"]["exo1"]["tests_total"] == 8


def test_hote_refuse(url):
    """Rebinding DNS : un nom d'hôte extérieur pointant vers 127.0.0.1 n'est pas servi."""
    port = url.rsplit(":", 1)[1]
    req = urllib.request.Request(url + "/api/sujets", headers={"Host": f"attaquant.example:{port}"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403
    assert get(url.replace("127.0.0.1", "localhost") + "/api/sujets")[0]["id"] == "demo"

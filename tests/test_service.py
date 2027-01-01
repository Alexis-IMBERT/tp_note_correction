"""Import d'un dépôt Moodle, correction, notes, évaluations, import/export CSV."""
import csv
import io
import zipfile

import pytest

from conftest import SUJET_DEMO, fpc_requis

pytestmark = fpc_requis
FAC = (SUJET_DEMO / "solutions" / "factorielle.pas").read_text()
VOY = (SUJET_DEMO / "solutions" / "voyelles.pas").read_text()
VOY_SANS_Y = VOY.replace(", 'Y'", "")


def faux_depot(base):
    depot = base / "depot_moodle"
    a = depot / "Alice MARTIN_1_assignsubmission_file"
    b = depot / "Bob DURAND_2_assignsubmission_file"
    c = depot / "Chloé PETIT_3_assignsubmission_file"
    d = depot / "Dan LE GALL_4_assignsubmission_file"
    for x in (a, b, c, d):
        x.mkdir(parents=True)
    (a / "amartin_fact.pas").write_text(FAC)        # noms libres : identification par contenu
    (a / "EXO2.PAS").write_text(VOY_SANS_Y)
    with zipfile.ZipFile(b / "rendu.zip", "w") as z:
        z.writestr("tp/ex1.pas", FAC.replace("r := 1;", "r := 1"))   # ne compile pas
        z.writestr("tp/ex2.pas", VOY)
    (d / "exo2.pas").write_text(VOY)                      # exo 1 manquant
    return depot


@pytest.fixture
def groupe(atelier, tmp_path):
    atelier.importer_groupe("demo", "C", faux_depot(tmp_path))
    atelier.corriger_groupe("demo", "C")
    return atelier


def ligne(t, nom):
    return next(l for l in t["etudiants"] if l["nom"] == nom)


def test_import_et_correction(groupe):
    t = groupe.tableau_groupe("demo", "C")
    assert [l["nom"] for l in t["etudiants"]] == ["DURAND", "LE GALL", "MARTIN", "PETIT"]
    al = ligne(t, "MARTIN")
    assert al["prenom"] == "Alice"
    assert al["exos"]["exo1"]["compile"] and al["exos"]["exo1"]["tests_ok"] == al["exos"]["exo1"]["tests_total"] == 7
    assert al["exos"]["exo1"]["compilation"] == 2 and al["exos"]["exo1"]["qualite"] is None
    assert al["note"] is None                       # qualité pas encore évaluée
    assert "amartin_fact.pas : nom non conforme" in al["remarques_auto"]
    assert "EXO2.PAS" not in al["remarques_auto"]   # casse ignorée
    assert "y non compté" in al["remarques_auto"]
    bob = ligne(t, "DURAND")
    assert not bob["exos"]["exo1"]["compile"] and bob["exos"]["exo1"]["compilation"] == 0
    assert bob["exos"]["exo2"]["compile"]
    dan = ligne(t, "LE GALL")
    assert dan["exos"]["exo1"]["fichier"] is None and dan["exos"]["exo1"]["note"] == 0
    assert "exo1 : aucun fichier rendu" in dan["remarques_auto"]
    ch = ligne(t, "PETIT")
    assert ch["note"] == 0 and "aucun fichier Pascal rendu" in ch["remarques_auto"]


def test_evaluation_et_note(groupe):
    t = groupe.tableau_groupe("demo", "C")
    bob = ligne(t, "DURAND")["id"]
    groupe.evaluer(bob, "exo1", compilation=1.5, qualite=6, commentaire="; manquant", auteur="llm")
    groupe.evaluer(bob, "exo2", qualite=7.5, commentaire="OK")
    groupe.maj_etudiant(bob, penalite=0.5)
    l = ligne(groupe.tableau_groupe("demo", "C"), "DURAND")
    assert l["note"] == pytest.approx(1.5 + 6 + 2 + 7.5 - 0.5)
    assert l["exos"]["exo1"]["auteur"] == "llm" and not l["exos"]["exo1"]["valide"]
    # validation sans toucher aux valeurs
    groupe.evaluer(bob, "exo1", valide=True)
    l = ligne(groupe.tableau_groupe("demo", "C"), "DURAND")
    assert l["exos"]["exo1"]["valide"] and l["exos"]["exo1"]["qualite"] == 6
    # retour à la compilation automatique
    groupe.evaluer(bob, "exo1", compilation="auto")
    assert ligne(groupe.tableau_groupe("demo", "C"), "DURAND")["exos"]["exo1"]["compilation"] == 0
    with pytest.raises(ValueError):
        groupe.evaluer(bob, "exo1", qualite=9)
    assert len(groupe.base.q("SELECT * FROM historique WHERE etudiant_id=?", (bob,))) == 4


def test_a_evaluer_et_copie(groupe):
    todo = groupe.a_evaluer("demo", "C")
    assert {(x["nom"], x["exo"]) for x in todo} == {
        ("Alice MARTIN", "exo1"), ("Alice MARTIN", "exo2"), ("Bob DURAND", "exo1"),
        ("Bob DURAND", "exo2"), ("Dan LE GALL", "exo2")}
    c = groupe.copie(todo[0]["etudiant_id"], todo[0]["exo"])
    assert c["source_numerote"].startswith("  1 | program")
    assert "Barème qualité" in c["consignes_qualite"] and c["bareme"]["qualite"] == 8


def test_export_import_csv(groupe, tmp_path):
    t = groupe.tableau_groupe("demo", "C")
    al = ligne(t, "MARTIN")["id"]
    groupe.evaluer(al, "exo1", qualite=8, commentaire="parfait ; « guillemets »")
    groupe.evaluer(al, "exo2", qualite=7.25)
    txt = groupe.exporter_csv("demo", "C")
    rows = list(csv.DictReader(io.StringIO(txt), delimiter=";"))
    r = next(r for r in rows if r["nom"] == "MARTIN")
    assert r["note_/20"] == "19,25" and r["exo1_commentaire"] == "parfait ; « guillemets »"
    # ré-import dans un autre atelier/groupe : mêmes notes
    p = tmp_path / "notes.csv"
    p.write_text(txt, encoding="utf-8")
    groupe.importer_groupe("demo", "C2", tmp_path / "depot_moodle")
    groupe.corriger_groupe("demo", "C2")
    res = groupe.importer_notes("demo", "C2", p)
    assert res["non_trouves"] == []
    r2 = ligne(groupe.tableau_groupe("demo", "C2"), "MARTIN")
    assert r2["note"] == 19.25 and r2["exos"]["exo1"]["valide"]


def test_nouveau_sujet_et_verification(atelier):
    d = atelier.nouveau_sujet("essai", "Essai", exercices=2)
    assert (d / "sujet.toml").exists() and (d / "tests.py").exists()
    s = atelier.sujet("essai")
    assert [e.id for e in s.exercices] == ["exo1", "exo2"]
    v = atelier.verifier_sujet("essai")
    assert v["ok"]                                  # squelette : compile, aucun test
    with pytest.raises(FileExistsError):
        atelier.nouveau_sujet("essai")


def test_import_zip_sans_sortie_du_dossier(atelier, tmp_path):
    """Un zip de dépôt avec des entrées « ../ » n'écrit rien hors de depots/."""
    z = tmp_path / "depot.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Alice MARTIN_1_assignsubmission_file/exo1.pas", FAC)
        f.writestr("../../evasion.txt", "non")
    r = atelier.importer_groupe("demo", "Z", z)
    assert r["etudiants"] == 1
    assert not any(p.name == "evasion.txt" for p in tmp_path.rglob("*"))

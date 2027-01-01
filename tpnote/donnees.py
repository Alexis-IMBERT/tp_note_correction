"""Stockage SQLite (un fichier `tpnote.db` dans le dossier de travail)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS groupes (
    id INTEGER PRIMARY KEY,
    sujet TEXT NOT NULL,
    nom TEXT NOT NULL,
    origine TEXT DEFAULT '',
    importe_le TEXT,
    corrige_le TEXT,
    UNIQUE (sujet, nom)
);
CREATE TABLE IF NOT EXISTS etudiants (
    id INTEGER PRIMARY KEY,
    groupe_id INTEGER NOT NULL REFERENCES groupes(id) ON DELETE CASCADE,
    nom_complet TEXT NOT NULL,
    nom TEXT DEFAULT '',
    prenom TEXT DEFAULT '',
    dossier TEXT DEFAULT '',
    penalite REAL DEFAULT 0,
    remarques TEXT DEFAULT '',
    remarques_auto TEXT DEFAULT '',
    UNIQUE (groupe_id, nom_complet)
);
CREATE TABLE IF NOT EXISTS fichiers (
    id INTEGER PRIMARY KEY,
    etudiant_id INTEGER NOT NULL REFERENCES etudiants(id) ON DELETE CASCADE,
    chemin TEXT NOT NULL,
    exo TEXT,
    retenu INTEGER DEFAULT 0,
    compile_ok INTEGER DEFAULT 0,
    journal TEXT DEFAULT '',
    tests TEXT DEFAULT '[]',
    qualite TEXT DEFAULT '{}',
    source TEXT DEFAULT '',
    corrige_le TEXT
);
CREATE TABLE IF NOT EXISTS evaluations (
    etudiant_id INTEGER NOT NULL REFERENCES etudiants(id) ON DELETE CASCADE,
    exo TEXT NOT NULL,
    compilation REAL,           -- NULL : valeur automatique (barème si compile, 0 sinon)
    qualite REAL,               -- NULL : pas encore évaluée
    commentaire TEXT DEFAULT '',
    auteur TEXT DEFAULT '',     -- 'humain', 'llm', 'import'...
    valide INTEGER DEFAULT 0,   -- 1 : relu et validé par le correcteur
    maj TEXT,
    PRIMARY KEY (etudiant_id, exo)
);
CREATE TABLE IF NOT EXISTS historique (
    id INTEGER PRIMARY KEY,
    etudiant_id INTEGER,
    exo TEXT,
    avant TEXT,
    apres TEXT,
    auteur TEXT,
    date TEXT
);
"""


def maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Base:
    def __init__(self, chemin: Path):
        self.chemin = Path(chemin)
        self._verrou = threading.RLock()
        self.cx = sqlite3.connect(self.chemin, check_same_thread=False, timeout=30)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("PRAGMA foreign_keys = ON")
        # journal classique (pas WAL) : le fichier tpnote.db est complet après chaque écriture,
        # ce qui permet au site (qui relit le fichier) et à la CLI de partager le même dossier
        self.cx.execute("PRAGMA journal_mode = DELETE")
        self.cx.executescript(SCHEMA)
        cols = {r[1] for r in self.cx.execute("PRAGMA table_info(fichiers)")}
        if "elimine" not in cols:          # ajout 0.3 : fichier rattaché à son exercice par élimination
            with self.cx:
                self.cx.execute("ALTER TABLE fichiers ADD COLUMN elimine INTEGER DEFAULT 0")

    def q(self, sql: str, params=()) -> list[dict]:
        with self._verrou:
            return [dict(r) for r in self.cx.execute(sql, params).fetchall()]

    def x(self, sql: str, params=()) -> int:
        with self._verrou, self.cx:
            cur = self.cx.execute(sql, params)
            return cur.lastrowid

    # ------------------------------------------------------------------
    def groupe(self, sujet: str, nom: str) -> dict | None:
        r = self.q("SELECT * FROM groupes WHERE sujet=? AND nom=?", (sujet, nom))
        return r[0] if r else None

    def groupes_homonymes(self, sujet: str, nom: str) -> list[dict]:
        """Groupes du sujet dont le nom ne diffère de `nom` que par la casse (ou identique) : sur macOS et
        Windows, leurs dossiers depots/<sujet>/<nom>/ sont le même dossier."""
        return self.q("SELECT * FROM groupes WHERE sujet=? AND lower(nom)=lower(?)", (sujet, nom))

    def creer_groupe(self, sujet: str, nom: str, origine: str) -> int:
        g = self.groupe(sujet, nom)
        if g:
            self.x("UPDATE groupes SET origine=?, importe_le=? WHERE id=?", (origine, maintenant(), g["id"]))
            return g["id"]
        return self.x("INSERT INTO groupes (sujet, nom, origine, importe_le) VALUES (?,?,?,?)",
                      (sujet, nom, origine, maintenant()))

    def etudiant_id(self, groupe_id: int, nom_complet: str, nom: str, prenom: str, dossier: str) -> int:
        r = self.q("SELECT id FROM etudiants WHERE groupe_id=? AND nom_complet=?", (groupe_id, nom_complet))
        if r:
            self.x("UPDATE etudiants SET dossier=? WHERE id=?", (dossier, r[0]["id"]))
            return r[0]["id"]
        return self.x("INSERT INTO etudiants (groupe_id, nom_complet, nom, prenom, dossier) VALUES (?,?,?,?,?)",
                      (groupe_id, nom_complet, nom, prenom, dossier))

    def remplacer_fichiers(self, etudiant_id: int, fichiers: list[dict], remarques_auto: str) -> None:
        with self._verrou, self.cx:
            self.cx.execute("DELETE FROM fichiers WHERE etudiant_id=?", (etudiant_id,))
            for f in fichiers:
                self.cx.execute(
                    "INSERT INTO fichiers (etudiant_id, chemin, exo, retenu, compile_ok, journal, tests, qualite,"
                    " source, corrige_le, elimine) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (etudiant_id, f["chemin"], f["exo"], int(f["retenu"]), int(f["compile_ok"]), f["journal"],
                     json.dumps(f["tests"], ensure_ascii=False), json.dumps(f["qualite"], ensure_ascii=False),
                     f["source"], f.get("corrige_le") or maintenant(), int(f.get("elimine", False))))
            self.cx.execute("UPDATE etudiants SET remarques_auto=? WHERE id=?", (remarques_auto, etudiant_id))

    def evaluation(self, etudiant_id: int, exo: str) -> dict | None:
        r = self.q("SELECT * FROM evaluations WHERE etudiant_id=? AND exo=?", (etudiant_id, exo))
        return r[0] if r else None

    def ecrire_evaluation(self, etudiant_id: int, exo: str, auteur: str, **champs) -> dict:
        """Met à jour les champs donnés (compilation, qualite, commentaire, valide) ; les autres
        sont conservés. Toute modification est tracée dans `historique`."""
        avant = self.evaluation(etudiant_id, exo)
        base = avant or dict(compilation=None, qualite=None, commentaire="", valide=0)
        apres = {k: base[k] for k in ("compilation", "qualite", "commentaire", "valide")}
        for k, v in champs.items():
            if k not in apres:
                raise ValueError(f"champ inconnu : {k}")
            apres[k] = v
        with self._verrou, self.cx:
            self.cx.execute(
                "INSERT INTO evaluations (etudiant_id, exo, compilation, qualite, commentaire, auteur, valide, maj)"
                " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (etudiant_id, exo) DO UPDATE SET"
                " compilation=excluded.compilation, qualite=excluded.qualite, commentaire=excluded.commentaire,"
                " auteur=excluded.auteur, valide=excluded.valide, maj=excluded.maj",
                (etudiant_id, exo, apres["compilation"], apres["qualite"], apres["commentaire"], auteur,
                 int(bool(apres["valide"])), maintenant()))
            self.cx.execute("INSERT INTO historique (etudiant_id, exo, avant, apres, auteur, date) VALUES (?,?,?,?,?,?)",
                            (etudiant_id, exo, json.dumps(avant, ensure_ascii=False),
                             json.dumps(apres, ensure_ascii=False), auteur, maintenant()))
        return self.evaluation(etudiant_id, exo)

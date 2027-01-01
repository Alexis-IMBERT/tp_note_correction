"""Ligne de commande : `tpnote --help`. Toutes les commandes acceptent --json (sortie pour un LLM)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .service import Atelier


def _f(x) -> str:
    return "—" if x is None else f"{x:g}"


def _imprimer(obj, en_json: bool, texte=None) -> None:
    if en_json or texte is None:
        print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))
    else:
        print(texte(obj))


def _texte_tableau(t: dict) -> str:
    exos = [x["id"] for x in t["sujet"]["exercices"]]
    lignes = [f"{t['sujet']['titre']} — groupe {t['groupe']['nom']}"]
    tete = f"{'id':>4}  {'étudiant':28}" + "".join(f"  {e:^22}" for e in exos) + f"  {'note':>6}"
    lignes += [tete, "-" * len(tete)]
    for l in t["etudiants"]:
        cases = ""
        for e in exos:
            v = l["exos"][e]
            if v["fichier"] is None:
                c = "absent"
            else:
                c = (f"{'C' if v['compile'] else '✗'} {v['tests_ok']:>2}/{v['tests_total']:<2} "
                     f"{_f(v['compilation'])}+{_f(v['qualite'])}{'' if v['valide'] else '*'}")
            cases += f"  {c:22}"
        note = _f(l["note"]) if l["note"] is not None else f"({_f(l['note_partielle'])})"
        lignes.append(f"{l['id']:>4}  {l['nom_complet'][:28]:28}{cases}  {note:>6}")
    lignes.append("C = compile, ✗ = ne compile pas, tests réussis/total, compilation+qualité, * = non validé")
    if t["stats"]:
        s = t["stats"]
        lignes.append(f"n={s['n']}  moyenne {s['moyenne']}  médiane {s['mediane']}  écart-type {s['ecart_type']}"
                      f"  min {s['min']}  max {s['max']}")
    return "\n".join(lignes)


def _texte_copie(c: dict) -> str:
    out = [f"== {c['etudiant']} (id {c['etudiant_id']}) — {c['exo']} : {c['titre']} — {c['fichier']}",
           f"compile : {'oui' if c['compile'] else 'non'}"]
    if c["journal_compilation"]:
        out.append(c["journal_compilation"])
    out.append("tests :")
    out += [f"  [{'OK' if t['ok'] else 'KO'}] {t['nom']}" + (f" — {t['detail']}" if t["detail"] else "")
            for t in c["tests"]]
    q = c["indicateurs_qualite"]
    if q:
        out.append(f"indentation {q['indentation_pct']} % ; noms explicites {q['noms_pct']} % "
                   f"(douteux : {', '.join(q['noms_douteux']) or 'aucun'})")
    if c["remarques_auto"]:
        out.append(f"remarques : {c['remarques_auto']}")
    out += [f"barème : compilation /{c['bareme']['compilation']:g}, qualité /{c['bareme']['qualite']:g}",
            c["consignes_qualite"], f"évaluation actuelle : {c['evaluation_actuelle']}", "", c["source_numerote"]]
    return "\n".join(out)


def construire_parseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tpnote", description="Correction assistée de TP notés Pascal.")
    p.add_argument("--racine", default=os.environ.get("TPNOTE_RACINE", "."),
                   help="dossier de travail (sujets/, depots/, tpnote.db) ; défaut : $TPNOTE_RACINE ou .")
    p.add_argument("--json", action="store_true", help="sortie JSON (pour un LLM ou un script)")
    sp = p.add_subparsers(dest="cmd", required=True)

    sp.add_parser("sujets", help="lister les sujets et leurs groupes")
    s = sp.add_parser("sujet", help="créer, voir ou vérifier un sujet").add_subparsers(dest="action", required=True)
    x = s.add_parser("nouveau", help="créer un sujet à partir du modèle")
    x.add_argument("id"); x.add_argument("--titre", default=""); x.add_argument("--exercices", type=int, default=2)
    x = s.add_parser("voir"); x.add_argument("id")
    x = s.add_parser("verifier", help="lancer les tests sur les solutions de référence"); x.add_argument("id")

    g = sp.add_parser("groupe", help="importer, corriger, voir, exporter un groupe").add_subparsers(dest="action", required=True)
    x = g.add_parser("importer", help="importer un dépôt Moodle (dossier ou .zip)")
    x.add_argument("sujet"); x.add_argument("groupe"); x.add_argument("chemin")
    x = g.add_parser("corriger", help="compiler et tester les copies")
    x.add_argument("sujet"); x.add_argument("groupe")
    x.add_argument("--etudiant", type=int, action="append", help="id (répétable) ; défaut : tous")
    x = g.add_parser("voir"); x.add_argument("sujet"); x.add_argument("groupe")
    x = g.add_parser("exporter", help="CSV ; (UTF-8 avec BOM, pour Excel)")
    x.add_argument("sujet"); x.add_argument("groupe"); x.add_argument("-o", "--sortie")
    x = g.add_parser("importer-notes", help="reprendre des notes d'un CSV (format de l'export)")
    x.add_argument("sujet"); x.add_argument("groupe"); x.add_argument("csv")

    x = sp.add_parser("a-evaluer", help="copies dont la qualité n'est pas encore notée")
    x.add_argument("sujet"); x.add_argument("groupe")
    x.add_argument("--inclure-llm", action="store_true", help="inclure les évaluations LLM non validées")
    x = sp.add_parser("chercher", help="trouver l'id d'un étudiant"); x.add_argument("sujet"); x.add_argument("groupe"); x.add_argument("motif")
    x = sp.add_parser("copie", help="source numéroté + tests + barème d'une copie")
    x.add_argument("etudiant", type=int); x.add_argument("exo")
    x = sp.add_parser("evaluer", help="noter / commenter un exercice")
    x.add_argument("etudiant", type=int); x.add_argument("exo")
    x.add_argument("--compilation", help="points de compilation, ou 'auto'")
    x.add_argument("--qualite", type=float); x.add_argument("--commentaire")
    x.add_argument("--valider", action="store_true", help="marquer comme relu et validé")
    x.add_argument("--auteur", default="humain", help="humain (défaut) ou llm")
    x = sp.add_parser("etudiant", help="voir un étudiant ; modifier pénalité / remarques")
    x.add_argument("etudiant", type=int); x.add_argument("--penalite", type=float); x.add_argument("--remarques")

    x = sp.add_parser("web", help="lancer l'interface web locale")
    x.add_argument("--port", type=int, default=8765); x.add_argument("--hote", default="127.0.0.1")
    x.add_argument("--sans-navigateur", action="store_true")
    sp.add_parser("mcp", help="lancer le serveur MCP (stdio) pour un client LLM")
    return p


def main(argv=None) -> None:
    a = construire_parseur().parse_args(argv)
    if a.cmd == "mcp":
        from .mcp_server import main as mcp_main
        return mcp_main(a.racine)
    at = Atelier(a.racine)
    if a.cmd == "web":
        from .web import servir
        return servir(at, a.hote, a.port, not a.sans_navigateur)
    j = a.json
    try:
        if a.cmd == "sujets":
            r = [dict(id=s.id, titre=s.titre, exercices=[e.id for e in s.exercices],
                      groupes=[g["nom"] for g in at.groupes(s.id)]) for s in at.sujets()]
            _imprimer(r, j, lambda r: "\n".join(f"{x['id']:20} {x['titre']}  exos {x['exercices']}  groupes {x['groupes']}"
                                                 for x in r) or "aucun sujet (tpnote sujet nouveau ID)")
        elif a.cmd == "sujet":
            if a.action == "nouveau":
                d = at.nouveau_sujet(a.id, a.titre, a.exercices)
                _imprimer(dict(dossier=str(d)), j, lambda r: f"Sujet créé : {r['dossier']}\n"
                          "Éditer sujet.toml (tests), solutions/ puis : tpnote sujet verifier " + a.id)
            elif a.action == "voir":
                _imprimer(at.sujet(a.id).to_dict(), True)
            else:
                v = at.verifier_sujet(a.id)
                _imprimer(v, j, lambda v: "\n".join(
                    [f"{'OK' if v['ok'] else 'ÉCHEC'} : {v['sujet']}"] +
                    [f"  {e['exo']} {e.get('solution', '')} : " + (e.get("erreur") or
                     f"compile={e['compile']} tests={e['tests']} identifié={e['identifie_comme']}") +
                     "".join(f"\n     KO {t['nom']} — {t['detail']}" for t in e.get("echecs", []))
                     for e in v["exercices"]]))
                if not v["ok"]:
                    sys.exit(1)
        elif a.cmd == "groupe":
            if a.action == "importer":
                _imprimer(at.importer_groupe(a.sujet, a.groupe, a.chemin), j,
                          lambda r: f"{r['etudiants']} étudiants importés dans {r['dossier']}")
            elif a.action == "corriger":
                prog = None if j else (lambda i, n, nom: print(f"[{i}/{n}] {nom}", file=sys.stderr))
                _imprimer(at.corriger_groupe(a.sujet, a.groupe, a.etudiant, prog), j,
                          lambda r: f"{r['corriges']} copies corrigées.")
            elif a.action == "voir":
                _imprimer(at.tableau_groupe(a.sujet, a.groupe), j, _texte_tableau)
            elif a.action == "exporter":
                txt = at.exporter_csv(a.sujet, a.groupe)
                if a.sortie:
                    Path(a.sortie).write_text(txt, encoding="utf-8-sig")
                    print(f"Export : {a.sortie}")
                else:
                    print(txt, end="")
            else:
                _imprimer(at.importer_notes(a.sujet, a.groupe, a.csv), j,
                          lambda r: f"{r['importes']} importés ; non trouvés : {r['non_trouves'] or 'aucun'}")
        elif a.cmd == "a-evaluer":
            _imprimer(at.a_evaluer(a.sujet, a.groupe, a.inclure_llm), j, lambda r: "\n".join(
                f"{x['etudiant_id']:>4} {x['exo']:6} {x['nom']:30} compile={x['compile']} tests={x['tests']}"
                for x in r) or "Tout est évalué.")
        elif a.cmd == "chercher":
            _imprimer(at.chercher_etudiant(a.sujet, a.groupe, a.motif), j,
                      lambda r: "\n".join(f"{x['id']:>4} {x['nom_complet']}" for x in r) or "aucun")
        elif a.cmd == "copie":
            _imprimer(at.copie(a.etudiant, a.exo), j, _texte_copie)
        elif a.cmd == "evaluer":
            comp = a.compilation
            if comp not in (None, "auto"):
                comp = float(comp.replace(",", "."))
            r = at.evaluer(a.etudiant, a.exo, auteur=a.auteur, compilation=comp, qualite=a.qualite,
                           commentaire=a.commentaire, valide=True if a.valider else None)
            _imprimer(r, j, lambda r: f"{a.exo} : compilation {_f(r['compilation'])} + qualité {_f(r['qualite'])}"
                      f" = {_f(r['note'])} ({r['auteur']}{', validé' if r['valide'] else ''})")
        elif a.cmd == "etudiant":
            if a.penalite is not None or a.remarques is not None:
                at.maj_etudiant(a.etudiant, a.penalite, a.remarques)
            d = at.etudiant(a.etudiant)
            for f in d["fichiers"]:
                f.pop("source", None)
            _imprimer(d, True)
    except (KeyError, ValueError, FileNotFoundError, FileExistsError, RuntimeError) as e:
        if j:
            print(json.dumps({"erreur": str(e)}, ensure_ascii=False))
        else:
            print(f"Erreur : {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

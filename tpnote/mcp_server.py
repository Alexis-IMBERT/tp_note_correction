"""Serveur MCP (stdio) : expose l'atelier à un client LLM (Claude Desktop, Claude Code...).

Configuration type (claude_desktop_config.json) :
  "tpnote": {"command": "tpnote", "args": ["--racine", "/chemin/atelier", "mcp"]}
"""

from __future__ import annotations

from .service import Atelier

INSTRUCTIONS = """Correction de TP notés Pascal (I1, INSA Rouen).
Démarche pour évaluer un groupe :
1. lister_sujets puis copies_a_evaluer(sujet, groupe) ;
2. pour chaque copie : voir_copie(etudiant_id, exo) donne le source numéroté, la compilation,
   les tests (OK/KO), les indicateurs d'indentation/noms, le barème et la grille qualité ;
3. evaluer(etudiant_id, exo, qualite, commentaire[, compilation]) avec auteur « llm » : la note
   reste une proposition (valide = false) jusqu'à validation par le correcteur dans l'interface.
Règles : suivre la grille consignes_qualite à la lettre ; un test KO se relit dans la sortie
avant de pénaliser (sorties libres) ; commentaire bref et factuel, en français, qui justifie
chaque retrait de points. Ne pas modifier une évaluation validée (valide = true) sans demande."""


def creer_serveur(racine: str):
    try:
        from mcp.server.mcpserver import MCPServer as Serveur       # SDK mcp >= 2
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as Serveur        # SDK mcp 1.x
        except ImportError as e:
            raise SystemExit("Le paquet `mcp` est requis : pip install 'tpnote[mcp]' (ou pip install mcp)") from e

    at = Atelier(racine)
    srv = Serveur("tpnote", instructions=INSTRUCTIONS)

    @srv.tool()
    def lister_sujets() -> list[dict]:
        """Sujets disponibles, leurs exercices et leurs groupes importés."""
        return [dict(id=s.id, titre=s.titre, description=s.description,
                     exercices=[dict(id=e.id, titre=e.titre) for e in s.exercices],
                     groupes=[g["nom"] for g in at.groupes(s.id)]) for s in at.sujets()]

    @srv.tool()
    def voir_sujet(sujet: str) -> dict:
        """Détail d'un sujet : exercices, barème, grilles qualité, noms des tests."""
        return at.sujet(sujet).to_dict()

    @srv.tool()
    def verifier_sujet(sujet: str) -> dict:
        """Lance les tests du sujet sur ses solutions de référence (doivent tous passer)."""
        return at.verifier_sujet(sujet)

    @srv.tool()
    def tableau_groupe(sujet: str, groupe: str) -> dict:
        """Synthèse d'un groupe : par étudiant et exercice, compilation, tests, notes, commentaires ; statistiques."""
        t = at.tableau_groupe(sujet, groupe)
        t.pop("sujet", None)
        return t

    @srv.tool()
    def corriger_groupe(sujet: str, groupe: str, etudiants: list[int] | None = None) -> dict:
        """(Re)compile et teste les copies du groupe (ou des étudiants donnés). Ne touche pas aux évaluations."""
        return at.corriger_groupe(sujet, groupe, etudiants)

    @srv.tool()
    def copies_a_evaluer(sujet: str, groupe: str, inclure_llm_non_valides: bool = False) -> list[dict]:
        """Copies dont la qualité n'est pas encore notée."""
        return at.a_evaluer(sujet, groupe, inclure_llm_non_valides)

    @srv.tool()
    def voir_copie(etudiant_id: int, exo: str) -> dict:
        """Source numéroté, compilation, tests, indicateurs, barème et grille qualité d'une copie."""
        return at.copie(etudiant_id, exo)

    @srv.tool()
    def evaluer(etudiant_id: int, exo: str, qualite: float | None = None, commentaire: str | None = None,
                compilation: float | None = None) -> dict:
        """Propose une note de qualité et un commentaire (auteur « llm », non validé).
        compilation : seulement si le code ne compile pas (points partiels selon la gravité)."""
        return at.evaluer(etudiant_id, exo, auteur="llm", qualite=qualite, commentaire=commentaire,
                          compilation=compilation, valide=False)

    @srv.tool()
    def chercher_etudiant(sujet: str, groupe: str, nom: str) -> list[dict]:
        """Id d'un étudiant à partir d'une partie de son nom."""
        return at.chercher_etudiant(sujet, groupe, nom)

    return srv


def main(racine: str = ".") -> None:
    creer_serveur(racine).run()

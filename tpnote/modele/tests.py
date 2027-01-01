"""Tests Python propres au sujet (facultatif).

Pour chaque exercice d'id X, une fonction `tests_X(ctx)` peut renvoyer une liste de `Test`.
Elle s'ajoute aux tests déclaratifs de sujet.toml.

`ctx` (tpnote.sujet.Contexte) fournit :
- ctx.source / ctx.code       : source brut / sans commentaires ni chaînes
- ctx.compile_ok              : le programme compile
- ctx.executer(entree)        : (sortie, statut) ; entree = liste de lignes ou texte ; statut 'ok' si fin normale
- ctx.harnais(instructions)   : (sortie, statut, erreur) avec le programme principal remplacé
- ctx.principal()             : programme principal ; ctx.fonction(nom) : texte d'un sous-programme
- ctx.normaliser(texte)       : minuscules sans accents
- ctx.chercher_dans_ordre(sortie, [attendus]) : (ok, détail)

Test(nom, ok, detail="", categorie="execution", remarque="")
`remarque` est reportée dans les remarques de l'étudiant (ex. « variante de bornes acceptée »).
"""

from tpnote.sujet import Test


# def tests_exo1(ctx):
#     if not ctx.compile_ok:
#         return []
#     sortie, statut = ctx.executer(["3", "4"])
#     ok, detail = ctx.chercher_dans_ordre(sortie, [7])
#     return [Test("somme 3 + 4", ok and statut == "ok", detail)]

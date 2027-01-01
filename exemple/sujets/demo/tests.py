"""Tests Python du sujet de démonstration : variante tolérée (y non compté comme voyelle)."""
from tpnote.sujet import Test


def tests_exo2(ctx):
    if not ctx.compile_ok:
        return []
    sortie, statut = ctx.executer(["Yoyo"])
    avec_y, _ = ctx.chercher_dans_ordre(sortie, [4])
    sans_y, _ = ctx.chercher_dans_ordre(sortie, [2])
    ok = statut == "ok" and (avec_y or sans_y)
    remarque = "y non compté comme voyelle (variante acceptée)" if sans_y and not avec_y else ""
    return [Test("« Yoyo » : 4 voyelles (2 si y non compté)", ok, "" if ok else sortie[-200:],
                 remarque=remarque)]

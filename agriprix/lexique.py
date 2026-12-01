"""Lexique des noms de produits et de lieux en langues locales (fon, yoruba).

Règle d'or : le LLM comprend la phrase, mais le nom du produit ou du lieu est
fixé ici, par correspondance exacte (sans accents ni casse), jamais approchée.
Les mots « a_valider » sont appliqués mais attendent la relecture d'un locuteur ;
les « candidat » sont ignorés tant qu'ils ne sont pas validés.
"""

import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

FICHIER = Path(__file__).with_name("lexique_local.csv")
APPLIQUES = ("valide", "a_valider")
_EQUIV = str.maketrans({"ɔ": "o", "ɛ": "e", "ɖ": "d", "ɓ": "b", "ŋ": "n"})


def normaliser(texte):
    """Minuscules, sans accents ni points souscrits."""
    t = unicodedata.normalize("NFD", str(texte).lower().translate(_EQUIV))
    return "".join(c for c in t if not unicodedata.combining(c))


@lru_cache(maxsize=1)
def charger():
    """{(langue, type): {mot normalisé: canonique}}."""
    table = {}
    with open(FICHIER, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["statut"] in APPLIQUES:
                cle = (r["langue"], r["type"])
                table.setdefault(cle, {})[normaliser(r["mot"])] = r["canonique"]
    return table


def trouver(texte, langue):
    """{'produit': ..., 'lieu': ...} : mots entiers du texte présents dans le lexique."""
    trouve = {}
    mots = re.findall(r"\w+(?:-\w+)*", normaliser(texte))
    for type_ in ("produit", "lieu"):
        table = charger().get((langue, type_), {})
        for m in mots:
            if m in table:
                trouve[type_] = table[m]
                break
    return trouve


def imposer(extraction, texte, langue):
    """Le lexique l'emporte sur le produit ou le lieu proposés par le LLM."""
    trouve = trouver(texte, langue)
    if not trouve:
        return extraction
    return {**(extraction or {}), **trouve}

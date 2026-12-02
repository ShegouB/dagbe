"""Lexique des noms de produits et de lieux en langues locales (fon, yoruba).

Règle d'or : le LLM comprend la phrase, mais le nom du produit ou du lieu est
fixé ici, par correspondance exacte (sans accents ni casse), jamais approchée.
Les mots « a_valider » sont appliqués mais attendent la relecture d'un locuteur ;
les « ton_exact » ne sont reconnus qu'avec leurs tons (ex. sǔ « chou » ≠ sú « payer ») ;
les « ambigu » et les « candidat » sont ignorés tant qu'ils ne sont pas validés.
"""

import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

FICHIER = Path(__file__).with_name("lexique_local.csv")
APPLIQUES = ("valide", "a_valider", "ton_exact")
_EQUIV = str.maketrans({"ɔ": "o", "ɛ": "e", "ɖ": "d", "ɓ": "b", "ŋ": "n"})


def normaliser(texte):
    """Minuscules, sans accents ni points souscrits."""
    t = unicodedata.normalize("NFD", str(texte).lower().translate(_EQUIV))
    return "".join(c for c in t if not unicodedata.combining(c))


def _francais(ligne):
    """Nom français du registre : `mot_fr` (précis) sinon `canonique`, sans parenthèses."""
    nom = (ligne.get("mot_fr") or ligne["canonique"]).split("(")[0].strip()
    return nom or ligne["canonique"]


def _mots(texte):
    return re.findall(r"\w+", normaliser(texte))


def _mots_exacts(texte):
    """Mots avec leurs tons (minuscules, forme composée) pour les entrées « ton_exact »."""
    t = unicodedata.normalize("NFC", str(texte).lower())
    return re.findall(r"[\w\u0300-\u036f]+", t)


@lru_cache(maxsize=1)
def charger():
    """{(langue, type): {expression normalisée (mots séparés par un espace): nom français}}."""
    table = {}
    with open(FICHIER, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["statut"] in APPLIQUES:
                if r["statut"] == "ton_exact":
                    cle = (r["langue"], r["type"], "exact")
                    mot = " ".join(_mots_exacts(r["mot"]))
                else:
                    cle = (r["langue"], r["type"])
                    mot = " ".join(_mots(r["mot"]))
                table.setdefault(cle, {})[mot] = _francais(r)
    return table


def _chercher(mots, table):
    """Plus longue expression du lexique présente dans les mots (mots entiers), sinon None."""
    if not table:
        return None
    longueur = max(len(k.split()) for k in table)
    for n in range(min(longueur, len(mots)), 0, -1):
        for i in range(len(mots) - n + 1):
            k = " ".join(mots[i : i + n])
            if k in table:
                return table[k]
    return None


def trouver(texte, langue):
    """{'produit': ..., 'lieu': ...} : expressions du texte présentes dans le lexique de la langue."""
    mots, exacts, trouve = _mots(texte), _mots_exacts(texte), {}
    for type_ in ("produit", "lieu"):
        r = _chercher(mots, charger().get((langue, type_), {})) or _chercher(
            exacts, charger().get((langue, type_, "exact"), {})
        )
        if r:
            trouve[type_] = r
    return trouve


def produit_toutes_langues(texte):
    """Produit reconnu dans n'importe quelle langue du lexique (sert quand la langue n'a pas été choisie)."""
    mots, exacts = _mots(texte), _mots_exacts(texte)
    for cle, table in charger().items():
        if cle[1] == "produit":
            r = _chercher(exacts if len(cle) == 3 else mots, table)
            if r:
                return r
    return None


def imposer(extraction, texte, langue):
    """Le lexique l'emporte sur le produit ou le lieu proposés par le LLM."""
    trouve = trouver(texte, langue)
    if not trouve:
        return extraction
    return {**(extraction or {}), **trouve}


def nom_local(francais, langue, type_="produit"):
    """Nom local d'un produit ou d'un lieu (première entrée validée du lexique), sinon None."""
    cible = " ".join(_mots(francais))
    with open(FICHIER, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if (
                r["langue"] == langue
                and r["type"] == type_
                and r["statut"] in ("valide", "a_valider")
                and " ".join(_mots(_francais(r))) == cible
            ):
                return r["mot"]
    return None

"""Nombres dits en fon : mots de base relus (ou à relire) dans `nombres_fon.csv`, assemblage par addition.

Les 0 à 19, les dizaines (20 à 90), 100, 200, 400 et 800 sont des mots du tableau ; tout autre nombre est la somme de
ces blocs, du plus grand au plus petit, comme dans la liste de référence (corpus/nombres_a_traduire.csv) :
    250 = 200 + 50          999 = 800 + 100 + 80 + 19          2025 = akpó (1 000) × 2, puis 25
Le mot « nukún » relie un bloc à un « 1 » final (vingt et un, cent un…). Au-dessus de 1 000 on compte en milliers (akpó),
au-dessus d'un million en « livi ».

Statuts : « valide » (relu par un locuteur) ; « ia_a_verifier » (écrit par une IA, utilisé en attendant la relecture ;
REPONSES_IA=0 ne garde que les mots relus). Si un mot manque, `ecrire` renvoie None : jamais de mélange avec le français.
"""

import csv
import os
from functools import lru_cache
from pathlib import Path

FICHIER = Path(__file__).with_name("nombres_fon.csv")
BLOCS = (800, 400, 200, 100, 80, 70, 60, 50, 40, 30, 20)
MAX = 999_999_999


def _acceptes():
    return ("valide",) if os.getenv("REPONSES_IA") == "0" else ("valide", "ia_a_verifier")


@lru_cache(maxsize=4)
def _lire(ok):
    with open(FICHIER, encoding="utf-8", newline="") as f:
        return {r["n"]: r["fon"].strip() for r in csv.DictReader(f) if r["statut"] in ok and r["fon"].strip()}


def _table():
    return _lire(_acceptes())


def mot(cle):
    """Mot à part : « virgule », « pour_cent », « franc »."""
    return _table().get(cle)


def _moins_de_mille(n, t):
    """0 < n < 1000 en blocs ; None si un mot manque. Un reste de 1 après un bloc se dit « nukún ɖokpó »."""
    morceaux = []
    for b in BLOCS:
        while n >= b:
            if str(b) not in t:
                return None
            morceaux.append(t[str(b)])
            n -= b
    if n:
        if n == 1 and morceaux:
            if "nukun" not in t:
                return None
            morceaux.append(t["nukun"])
        if str(n) not in t:
            return None
        morceaux.append(t[str(n)])
    return morceaux


def _moins_de_million(n, t):
    mille, reste = divmod(n, 1000)
    if mille == 0:
        return _moins_de_mille(reste, t) if reste else []
    if "akpo" not in t:
        return None
    morceaux = [t["akpo"]]
    if mille > 1:
        q = _moins_de_mille(mille, t)
        if q is None:
            return None
        morceaux += q
    elif reste > 1:
        morceaux.append(t["1"])  # « akpó ɖokpó » avant un reste plus grand que 1
    if reste:
        r = [t["nukun"], t["1"]] if (reste == 1 and mille == 1) else _moins_de_mille(reste, t)
        if r is None or ("nukun" not in t and reste == 1 and mille == 1):
            return None
        morceaux += r
    return morceaux


def ecrire(n):
    """Nombre entier (0 à 999 999 999) en fon, ou None s'il manque un mot."""
    n = int(round(n))
    t = _table()
    if n < 0 or n > MAX or "0" not in t:
        return None
    if n == 0:
        return t["0"]
    if n < 20:
        return t.get(str(n))
    million, reste = divmod(n, 1_000_000)
    morceaux = []
    if million:
        if "livi" not in t:
            return None
        q = _moins_de_million(million, t)
        if q is None:
            return None
        morceaux += [t["livi"]] + q
    if reste:
        r = _moins_de_million(reste, t)
        if r is None:
            return None
        morceaux += r
    return " ".join(morceaux)

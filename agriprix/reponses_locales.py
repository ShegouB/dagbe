"""Réponses parlées dans une langue locale (fon, yoruba), à partir de phrases traduites par un locuteur.

Règle d'or : on ne traduit jamais librement avec un modèle. Les phrases à trous viennent de `reponses_locales.csv`
(colonnes `fon`, `yo`), écrites et relues par un locuteur ; le code y insère les chiffres, les noms de produits et de marchés.
Si une phrase manque dans la langue, Dagbé répond en français : jamais de demi-traduction.
Statuts : « valide » (relue par un locuteur), « ia_a_verifier » (écrite par une IA, utilisée en attendant la relecture ;
`REPONSES_IA=0` la désactive), « a_traduire » (ignorée).
Les nombres sont dits en français (les prix se disent ainsi sur les marchés) tant qu'un locuteur n'a pas validé des
nombres en fon : à confirmer.
"""

import csv
import os
import re
from functools import lru_cache
from pathlib import Path

from . import core, lexique, nombres_fon

FICHIER = Path(__file__).with_name("reponses_locales.csv")
LANGUES = ("fon", "yo")


def statuts_acceptes():
    """« valide » (relu par un locuteur) ; « ia_a_verifier » (écrit par une IA, pas encore relu) sauf REPONSES_IA=0."""
    return ("valide",) if os.getenv("REPONSES_IA") == "0" else ("valide", "ia_a_verifier")


def _table():
    """{id: {'fon': ..., 'yo': ...}} : phrases utilisables (cases vides et statut « a_traduire » ignorés)."""
    ok = statuts_acceptes()
    return _lire(ok)


@lru_cache(maxsize=4)
def _lire(ok):
    with open(FICHIER, encoding="utf-8", newline="") as f:
        return {
            r["id"]: {lg: r[lg].strip() for lg in LANGUES if r[lg].strip()}
            for r in csv.DictReader(f)
            if r["statut"] in ok
        }


def traduit(id_, langue):
    """Phrase à trous dans la langue, ou None si elle n'est pas encore traduite."""
    return _table().get(id_, {}).get(langue)


class Manque(Exception):
    """Une phrase nécessaire n'est pas traduite : on retombera sur le français."""


def dire(id_, langue, **p):
    """Phrase remplie ; lève Manque si elle n'est pas traduite."""
    gabarit = traduit(id_, langue)
    if gabarit is None:
        raise Manque(id_)
    return gabarit.format(**p)


# ----------------------------------------------------------------------------- segments : fon pour la phrase, français pour les chiffres
FRANCAIS = {"qte", "prix", "offre", "cout", "marge", "perte", "gain", "lieu", "marche", "km", "n", "ecart"}


def mixte():
    """NOMBRES_FRANCAIS=1 : chiffres et lieux dits en français au milieu de la phrase (déconseillé : deux voix)."""
    return os.getenv("NOMBRES_FRANCAIS") == "1"
_TROU = re.compile(r"\{(\w+)\}")


def _fusionner(segments):
    """Fusionne les morceaux voisins de même langue ; retire les vides."""
    sortie = []
    for lg, t in segments:
        t = str(t).strip().lstrip(".,;:!?").strip()  # la ponctuation d'une phrase coupée ne se prononce pas
        if not t:
            continue
        if sortie and sortie[-1][0] == lg:
            sortie[-1] = (lg, sortie[-1][1] + " " + t)
        else:
            sortie.append((lg, t))
    return sortie


def seg(id_, langue, **p):
    """Phrase en segments [(langue, texte)] : mots de la phrase en `langue`, quantités, prix, gains et lieux en français.

    Une valeur peut être une liste de segments (ex. la date : mois en fon, année en français).
    """
    gabarit = traduit(id_, langue)
    if gabarit is None:
        raise Manque(id_)
    sortie, pos = [], 0
    for m in _TROU.finditer(gabarit):
        sortie.append((langue, gabarit[pos : m.start()]))
        v = p[m.group(1)]
        if isinstance(v, list):
            sortie.extend(v)
        else:
            sortie.append(("fr" if mixte() and m.group(1) in FRANCAIS else langue, v))
        pos = m.end()
    sortie.append((langue, gabarit[pos:]))
    return _fusionner(sortie)


def texte_de(segments):
    return " ".join(t for _, t in segments)


# ----------------------------------------------------------------------------- nombres dits en français
_UNITES = (
    "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze "
    "quinze seize dix-sept dix-huit dix-neuf"
).split()
_DIZAINES = {
    2: "vingt",
    3: "trente",
    4: "quarante",
    5: "cinquante",
    6: "soixante",
}


def _moins_de_cent(n):
    if n < 20:
        return _UNITES[n]
    d, u = divmod(n, 10)
    if d in _DIZAINES:
        base = _DIZAINES[d]
        if u == 0:
            return base
        return base + (" et un" if u == 1 else "-" + _UNITES[u])
    if d == 7:  # 70-79 : soixante-dix...
        return "soixante et onze" if u == 1 else "soixante-" + _UNITES[10 + u]
    if n == 80:
        return "quatre-vingts"
    return "quatre-vingt-" + _UNITES[n - 80]  # 81-99


def _moins_de_mille(n):
    c, r = divmod(n, 100)
    if c == 0:
        return _moins_de_cent(r)
    tete = "cent" if c == 1 else _UNITES[c] + " cent" + ("s" if r == 0 else "")
    return tete if r == 0 else tete + " " + _moins_de_cent(r)


def nombre_parle(n):
    """Entier en toutes lettres, en français (0 à 999 999 999)."""
    n = int(round(n))
    if n < 0:
        return "moins " + nombre_parle(-n)
    if n < 1000:
        return _moins_de_mille(n)
    morceaux = []
    for valeur, un, pluriel in ((1_000_000, "un million", "millions"), (1000, "mille", "mille")):
        q, n = divmod(n, valeur)
        if q:
            if valeur == 1000:
                morceaux.append("mille" if q == 1 else _moins_de_mille(q).removesuffix("s") + " mille")
            else:
                morceaux.append(un if q == 1 else _moins_de_mille(q) + " " + pluriel)
    if n:
        morceaux.append(_moins_de_mille(n))
    return " ".join(morceaux)


def _decimal_parle(x):
    """Pourcentage : « douze virgule cinq »."""
    entier, _, frac = f"{abs(x):g}".partition(".")
    return nombre_parle(int(entier)) + (
        " virgule " + " ".join(_UNITES[int(c)] for c in frac) if frac else ""
    )


def nb(n, langue):
    """Nombre dit dans la langue de la réponse ; lève Manque s'il n'existe pas en fon (jamais de mélange)."""
    if mixte():
        return nombre_parle(n)
    dit = nombres_fon.ecrire(n)
    if dit is None:
        raise Manque(f"nombre {int(round(n))}")
    return dit


def pct(x, langue):
    """Pourcentage (« douze virgule cinq ») dans la langue ; lève Manque si un mot manque."""
    if mixte():
        return _decimal_parle(x)
    entier, _, frac = f"{abs(x):g}".partition(".")
    if not frac:
        return nb(int(entier), langue)
    virgule = nombres_fon.mot("virgule")
    if virgule is None:
        raise Manque("virgule")
    return " ".join([nb(int(entier), langue), virgule] + [nb(int(c), langue) for c in frac])


def lieu_dit(nom, langue):
    """Nom du lieu pour la voix : en français en mode mixte, sinon nom local du lexique, sinon le nom tel quel."""
    return nom if mixte() else (lexique.nom_local(nom, langue, "lieu") or nom)


# ----------------------------------------------------------------------------- réponse parlée
def _nom(francais, langue):
    """Nom local du produit s'il est au lexique, sinon le nom français (jamais d'invention)."""
    return lexique.nom_local(francais, langue) or francais


def _date(d, langue):
    from datetime import datetime

    x = datetime.strptime(str(d)[:10], "%Y-%m-%d")
    return [(langue, dire(f"mois_{x.month}", langue)), ("fr" if mixte() else langue, nb(x.year, langue))]


def rediger_vocal(r, langue):
    """Réponse parlée, en segments [(langue, texte)], pour un résultat `core.conseiller` « ok » ; lève Manque si une phrase manque."""
    d, ref, v, opts = r["donnees"], r.get("reference"), r.get("verdict_offre"), r.get("options")
    qte, offre, cout = d["quantite_kg"], d.get("prix_propose_kilo"), d.get("cout_revient_kilo")
    produit, lieu = _nom(core.label(d["produit"]), langue), lieu_dit(d["lieu"], langue)
    V = seg("pour", langue, qte=nb(qte, langue), produit=produit, lieu=lieu)
    if ref:
        if ref["source"] == "collecte":
            V.extend(seg("ref_collecte", langue, lieu=lieu, prix=nb(ref["prix"], langue), n=nb(ref["n_contrib"], langue)))
        else:
            t = (ref["type"] or "").lower()
            type_ = dire("t_detail" if t == "retail" else "t_gros" if t == "wholesale" else "t_prix", langue)
            V.extend(seg("ref_hdx", langue, lieu=lieu, prix=nb(ref["prix"], langue), type=type_, date=_date(ref["date"], langue)))
    if v:
        e = pct(v["ecart_pct"], langue)
        if v["niveau"] == "inférieure":
            V.extend(seg("offre_inferieure_min" if v["sous_minimum_12_mois"] else "offre_inferieure", langue, ecart=e))
        elif v["niveau"] == "supérieure":
            V.extend(seg("offre_superieure", langue, ecart=e))
        else:
            V.extend(seg("offre_proche_plus" if v["ecart_pct"] >= 0 else "offre_proche_moins", langue, ecart=e))
    if cout and offre:
        marge = (offre - cout) * qte
        if marge >= 0:
            V.extend(seg("marge_positive", langue, cout=nb(cout, langue), marge=nb(marge, langue)))
        else:
            V.extend(seg("marge_negative", langue, cout=nb(cout, langue), perte=nb(-marge, langue)))
    elif offre and not cout:
        V.extend(seg("demander_cout", langue))
    if opts:
        rs = r["resume"]
        if rs["ailleurs"]:
            cible = dire("cible_offre" if rs["base_est_offre"] else "cible_place", langue)
            V.extend(seg("meilleur_ailleurs", langue, marche=lieu_dit(rs["meilleure"], langue), km=nb(rs["distance_km"], langue), gain=nb(rs["gain_fcfa"], langue), cible=cible))
        elif opts[0]["est_offre_recue"] or opts[0]["distance_km"] == 0:
            V.extend(seg("meilleur_sur_place", langue))
        else:
            V.extend(seg("meilleur_net", langue, marche=lieu_dit(opts[0]["marche"], langue)))
    V.extend(seg("decision" if (ref or opts) else "pas_assez", langue))
    return _fusionner(V)


def localiser(r, langue):
    """Copie de la réponse `core.conseiller` avec la phrase parlée dans la langue, si elle est entièrement traduite.

    Ajoute `langue_reponse` (« fon », « yo » ou « fr ») et `reponse_segments` : [[langue, texte], ...] où les
    quantités, prix, gains et lieux sont en français (le front les lit avec une voix française).
    Les détails chiffrés affichés restent en français.
    """
    sortie = {**r, "langue_reponse": "fr"}
    if langue not in LANGUES:
        return sortie
    try:
        s, d = r.get("status"), r.get("donnees") or {}
        if s == "needs_info":
            champ = (r.get("state") or {}).get("attendu", [None])[0]
            segments = seg({"produit": "q_produit", "lieu": "q_lieu", "quantite_kg": "q_quantite"}[champ], langue)
        elif s == "confirm":
            offre = d.get("prix_propose_kilo")
            segments = seg(
                "confirmer_offre" if offre else "confirmer", langue,
                qte=nb(d["quantite_kg"], langue), produit=_nom(core.label(d["produit"]), langue),
                lieu=lieu_dit(d["lieu"], langue), offre=nb(offre or 0, langue),
            )
        elif s == "ok":
            segments = rediger_vocal(r, langue)
        else:
            return sortie
    except (Manque, KeyError, ValueError, TypeError):
        return sortie
    sortie["reponse_vocale"] = texte_de(segments)
    if s != "ok":
        sortie["reponse_texte"] = sortie["reponse_vocale"]
    sortie["reponse_segments"] = [list(x) for x in segments]
    sortie["langue_reponse"] = langue
    return sortie

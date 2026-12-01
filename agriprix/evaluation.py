"""Banc d'essai des langues locales : mesure si le PRODUIT, la QUANTITÉ, le LIEU et les PRIX sortent justes.

On ne mesure pas le taux d'erreur de mots : une phrase mal transcrite mais bien comprise est un succès,
et une phrase propre avec un prix faux est un échec grave. Une valeur INVENTÉE (attendu : rien, obtenu :
une valeur) est comptée à part, car c'est l'erreur que Dagbé s'interdit.
"""

import csv
import glob
import os
import re
import unicodedata

CHAMPS = ("produit", "quantite_kg", "lieu", "prix_propose_kilo", "cout_revient_kilo")
AUDIO = ("wav", "mp3", "m4a", "ogg", "webm", "flac")
# Noms du même produit au Bénin (le LLM peut renvoyer l'un ou l'autre)
SYNONYMES = [
    {"haricot", "niebe", "haricots", "niebes"},
    {"mais"},
    {"gari"},
    {"manioc"},
    {"igname"},
]


def norm(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    return re.sub(
        r"[^a-z0-9]", "", "".join(c for c in s if unicodedata.category(c) != "Mn")
    )


def _nombre(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def _vide(v):
    return v is None or str(v).strip() == ""


def comparer(champ, attendu, obtenu):
    """'ok' | 'faux' | 'manque' (valeur attendue absente) | 'invente' (valeur obtenue alors que rien n'est attendu)
    | 'ok_vide' (rien attendu, rien obtenu)."""
    if _vide(attendu):
        return "ok_vide" if _vide(obtenu) else "invente"
    if _vide(obtenu):
        return "manque"
    if champ in ("quantite_kg", "prix_propose_kilo", "cout_revient_kilo"):
        a, o = _nombre(attendu), _nombre(obtenu)
        return "ok" if a is not None and o is not None and abs(a - o) < 1e-9 else "faux"
    a, o = norm(attendu), norm(obtenu)
    if a == o or any(a in g and o in g for g in SYNONYMES):
        return "ok"
    return (
        "ok" if a and o and (a in o or o in a) and min(len(a), len(o)) >= 4 else "faux"
    )


def noter(attendu, obtenu):
    """Dict champ -> verdict, pour une phrase."""
    obtenu = obtenu or {}
    return {c: comparer(c, attendu.get(c), obtenu.get(c)) for c in CHAMPS}


def parfait(verdicts):
    return all(v in ("ok", "ok_vide") for v in verdicts.values())


def resume(lignes):
    """lignes : liste de dicts verdicts. Renvoie {phrases, parfaites, inventions, faux, manques, par_champ}."""
    n = len(lignes)
    par = {c: {"ok": 0, "faux": 0, "manque": 0, "invente": 0} for c in CHAMPS}
    for v in lignes:
        for c, x in v.items():
            if x in par[c]:
                par[c][x] += 1
    tot = lambda k: sum(p[k] for p in par.values())
    return {
        "phrases": n,
        "parfaites": sum(parfait(v) for v in lignes),
        "inventions": tot("invente"),
        "faux": tot("faux"),
        "manques": tot("manque"),
        "par_champ": par,
    }


def charger(dossier):
    """Fusionne attendus.csv et a_traduire.csv (par id). Renvoie la liste de dicts."""

    def lire(nom):
        with open(os.path.join(dossier, nom), encoding="utf-8-sig", newline="") as f:
            return {r["id"]: r for r in csv.DictReader(f)}

    att, tra = lire("attendus.csv"), lire("a_traduire.csv")
    out = []
    for i, a in att.items():
        t = tra.get(i, {})
        out.append(
            {
                **a,
                "traduction_fon": (t.get("traduction_fon") or "").strip(),
                "traduction_yoruba": (t.get("traduction_yoruba") or "").strip(),
                "locuteur": (t.get("locuteur") or "").strip(),
            }
        )
    return out


def audios(dossier_audio, id_, langue):
    """Fichiers P01_fon*.ext (un par locuteur), triés."""
    trouves = []
    for ext in AUDIO:
        trouves += glob.glob(os.path.join(dossier_audio, f"{id_}_{langue}*.{ext}"))
    return sorted(trouves)


def evaluer(lignes, obtenir_texte, extraire, pause=0.0, dormir=None):
    """Passe chaque phrase dans une chaîne et la note.

    obtenir_texte(ligne) -> texte français (ou None si la phrase n'est pas prête : traduction ou audio manquants)
    extraire(texte_fr)   -> dict des CLES (ou None si le LLM n'a rien donné)
    Une exception d'un service est notée « erreur » et NE compte PAS comme une phrase réussie ni comme une invention.
    """
    import time

    dormir = dormir or time.sleep
    out = []
    for l in lignes:
        attendu = {c: l.get(c) for c in CHAMPS}
        try:
            texte = obtenir_texte(l)
            if texte is None:
                continue
            ext = extraire(texte)
            out.append(
                {
                    "id": l["id"],
                    "texte": texte,
                    "extraction": ext,
                    "verdicts": noter(attendu, ext),
                    "erreur": None,
                }
            )
        except (
            Exception
        ) as e:  # service en panne, quota, audio illisible : on garde la trace et on continue
            out.append(
                {
                    "id": l["id"],
                    "texte": None,
                    "extraction": None,
                    "verdicts": None,
                    "erreur": f"{type(e).__name__}: {e}",
                }
            )
        if pause:
            dormir(pause)
    return out


def resumer_essai(resultats):
    """Résumé d'un essai : erreurs de service à part, le reste via resume()."""
    ok = [r["verdicts"] for r in resultats if r["verdicts"]]
    r = resume(ok)
    r["erreurs_service"] = sum(1 for x in resultats if x["erreur"])
    return r

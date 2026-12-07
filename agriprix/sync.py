"""Mise à jour automatique des prix HDX : API HAPI -> base Neon (et/ou fichier SQLite embarqué).

  python -m agriprix.sync                          # API -> Neon (DATABASE_URL requise)
  python -m agriprix.sync --fichier data/prices.db # + régénère la copie embarquée (remplace build_data.py + CSV)
  python -m agriprix.sync --sans-neon --fichier data/prices.db
  python -m agriprix.sync --force                  # passe outre les garde-fous ci-dessous

Garde-fous (on ne remplace jamais de bonnes données par de mauvaises) : on refuse un jeu de données trop petit, ou
dont le nombre de lignes chute de plus de moitié, ou dont le relevé le plus récent est plus ancien qu'avant.
En cas de refus ou de panne de HDX, l'application continue avec la dernière copie valide.
"""

import argparse
import os
import sys

from pathlib import Path

from . import hdx, instad, store

DOSSIER_INSTAD = Path(__file__).resolve().parent.parent / "data" / "instad"

MIN_LIGNES = int(os.getenv("HDX_MIN_LIGNES", "200"))


def executer(ecrire_neon=None, fichier=None, force=False, session=None, pause=2.0):
    """Renvoie {'ok': bool, 'message': str, ...}. Ne lève pas d'exception pour une panne HDX ou Neon."""
    ecrire_neon = store.configure() if ecrire_neon is None else ecrire_neon
    try:
        rows = hdx.telecharger(session=session, pause=pause)
        lignes, debut, dmax = hdx.construire_lignes(rows)
    except hdx.HdxIndisponible as e:
        return _echec(f"HDX indisponible : {e}", ecrire_neon)
    res = {
        "ok": True,
        "lignes": len(lignes),
        "debut": debut,
        "date_max": dmax,
        "recues": len(rows),
        "neon": None,
        "fichier": None,
    }

    if len(lignes) < MIN_LIGNES and not force:
        return _echec(
            f"seulement {len(lignes)} prix exploitables (minimum {MIN_LIGNES}) : copie non remplacée",
            ecrire_neon,
            res,
        )

    res["instad"] = 0
    extra, par_date = [], {}
    if ecrire_neon:
        try:  # relevés cumulés dans Neon (chargés à la main)
            for r in store.lire_prix_instad():
                par_date.setdefault(r[7], []).append(tuple(r))
        except store.StoreIndisponible:
            pass  # INStaD facultatif : la copie HDX seule reste valable
    try:  # relevés déposés dans data/instad/ (un simple git push) : priment sur Neon pour la même semaine
        fich, erreurs = instad.lire_dossier(DOSSIER_INSTAD)
    except Exception:  # noqa: BLE001
        fich, erreurs = [], []
    for r in fich:
        par_date.setdefault(r[7], [])
    for d in {r[7] for r in fich}:
        par_date[d] = [r for r in fich if r[7] == d]
    res["instad_erreurs"] = erreurs
    for d in par_date:
        extra.extend(par_date[d])
    if extra:
        lignes = sorted(lignes + extra, key=lambda l: (l[0], l[1], str(l[2]), l[7], str(l[6])))
        dmax = max(dmax, max(l[7] for l in extra))
        res["instad"] = len(extra)
        res["lignes"], res["date_max"] = len(lignes), dmax
    if ecrire_neon:
        try:
            avant = store.etat_prix_hdx()
            if avant and avant.get("version") and not force:
                if avant["lignes"] and len(lignes) < 0.5 * avant["lignes"]:
                    return _echec(
                        f"{len(lignes)} prix contre {avant['lignes']} avant : chute suspecte, copie non remplacée",
                        True,
                        res,
                    )
                if avant["date_max"] and dmax < avant["date_max"]:
                    return _echec(
                        f"relevé le plus récent {dmax} plus ancien que celui déjà en base ({avant['date_max']}) : copie non remplacée",
                        True,
                        res,
                    )
            store.remplacer_prix_hdx(lignes, dmax)
            res["neon"] = "mis à jour"
        except store.StoreIndisponible as e:
            return _echec(f"base Neon indisponible ({e})", False, res)

    if fichier:
        ancienne = hdx.signature(fichier)
        # le fichier embarqué n'est réécrit que si son contenu change (évite des commits Git inutiles)
        hdx.ecrire_sqlite(lignes, fichier)
        nouvelle = hdx.signature(fichier)
        res["fichier"] = "inchangé" if ancienne == nouvelle else "mis à jour"
    res["message"] = f"{len(lignes)} prix gardés ({debut} -> {dmax})" + (f", dont {res['instad']} INStaD." if res["instad"] else ".")
    return res


def _echec(message, noter, res=None):
    if noter:
        store.noter_echec(message)
    return {**(res or {}), "ok": False, "message": message}


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--fichier", help="régénère aussi ce fichier SQLite (ex. data/prices.db)"
    )
    p.add_argument(
        "--sans-neon", action="store_true", help="n'écrit pas dans la base Neon"
    )
    p.add_argument("--force", action="store_true", help="ignore les garde-fous")
    a = p.parse_args(argv)
    r = executer(
        ecrire_neon=False if a.sans_neon else None, fichier=a.fichier, force=a.force
    )
    print(("OK : " if r["ok"] else "ÉCHEC : ") + r["message"])
    for k in ("neon", "fichier"):
        if r.get(k):
            print(f"  {k} : {r[k]}")
    if r["ok"] and not r.get("neon") and not r.get("fichier"):
        print("  (simulation : ni DATABASE_URL ni --fichier, rien n'a été écrit)")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

"""Prix hebdomadaires de détail de l'INStaD (Bénin) : lecture des relevés Word « Maquette de publications hebdo ».

Chaque semaine l'INStaD publie un fichier Word : un tableau « produit × ville » (prix moyen en FCFA et variation).
Ce module le transforme en lignes du même schéma que les prix HDX (`hdx.SCHEMA`), pour qu'elles servent de prix de
référence plus récents. Aucune devinette : un produit non listé dans PRODUITS, une unité autre que le kilogramme ou
une case vide sont ignorés.

  python -m agriprix.instad releve1.docx releve2.docx            # lit et affiche, n'écrit rien
  python -m agriprix.instad releve.docx --neon                   # + enregistre dans Neon (cumul, sans doublon)
  python -m agriprix.instad releve.docx --neon --synchroniser    # + republie tout de suite la copie des prix
"""

import argparse
import re
import sys
from datetime import date

SOURCE = "INStaD"
MARCHE = "INStaD"

# Libellé INStaD (sans l'unité) -> nom EXACT du registre (noms WFP/HDX). Seuls les produits vendus au kilogramme.
PRODUITS = {
    "maïs séché en grains vendu au détail": "Maize (white)",
    "riz en grains longs vendu au détail": "Rice (imported)",
    "sorgho": "Sorghum (red)",
    "mil": "Millet",
    "gari 2ème qualité": "Cassava meal (gari)",
    "haricot blanc": "Beans (white)",
    "ignames": "Yams",
    "tomate fraiche": "Tomatoes",
    "piment frais au kg": "Peppers (fresh)",
    "oignon frais rond": "Onions",
}

# Villes de l'INStaD (coordonnées approximatives du centre-ville)
VILLES = {
    "Cotonou": (6.365, 2.418),
    "Porto-Novo": (6.497, 2.605),
    "Parakou": (9.337, 2.630),
    "Natitingou": (10.304, 1.379),
    "Bohicon": (7.178, 2.067),
    "Lokossa": (6.639, 1.716),
}

_MOIS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}  # fmt: skip

_PERIODE = re.compile(
    r"du\s+(\d{1,2})(?:\s+([a-zéûô]+))?(?:\s+(\d{4}))?\s+au\s+(\d{1,2})\s+([a-zéûô]+)\s+(\d{4})",
    re.IGNORECASE,
)
_UNITE = re.compile(r"\(\s*1\s*(kg|l|g)\s*\)\s*$", re.IGNORECASE)


class ReleveIllisible(Exception):
    pass


def _nettoyer(t):
    return re.sub(r"\s+", " ", (t or "").replace("\xa0", " ")).strip()


def fin_de_semaine(texte):
    """« semaine du 16 au 22 novembre 2026 » -> '2026-11-22' ; gère « du 30 novembre au 06 décembre 2026 »."""
    m = _PERIODE.search(_nettoyer(texte).lower())
    if not m:
        raise ReleveIllisible("période introuvable (« semaine du … au … »)")
    mois = _MOIS.get(m.group(5))
    if not mois:
        raise ReleveIllisible(f"mois inconnu : {m.group(5)}")
    try:
        return date(int(m.group(6)), mois, int(m.group(4))).isoformat()
    except ValueError:
        raise ReleveIllisible("date de fin invalide")


def nombre(t):
    """« 1 233 » -> 1233.0 ; « 36,7 » -> 36.7 ; vide, « - », « nd » -> None."""
    t = _nettoyer(t).replace(" ", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def lire_docx(chemin):
    """Renvoie (lignes au schéma `prices`, date de fin de semaine). Lève ReleveIllisible si le fichier n'a pas la
    forme attendue (mieux vaut refuser que stocker de travers)."""
    import docx  # import tardif : seul l'outil d'ingestion en a besoin, pas l'application

    d = docx.Document(str(chemin))
    periode = next(
        (p.text for p in d.paragraphs if "riode" in p.text and "semaine" in p.text.lower()), ""
    )
    fin = fin_de_semaine(periode)
    table = None
    for t in d.tables:
        if any("principales villes" in _nettoyer(c.text).lower() for r in t.rows[:2] for c in r.cells):
            table = t
            break
    if table is None:
        raise ReleveIllisible("tableau des villes introuvable")
    entetes = [_nettoyer(c.text) for c in table.rows[1].cells]
    cols = {i: v for i, v in enumerate(entetes) if v in VILLES}
    if not cols:
        raise ReleveIllisible("aucune ville reconnue dans l'en-tête")
    lignes = []
    for r in table.rows[2:]:
        cel = [_nettoyer(c.text) for c in r.cells]
        if len(cel) < 3 or cel[1].lower() != "prix":
            continue
        libelle = cel[0]
        u = _UNITE.search(libelle)
        if not u or u.group(1).lower() != "kg":
            continue
        produit = PRODUITS.get(_UNITE.sub("", libelle).strip().lower())
        if not produit:
            continue
        for i, ville in cols.items():
            prix = nombre(cel[i]) if i < len(cel) else None
            if prix is None or prix <= 0:
                continue
            lat, lon = VILLES[ville]
            lignes.append((produit, ville, MARCHE, "KG", "XOF", prix, "Retail", fin, "actual", lat, lon))
    if not lignes:
        raise ReleveIllisible("aucun prix exploitable")
    return lignes, fin


def lire_dossier(dossier):
    """Lit tous les .docx d'un dossier (ceux du dépôt Git : un `git push` suffit). Renvoie (lignes, erreurs).
    Un fichier illisible est signalé mais n'empêche ni les autres ni la synchronisation."""
    from pathlib import Path

    lignes, erreurs = [], []
    for f in sorted(Path(dossier).glob("*.docx")):
        try:
            lignes.extend(lire_docx(f)[0])
        except Exception as e:  # noqa: BLE001 : un mauvais fichier ne doit rien casser
            erreurs.append(f"{f.name} : {e}")
    return lignes, erreurs


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("fichiers", nargs="+")
    p.add_argument("--neon", action="store_true", help="enregistre dans la base Neon (DATABASE_URL requise)")
    p.add_argument("--synchroniser", action="store_true", help="republie ensuite la copie des prix (HDX + INStaD)")
    a = p.parse_args(argv)
    tout = []
    for f in a.fichiers:
        try:
            lignes, fin = lire_docx(f)
        except ReleveIllisible as e:
            print(f"REFUSÉ {f} : {e}")
            return 1
        print(f"{f} : {len(lignes)} prix, semaine finissant le {fin}")
        tout.extend(lignes)
    if a.neon:
        from . import store

        store.ajouter_prix_instad(tout)
        print(f"Enregistré dans Neon : {len(tout)} prix.")
        if a.synchroniser:
            from . import sync

            r = sync.executer()
            print(("OK : " if r["ok"] else "ÉCHEC : ") + r["message"])
            return 0 if r["ok"] else 1
    else:
        for l in tout[:6]:
            print("  ", l[:8])
        print("(simulation : rien n'a été écrit ; ajoutez --neon)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

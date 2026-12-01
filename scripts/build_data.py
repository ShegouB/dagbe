"""Construit data/prices.db (SQLite compacte, lecture seule) à partir du CSV HDX HAPI des prix alimentaires du Bénin.

(Méthode de secours : la mise à jour normale se fait par `python -m agriprix.sync --fichier data/prices.db`.)

Usage :  python scripts/build_data.py chemin/vers/hdx_hapi_food_price_ben.csv [sortie.db]

On ne garde que ce dont le calcul a besoin : prix en kilogramme, 15 derniers mois (par rapport à la date la plus
récente du fichier). Le fichier produit (quelques Mo) est à versionner avec le projet pour le déploiement Vercel.
"""

import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agriprix import hdx  # noqa: E402

if len(sys.argv) < 2:
    sys.exit(__doc__)
src = sys.argv[1]
dst = (
    Path(sys.argv[2])
    if len(sys.argv) > 2
    else Path(__file__).resolve().parent.parent / "data" / "prices.db"
)

with open(src, newline="", encoding="utf-8-sig") as f:
    rows = [
        r
        for r in csv.DictReader(f)
        if not str(next(iter(r.values()), "")).startswith("#")
    ]  # ligne de hashtags HDX
print(
    "Lignes lues :",
    len(rows),
    "| colonnes :",
    list(rows[0].keys()) if rows else "aucune",
)
lignes, debut, dmax = hdx.construire_lignes(rows)
if not lignes:
    sys.exit("Aucune ligne exploitable : vérifiez les noms de colonnes ci-dessus.")
hdx.ecrire_sqlite(lignes, dst)

c = sqlite3.connect(dst)
print(
    f"{len(lignes)} prix gardés ({debut} -> {dmax}) dans {dst} ({dst.stat().st_size // 1024} Ko)"
)
print(
    "produits :",
    [r[0] for r in c.execute("SELECT DISTINCT product FROM prices ORDER BY 1")],
)
print(
    "zones :",
    c.execute("SELECT COUNT(DISTINCT zone) FROM prices").fetchone()[0],
    "| avec coordonnées :",
    c.execute(
        "SELECT COUNT(DISTINCT zone) FROM prices WHERE lat IS NOT NULL"
    ).fetchone()[0],
)
print(
    "types de prix :",
    c.execute("SELECT price_type, COUNT(*) FROM prices GROUP BY 1").fetchall(),
)

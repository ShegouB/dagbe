"""Emplacement des dossiers du projet (data/, public/), quelle que soit la disposition des fichiers.

Deux dispositions existent : à plat (agriprix/ à côté de data/ et public/) et « équipe »
(src/agriprix/, avec data/ et public/ un niveau plus haut). On remonte donc jusqu'au premier
dossier qui contient data/ ou public/.
"""

from pathlib import Path


def trouver_racine(depart=None):
    """Premier dossier parent qui contient `data/` ou `public/`.

    Args:
        depart: Fichier ou dossier de départ (par défaut, ce module).

    Returns:
        Le dossier racine ; à défaut, le dossier parent du paquet.
    """
    debut = Path(depart or __file__).resolve()
    for dossier in debut.parents:
        if (dossier / "public").is_dir() or (dossier / "data").is_dir():
            return dossier
    return Path(__file__).resolve().parent.parent


RACINE = trouver_racine()

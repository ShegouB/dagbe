"""Fabrique les deux archives à livrer.

  python scripts/livrer.py v15 [dossier_de_sortie]

  - dagbe-principal-<v>.zip : le projet tel quel (dépôt Vercel indépendant).
  - dagbe-equipe-<v>.zip    : même code, rangé pour le Quality Guard du dépôt de l'équipe
                              (src/, tests/, dépendances à la racine de 01-agriculture/).

Les archives n'ont pas de dossier racine : on les extrait DANS le dossier voulu
(unzip -o archive.zip -d 01-agriculture). Jamais le .env, jamais data/prices.db (la vraie base reste chez vous).
Ce script n'est pas dans l'archive équipe.
"""

import sys
import zipfile
from pathlib import Path

PROJET = Path(__file__).resolve().parent.parent
IGNORES = {"__pycache__", ".pytest_cache", ".git", ".venv", "reports", ".mypy_cache"}
JAMAIS = {".env", "prices.db"}
EQUIPE_RACINE = {"tests", "corpus", "notebooks", "public", "data", "relais_whatsapp"}
EQUIPE_FICHIERS = {"requirements.txt", ".env.example"}
GITIGNORE_EQUIPE = ".env\n__pycache__/\n.pytest_cache/\nreports/\n.venv/\n"


def fichiers():
    """Chemins relatifs des fichiers du projet à livrer."""
    for p in sorted(PROJET.rglob("*")):
        rel = p.relative_to(PROJET)
        if not p.is_file() or IGNORES.intersection(rel.parts):
            continue
        if p.name in JAMAIS or p.suffix in (".pyc", ".zip"):
            continue
        yield rel


def chemin_equipe(rel):
    """Emplacement dans l'archive équipe, ou None si le fichier n'y va pas."""
    haut = rel.parts[0]
    if haut == "agriprix":
        return Path("src") / rel
    if rel.name == "app.py" and len(rel.parts) == 1:
        return Path("src") / "app.py"
    if rel.as_posix() == "docs_equipe/dagbe.md":
        return Path("docs") / "dagbe.md"  # présentation courte pour l'équipe (le README.md complet reste au dépôt principal)
    if haut in EQUIPE_RACINE or rel.as_posix() in EQUIPE_FICHIERS:
        return rel
    return None  # scripts/, vercel.json, .gitignore, LICENSE : propres au dépôt principal


def ecrire(sortie, paires, extras=()):
    """Écrit l'archive `sortie` à partir de paires (source, nom dans l'archive)."""
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as z:
        for src, nom in paires:
            z.write(PROJET / src, nom.as_posix())
        for nom, contenu in extras:
            z.writestr(nom, contenu)
    return sortie


def main(argv):
    """Construit les deux archives ; renvoie 0."""
    version = argv[0] if argv else "dev"
    dossier = Path(argv[1]) if len(argv) > 1 else PROJET.parent
    dossier.mkdir(parents=True, exist_ok=True)
    tous = list(fichiers())
    principal = ecrire(dossier / f"dagbe-principal-{version}.zip", [(r, r) for r in tous])
    paires = [(r, chemin_equipe(r)) for r in tous]
    equipe = ecrire(
        dossier / f"dagbe-equipe-{version}.zip",
        [(r, n) for r, n in paires if n is not None],
        extras=[("data/.gitkeep", ""), (".gitignore", GITIGNORE_EQUIPE)],
    )
    for z in (principal, equipe):
        sys.stdout.write(f"{z} ({z.stat().st_size // 1024} Ko)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

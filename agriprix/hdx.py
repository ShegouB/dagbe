"""Prix alimentaires du Bénin depuis l'API HDX HAPI (WFP) : téléchargement, tri, écriture SQLite.

Remplace l'ancienne étape manuelle « télécharger le CSV puis lancer build_data.py » : l'API renvoie les mêmes champs
que le CSV. Ce module ne dépend ni de la base Neon ni du reste de l'application.

Identifiant d'application (gratuit, sans compte) : variable HDX_APP_IDENTIFIER, ou HDX_EMAIL (l'identifiant est alors
calculé : base64("dagbe:" + e-mail)). Voir https://docs.humdata.org/build/hdx-apis/hapi/how-to-query-hapi
"""

import base64
import os
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

URL = "https://hapi.humdata.org/api/v2/food-security-nutrition-poverty/food-prices-market-monitor"
PAYS = "BEN"
MOIS_GARDES = 15
PAGE = 5000  # HAPI renvoie au plus 10 000 enregistrements par appel
PAGES_MAX = 200  # garde-fou contre une boucle infinie
SCHEMA = (
    "CREATE TABLE prices(product TEXT, zone TEXT, market TEXT, unit TEXT, currency TEXT, price REAL, "
    "price_type TEXT, date TEXT, price_flag TEXT, lat REAL, lon REAL)"
)


class HdxIndisponible(Exception):
    pass


def identifiant():
    v = os.getenv("HDX_APP_IDENTIFIER", "").strip()
    if v:
        return v
    mail = os.getenv("HDX_EMAIL", "").strip()
    if mail:
        return base64.b64encode(f"dagbe:{mail}".encode()).decode()
    raise HdxIndisponible("HDX_APP_IDENTIFIER (ou HDX_EMAIL) absent : voir le README.")


def _get(session, params, pause):
    derniere = None
    for essai in range(3):
        try:
            r = session.get(URL, params=params, timeout=30)
        except requests.RequestException as e:
            derniere = f"réseau : {type(e).__name__}"
        else:
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    raise HdxIndisponible("réponse HDX illisible (JSON attendu)")
            if r.status_code == 422:
                return r  # paramètre refusé : l'appelant décide (voir telecharger)
            if r.status_code not in (429, 500, 502, 503, 504):
                raise HdxIndisponible(f"HDX a répondu {r.status_code}")
            derniere = f"HDX a répondu {r.status_code}"
        if essai < 2:
            time.sleep(pause * 2**essai)
    raise HdxIndisponible(derniere or "HDX injoignable")


def telecharger(session=None, ident=None, pays=PAYS, mois=MOIS_GARDES, pause=2.0):
    """Toutes les lignes de prix du pays (liste de dictionnaires, champs identiques au CSV HDX).

    On demande d'abord seulement les `mois` derniers mois (plus rapide) ; si HDX refuse ce filtre, on télécharge tout.
    Le tri final (kg, 15 mois) est refait dans `construire_lignes`, donc le résultat est le même dans les deux cas.
    """
    session = session or requests.Session()
    ident = ident or identifiant()
    base = {
        "location_code": pays,
        "output_format": "json",
        "app_identifier": ident,
        "limit": PAGE,
    }
    depuis = (datetime.now() - timedelta(days=31 * (mois + 1))).strftime("%Y-%m-%d")
    filtre = {"reference_period_start_min": depuis}
    lignes, n = [], 0
    while n < PAGES_MAX:
        rep = _get(session, {**base, **filtre, "offset": n * PAGE}, pause)
        if not isinstance(
            rep, dict
        ):  # 422 : filtre non géré par HDX, on recommence sans
            if not filtre:
                raise HdxIndisponible("HDX a refusé la requête (422)")
            filtre, lignes, n = {}, [], 0
            continue
        page = rep.get("data")
        if not isinstance(page, list):
            raise HdxIndisponible("réponse HDX inattendue (champ « data » absent)")
        lignes.extend(page)
        if len(page) < PAGE:
            return lignes
        n += 1
    raise HdxIndisponible("trop de pages : arrêt de sécurité")


def _pick(r, *noms):
    for n in noms:
        if r.get(n) not in (None, ""):
            return r[n]
    return None


def construire_lignes(rows, mois=MOIS_GARDES):
    """Même tri que l'ancien build_data.py : prix au kilogramme, `mois` derniers mois (par rapport au relevé le plus
    récent). Renvoie (lignes triées, date de début, date la plus récente) ; lignes = tuples du schéma `prices`.
    """
    lignes = []
    for r in rows:
        try:
            prix = float(_pick(r, "price"))
        except (TypeError, ValueError):
            continue
        produit, unite = _pick(r, "commodity_name"), _pick(r, "unit")
        zone = _pick(
            r,
            "admin2_name",
            "provider_admin2_name",
            "admin1_name",
            "provider_admin1_name",
        )
        date = str(_pick(r, "reference_period_end", "reference_period_start") or "")[
            :10
        ]
        if (
            prix <= 0
            or not produit
            or not zone
            or not date
            or str(unite or "").lower() != "kg"
        ):
            continue
        lat, lon = _pick(r, "lat"), _pick(r, "lon")
        try:
            lat, lon = (float(lat) if lat is not None else None), (
                float(lon) if lon is not None else None
            )
        except ValueError:
            lat = lon = None
        lignes.append(
            (
                produit,
                zone,
                _pick(r, "market_name"),
                "KG",
                _pick(r, "currency_code"),
                prix,
                _pick(r, "price_type"),
                date,
                _pick(r, "price_flag"),
                lat,
                lon,
            )
        )
    if not lignes:
        return [], None, None
    dmax = max(l[7] for l in lignes)
    debut = (datetime.strptime(dmax, "%Y-%m-%d") - timedelta(days=30 * mois)).strftime(
        "%Y-%m-%d"
    )
    gardees = sorted(
        (l for l in lignes if l[7] >= debut),
        key=lambda l: (l[0], l[1], str(l[2]), l[7], str(l[6])),
    )
    return gardees, debut, dmax


def ecrire_sqlite(lignes, chemin):
    """Écrit un fichier SQLite (schéma `prices`) en remplaçant le précédent seulement une fois le nouveau complet."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + f".{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    try:
        db.execute(SCHEMA)
        db.executemany("INSERT INTO prices VALUES(?,?,?,?,?,?,?,?,?,?,?)", lignes)
        db.execute("CREATE INDEX ix_pz ON prices(product, zone, date)")
        db.execute("CREATE INDEX ix_z ON prices(zone)")
        db.commit()
        db.execute("VACUUM")
    finally:
        db.close()
    os.replace(tmp, chemin)


def signature(chemin):
    """(nombre de lignes, date max, somme des prix) d'un fichier : sert à ne réécrire que si le contenu a changé."""
    try:
        c = sqlite3.connect(
            f"file:{Path(chemin).resolve().as_posix()}?mode=ro", uri=True
        )
        try:
            n, d, s = c.execute(
                "SELECT COUNT(*), MAX(date), ROUND(SUM(price), 2) FROM prices"
            ).fetchone()
        finally:
            c.close()
        return n, d, s
    except Exception:
        return None

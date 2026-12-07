"""Stockage des contributions de prix (volontaires).

Sur Vercel le disque est en lecture seule : les contributions vont dans une base Postgres (Neon, gratuite, via
Vercel). Variable d'environnement : DATABASE_URL (ou POSTGRES_URL). Pour le développement et les tests, une URL
`sqlite:///chemin.db` fonctionne aussi.

Principe de résilience : si la base est absente ou en panne, `StoreIndisponible` est levée et l'application
continue de répondre avec la copie HDX embarquée (data/prices.db).
"""

import hashlib
import os
import sqlite3
from datetime import datetime, timedelta, timezone

CRITERE_OK = "ok"
CRITERE_A_VERIFIER = "a_verifier"
CRITERE_ATTENTE = (
    "en_attente"  # produit ou marché inconnu : attend la décision de l'administrateur
)
CRITERE_REJETE = "rejete"


class StoreIndisponible(Exception):
    pass


def _url():
    return os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""


def configure():
    return bool(_url())


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%S")


def hash_ip(ip):
    sel = os.getenv("IP_SALT", "dagbe")
    return hashlib.sha256((sel + str(ip or "?")).encode()).hexdigest()[:16]


_pret = set()


def _connexion():
    url = _url()
    if not url:
        raise StoreIndisponible("DATABASE_URL absente")
    try:
        if url.startswith("sqlite"):
            c = sqlite3.connect(url.split("///", 1)[1], timeout=5)
            ph, serial, reel = "?", "INTEGER PRIMARY KEY AUTOINCREMENT", "REAL"
        else:
            import psycopg  # import tardif : inutile en local sans Postgres

            c = psycopg.connect(url, connect_timeout=5)
            ph, serial, reel = "%s", "BIGSERIAL PRIMARY KEY", "DOUBLE PRECISION"
        if url not in _pret:
            c.execute(
                f"CREATE TABLE IF NOT EXISTS contributions(id {serial}, product TEXT NOT NULL, zone TEXT NOT NULL, "
                f"price {reel} NOT NULL, price_type TEXT NOT NULL, device TEXT NOT NULL, ip_hash TEXT NOT NULL, "
                f"status TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            c.execute(
                f"CREATE TABLE IF NOT EXISTS ajouts(id {serial}, kind TEXT NOT NULL, name TEXT NOT NULL, "
                f"lat {reel}, lon {reel}, created_at TEXT NOT NULL)"
            )
            c.execute(
                f"CREATE TABLE IF NOT EXISTS prix_hdx(product TEXT, zone TEXT, market TEXT, unit TEXT, currency TEXT, "
                f"price {reel}, price_type TEXT, date TEXT, price_flag TEXT, lat {reel}, lon {reel})"
            )
            c.execute(
                f"CREATE TABLE IF NOT EXISTS prix_instad(product TEXT, zone TEXT, market TEXT, unit TEXT, currency TEXT, "
                f"price {reel}, price_type TEXT, date TEXT, price_flag TEXT, lat {reel}, lon {reel})"
            )
            c.execute(
                f"CREATE TABLE IF NOT EXISTS synchro(id {serial}, started_at TEXT NOT NULL, ok INTEGER NOT NULL, "
                f"lignes INTEGER, date_max TEXT, message TEXT)"
            )
            c.execute(
                "CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, state TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            c.commit()
            _pret.add(url)
        return c, ph
    except StoreIndisponible:
        raise
    except Exception as e:
        raise StoreIndisponible(type(e).__name__) from e


def _sql(ph, requete):
    """Les requêtes sont écrites une seule fois, avec « ? » ; on adapte ici au style de la base (« %s » pour Postgres).
    Aucune valeur n'est insérée dans le texte : toutes passent par les paramètres de execute()."""
    return requete.replace("?", ph)


def _executer(sql_fn, *args):
    c = None
    try:
        c, ph = _connexion()
        return sql_fn(c, ph, *args)
    except StoreIndisponible:
        raise
    except Exception as e:
        raise StoreIndisponible(type(e).__name__) from e
    finally:
        if c is not None:
            try:
                c.close()
            except Exception:
                pass


def ajouter(produit, zone, prix, type_prix, device, ip_hash, statut):
    def f(c, ph):
        c.execute(
            _sql(ph, "INSERT INTO contributions(product,zone,price,price_type,device,ip_hash,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)"),
            (
                produit,
                zone,
                float(prix),
                type_prix,
                device,
                ip_hash,
                statut,
                iso(maintenant()),
            ),
        )
        c.commit()

    _executer(f)


def compter_24h(device, ip_hash):
    """(contributions de cet appareil, de cette adresse) sur les dernières 24 h."""
    depuis = iso(maintenant() - timedelta(hours=24))

    def f(c, ph):
        n1 = c.execute(
            _sql(ph, "SELECT COUNT(*) FROM contributions WHERE device=? AND created_at>=?"),
            (device, depuis),
        ).fetchone()[0]
        n2 = c.execute(
            _sql(ph, "SELECT COUNT(*) FROM contributions WHERE ip_hash=? AND created_at>=?"),
            (ip_hash, depuis),
        ).fetchone()[0]
        return n1, n2

    return _executer(f)


def recentes(jours=14):
    """Contributions retenues (status ok) des `jours` derniers jours : [(produit, zone, prix, type, date_iso, appareil)]."""
    depuis = iso(maintenant() - timedelta(days=jours))

    def f(c, ph):
        return c.execute(
            _sql(ph, "SELECT product, zone, price, price_type, created_at, device FROM contributions "
            "WHERE status=? AND created_at>=?"),
            (CRITERE_OK, depuis),
        ).fetchall()

    return _executer(f)


# ----------------------------------------------------------------------------- produits et marchés ajoutés par l'administrateur
def lire_ajouts():
    """[(kind, nom, lat, lon)] : kind = 'produit' ou 'zone'."""

    def f(c, ph):
        return c.execute(
            "SELECT kind, name, lat, lon FROM ajouts ORDER BY id"
        ).fetchall()

    return _executer(f)


def ajouter_ajout(kind, nom, lat=None, lon=None):
    def f(c, ph):
        if c.execute(
            _sql(ph, "SELECT 1 FROM ajouts WHERE kind=? AND name=?"), (kind, nom)
        ).fetchone():
            return False
        c.execute(
            _sql(ph, "INSERT INTO ajouts(kind,name,lat,lon,created_at) VALUES(?,?,?,?,?)"),
            (kind, nom, lat, lon, iso(maintenant())),
        )
        c.commit()
        return True

    return _executer(f)


def en_attente():
    """Contributions en attente : [(id, produit, zone, prix, type, date_iso)]."""

    def f(c, ph):
        return c.execute(
            _sql(ph, "SELECT id, product, zone, price, price_type, created_at FROM contributions "
            "WHERE status=? ORDER BY id"),
            (CRITERE_ATTENTE,),
        ).fetchall()

    return _executer(f)


def maj_contribution(ident, statut=None, produit=None, zone=None):
    def f(c, ph):
        if statut:
            c.execute(
                _sql(ph, "UPDATE contributions SET status=? WHERE id=?"), (statut, ident)
            )
        if produit:
            c.execute(
                _sql(ph, "UPDATE contributions SET product=? WHERE id=?"), (produit, ident)
            )
        if zone:
            c.execute(
                _sql(ph, "UPDATE contributions SET zone=? WHERE id=?"), (zone, ident)
            )
        c.commit()

    _executer(f)


# ----------------------------------------------------------------------------- copie des prix HDX (mise à jour automatique)
def remplacer_prix_hdx(lignes, date_max, message=""):
    """Remplace toute la copie des prix HDX en une seule transaction (tout ou rien) et note la synchronisation réussie."""

    def f(c, ph):
        cur = c.cursor()
        cur.execute("DELETE FROM prix_hdx")
        cur.executemany(_sql(ph, "INSERT INTO prix_hdx VALUES(?,?,?,?,?,?,?,?,?,?,?)"), lignes)
        cur.execute(
            _sql(ph, "INSERT INTO synchro(started_at, ok, lignes, date_max, message) VALUES(?,?,?,?,?)"),
            (iso(maintenant()), 1, len(lignes), date_max, message),
        )
        c.commit()

    _executer(f)


def ajouter_prix_instad(lignes):
    """Cumule les relevés INStaD (une semaine = une date) : relire un même relevé remplace ses lignes, sans doublon."""

    def f(c, ph):
        cur = c.cursor()
        for d in sorted({l[7] for l in lignes}):
            cur.execute(_sql(ph, "DELETE FROM prix_instad WHERE date=?"), (d,))
        cur.executemany(_sql(ph, "INSERT INTO prix_instad VALUES(?,?,?,?,?,?,?,?,?,?,?)"), lignes)
        c.commit()

    _executer(f)


def lire_prix_instad():
    def f(c, ph):
        return c.execute(
            "SELECT product, zone, market, unit, currency, price, price_type, date, price_flag, lat, lon "
            "FROM prix_instad"
        ).fetchall()

    return _executer(f)


def noter_echec(message):
    def f(c, ph):
        c.execute(
            _sql(ph, "INSERT INTO synchro(started_at, ok, lignes, date_max, message) VALUES(?,?,?,?,?)"),
            (iso(maintenant()), 0, None, None, str(message)[:300]),
        )
        c.commit()

    try:
        _executer(f)
    except StoreIndisponible:
        pass


def lire_prix_hdx():
    def f(c, ph):
        return c.execute(
            "SELECT product, zone, market, unit, currency, price, price_type, date, price_flag, lat, lon "
            "FROM prix_hdx"
        ).fetchall()

    return _executer(f)


def etat_prix_hdx():
    """{'version', 'date_max', 'lignes', 'date', 'dernier_essai_ok', 'dernier_essai', 'message'} ; None si jamais synchronisé.
    `version` change à chaque synchronisation réussie."""

    def f(c, ph):
        ok = c.execute(
            "SELECT id, started_at, lignes, date_max FROM synchro WHERE ok=1 ORDER BY id DESC LIMIT 1"
        ).fetchone()
        der = c.execute(
            "SELECT started_at, ok, message FROM synchro ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return ok, der

    ok, der = _executer(f)
    if not ok:
        return (
            None
            if not der
            else {
                "version": None,
                "dernier_essai": der[0],
                "dernier_essai_ok": bool(der[1]),
                "message": der[2],
            }
        )
    return {
        "version": ok[0],
        "date": ok[1],
        "lignes": ok[2],
        "date_max": ok[3],
        "dernier_essai": der[0],
        "dernier_essai_ok": bool(der[1]),
        "message": der[2],
    }


# ----------------------------------------------------------------------------- conversations (WhatsApp : pas de navigateur pour garder l'état)
def lire_conversation(cle, minutes=30):
    """État du dialogue d'un correspondant (clé = empreinte du numéro, jamais le numéro), ou None s'il a plus de `minutes`."""
    depuis = iso(maintenant() - timedelta(minutes=minutes))

    def f(c, ph):
        return c.execute(
            _sql(ph, "SELECT state FROM conversations WHERE id=? AND updated_at>=?"),
            (cle, depuis),
        ).fetchone()

    r = _executer(f)
    if not r:
        return None
    try:
        import json

        return json.loads(r[0])
    except ValueError:
        return None


def ecrire_conversation(cle, etat):
    import json

    def f(c, ph):
        c.execute(
            _sql(ph, "INSERT INTO conversations(id, state, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at"),
            (cle, json.dumps(etat, ensure_ascii=False), iso(maintenant())),
        )
        c.commit()

    _executer(f)


def effacer_conversation(cle):
    def f(c, ph):
        c.execute(_sql(ph, "DELETE FROM conversations WHERE id=?"), (cle,))
        c.commit()

    _executer(f)

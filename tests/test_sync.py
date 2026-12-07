"""Mise à jour automatique des prix HDX (hors ligne : fausse API, bases SQLite temporaires)."""

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agriprix import core, hdx, store, sync  # noqa: E402


def ligne(
    produit="Maize (white)",
    zone="Allada",
    prix=150.0,
    fin="2026-10-31",
    unite="KG",
    **kw
):
    return {
        "commodity_name": produit,
        "unit": unite,
        "price": prix,
        "currency_code": "XOF",
        "price_type": "Retail",
        "price_flag": "actual",
        "reference_period_start": fin[:8] + "01T00:00:00",
        "reference_period_end": fin + "T23:59:59",
        "admin2_name": zone,
        "market_name": zone,
        "lat": 6.66,
        "lon": 2.15,
        **kw,
    }


def jeu(n=6, dernier="2026-10-31", zone="Allada"):
    mois = [
        "2026-05-31",
        "2026-06-30",
        "2026-07-31",
        "2026-08-31",
        "2026-09-30",
        "2026-10-31",
    ]
    return [
        ligne(zone=zone, prix=100 + i, fin=min(m, dernier))
        for i, m in enumerate(mois[:n])
    ]


class Rep:
    def __init__(self, code=200, data=None):
        self.status_code, self._d = code, data

    def json(self):
        return {"data": self._d}


class FausseSession:
    """Renvoie des pages successives ; `refuse_filtre` simule un HDX qui répond 422 au filtre de date."""

    def __init__(self, rows, refuse_filtre=False, pannes=0, code_panne=503):
        self.rows, self.refuse_filtre, self.pannes, self.code_panne, self.appels = (
            rows,
            refuse_filtre,
            pannes,
            code_panne,
            [],
        )

    def get(self, url, params=None, timeout=None):
        self.appels.append(dict(params))
        if self.pannes > 0:
            self.pannes -= 1
            return Rep(self.code_panne)
        if self.refuse_filtre and "reference_period_start_min" in params:
            return Rep(422)
        o, n = params["offset"], params["limit"]
        return Rep(200, self.rows[o : o + n])


@pytest.fixture(autouse=True)
def petites_pages(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(sync, "DOSSIER_INSTAD", tmp_path_factory.mktemp("instad_vide"))
    monkeypatch.setattr(hdx, "PAGE", 4)
    monkeypatch.setattr(sync, "MIN_LIGNES", 3)
    monkeypatch.setenv("HDX_APP_IDENTIFIER", "test")


@pytest.fixture
def neon(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "neon.db"))
    monkeypatch.setattr(core, "DB_PATH", str(tmp_path / "embarquee.db"))
    monkeypatch.setattr(core, "CHEMIN_VIVANT", tmp_path / "vivant.db")
    core.reset_db()
    yield tmp_path
    core.reset_db()


def test_tri_kg_et_quinze_mois():
    rows = jeu() + [
        ligne(unite="Pcs"),
        ligne(prix=0),
        ligne(produit=None),
        ligne(fin="2024-01-31"),
        ligne(prix="abc"),
    ]
    lignes, debut, dmax = hdx.construire_lignes(rows)
    assert dmax == "2026-10-31" and len(lignes) == 6 and debut < "2026-05-31"
    assert lignes == sorted(
        lignes, key=lambda l: (l[0], l[1], str(l[2]), l[7], str(l[6]))
    )
    assert hdx.construire_lignes([ligne(unite="Pcs")]) == ([], None, None)


def test_pagination_et_filtre_de_date():
    rows = jeu() * 3  # 18 lignes -> 5 pages de 4
    s = FausseSession(rows)
    assert len(hdx.telecharger(session=s, pause=0)) == 18
    assert [a["offset"] for a in s.appels] == [0, 4, 8, 12, 16]
    assert all(
        a["location_code"] == "BEN"
        and a["app_identifier"] == "test"
        and "reference_period_start_min" in a
        for a in s.appels
    )


def test_filtre_refuse_on_telecharge_tout():
    s = FausseSession(jeu() * 2, refuse_filtre=True)
    assert len(hdx.telecharger(session=s, pause=0)) == 12
    assert "reference_period_start_min" not in s.appels[-1]


def test_nouvel_essai_puis_abandon():
    assert len(hdx.telecharger(session=FausseSession(jeu(), pannes=2), pause=0)) == 6
    with pytest.raises(hdx.HdxIndisponible):
        hdx.telecharger(session=FausseSession(jeu(), pannes=9), pause=0)
    with pytest.raises(hdx.HdxIndisponible):
        hdx.telecharger(session=FausseSession(jeu(), pannes=9, code_panne=403), pause=0)


def test_identifiant(monkeypatch):
    monkeypatch.delenv("HDX_APP_IDENTIFIER")
    monkeypatch.setenv("HDX_EMAIL", "equipe@exemple.org")
    assert (
        hdx.identifiant() == "ZGFnYmU6ZXF1aXBlQGV4ZW1wbGUub3Jn"
    )  # base64("dagbe:equipe@exemple.org")
    monkeypatch.delenv("HDX_EMAIL")
    with pytest.raises(hdx.HdxIndisponible):
        hdx.identifiant()


def test_synchro_et_garde_fous(neon):
    r = sync.executer(session=FausseSession(jeu() * 2), pause=0)
    assert r["ok"] and r["neon"] == "mis à jour" and r["lignes"] == 12
    e = store.etat_prix_hdx()
    assert e["lignes"] == 12 and e["date_max"] == "2026-10-31" and e["dernier_essai_ok"]
    v1 = e["version"]

    petit = [jeu()[5]] * 4  # même date, mais 4 lignes contre 12
    r = sync.executer(session=FausseSession(petit), pause=0)
    assert not r["ok"] and "chute" in r["message"]
    r = sync.executer(
        session=FausseSession(jeu(dernier="2026-09-30") * 2), pause=0
    )  # relevé plus ancien qu'avant
    assert not r["ok"] and "plus ancien" in r["message"]
    e = store.etat_prix_hdx()
    assert (
        e["version"] == v1 and e["lignes"] == 12 and not e["dernier_essai_ok"]
    )  # ancienne copie intacte, échec noté
    assert len(store.lire_prix_hdx()) == 12

    r = sync.executer(session=FausseSession(petit), pause=0, force=True)
    assert (
        r["ok"]
        and store.etat_prix_hdx()["lignes"] == 4
        and store.etat_prix_hdx()["version"] > v1
    )


def test_hdx_en_panne_ne_touche_a_rien(neon):
    sync.executer(session=FausseSession(jeu()), pause=0)
    r = sync.executer(session=FausseSession(jeu(), pannes=9), pause=0)
    assert not r["ok"] and "HDX indisponible" in r["message"]
    assert (
        len(store.lire_prix_hdx()) == 6
        and not store.etat_prix_hdx()["dernier_essai_ok"]
    )


def test_trop_peu_de_lignes(neon):
    r = sync.executer(session=FausseSession(jeu(2)), pause=0)
    assert (
        not r["ok"]
        and "minimum" in r["message"]
        and store.etat_prix_hdx()["version"] is None
    )


def test_fichier_embarque_reecrit_seulement_si_change(neon, tmp_path):
    f = tmp_path / "prices.db"
    assert (
        sync.executer(
            ecrire_neon=False, fichier=f, session=FausseSession(jeu()), pause=0
        )["fichier"]
        == "mis à jour"
    )
    assert hdx.signature(f)[:2] == (6, "2026-10-31")
    assert (
        sync.executer(
            ecrire_neon=False, fichier=f, session=FausseSession(jeu()), pause=0
        )["fichier"]
        == "inchangé"
    )
    assert (
        sync.executer(
            ecrire_neon=False,
            fichier=f,
            session=FausseSession(jeu(5, "2026-09-30")),
            pause=0,
        )["fichier"]
        == "mis à jour"
    )


def _embarquee(chemin, dernier):
    hdx.ecrire_sqlite(hdx.construire_lignes(jeu(dernier=dernier))[0], chemin)


def test_application_utilise_la_copie_neon_plus_recente(neon):
    _embarquee(neon / "embarquee.db", "2026-08-31")
    assert (
        core.date_max("Maize (white)") == "2026-08-31"
        and core.source_prix()["source"] == "embarquee"
    )
    sync.executer(session=FausseSession(jeu()), pause=0)
    core.reset_db()
    assert core.date_max("Maize (white)") == "2026-10-31"
    s = core.source_prix()
    assert s["source"] == "neon" and s["date_max"] == "2026-10-31"


def test_copie_neon_plus_ancienne_ignoree(neon):
    sync.executer(session=FausseSession(jeu(dernier="2026-09-30")), pause=0)
    _embarquee(neon / "embarquee.db", "2026-10-31")
    core.reset_db()
    assert (
        core.date_max("Maize (white)") == "2026-10-31"
        and core.source_prix()["source"] == "embarquee"
    )


def test_neon_en_panne_repli_sur_la_copie_embarquee(neon, monkeypatch):
    _embarquee(neon / "embarquee.db", "2026-08-31")
    monkeypatch.setenv("DATABASE_URL", "sqlite:////dossier/inexistant/neon.db")
    core.reset_db()
    assert (
        core.date_max("Maize (white)") == "2026-08-31"
        and core.source_prix()["source"] == "embarquee"
    )
    monkeypatch.delenv("DATABASE_URL")
    core.reset_db()
    assert core.date_max("Maize (white)") == "2026-08-31"


def test_nouvelle_synchro_rafraichit_l_instance_en_marche(neon):
    _embarquee(neon / "embarquee.db", "2026-08-31")
    sync.executer(session=FausseSession(jeu(dernier="2026-09-30")), pause=0)
    core.reset_db()
    assert core.date_max("Maize (white)") == "2026-09-30"
    sync.executer(session=FausseSession(jeu()), pause=0)
    core._live["verif"] = 0.0  # (la vérification a lieu toutes les 5 minutes)
    assert core.date_max("Maize (white)") == "2026-10-31"


def test_cli_simulation(neon, monkeypatch, capsys):
    monkeypatch.setattr(hdx, "telecharger", lambda **k: jeu())
    monkeypatch.delenv("DATABASE_URL")
    assert sync.main([]) == 0
    assert "simulation" in capsys.readouterr().out

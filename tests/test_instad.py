"""Lecture des relevés hebdomadaires INStaD (vrais fichiers) et fusion dans la copie des prix."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agriprix import core, instad, store, sync  # noqa: E402
from test_sync import FausseSession, jeu, neon, petites_pages  # noqa: E402,F401

D = Path(__file__).parent / "data"
S3, S2 = D / "instad_2026_s3.docx", D / "instad_2026_s2.docx"


def test_periode():
    assert instad.fin_de_semaine("Période : semaine du 16 au 22 novembre 2026à") == "2026-11-22"
    assert instad.fin_de_semaine("semaine du 30 novembre au 06 décembre 2026") == "2026-12-06"
    with pytest.raises(instad.ReleveIllisible):
        instad.fin_de_semaine("rien")


def test_nombre():
    assert instad.nombre("1 233") == 1233.0 and instad.nombre("1\xa0233") == 1233.0
    assert instad.nombre("36,7") == 36.7 and instad.nombre("-") is None and instad.nombre("") is None


def test_lecture_semaine_3():
    lignes, fin = instad.lire_docx(S3)
    assert fin == "2026-11-22"
    d = {(l[0], l[1]): l for l in lignes}
    assert d[("Maize (white)", "Cotonou")][5] == 242 and d[("Maize (white)", "Lokossa")][5] == 229
    assert d[("Onions", "Cotonou")][5] == 1233  # séparateur de milliers
    assert {l[1] for l in lignes} == set(instad.VILLES)
    assert all(l[3] == "KG" and l[4] == "XOF" and l[6] == "Retail" and l[7] == fin for l in lignes)
    # ni huile (litre), ni gaz, ni ciment : seulement les produits au kilogramme listés
    assert {l[0] for l in lignes} == set(instad.PRODUITS.values())


def test_semaine_2_autre_date():
    assert instad.lire_docx(S2)[1] == "2026-11-15"


def test_fichier_illisible(tmp_path):
    import docx

    d = docx.Document()
    d.add_paragraph("rien d'utile")
    f = tmp_path / "x.docx"
    d.save(f)
    with pytest.raises(instad.ReleveIllisible):
        instad.lire_docx(f)


def test_cumul_sans_doublon_et_fusion(neon, monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "DOSSIER_INSTAD", tmp_path)
    l2, _ = instad.lire_docx(S2)
    l3, _ = instad.lire_docx(S3)
    store.ajouter_prix_instad(l2 + l3)
    store.ajouter_prix_instad(l3)  # relecture du même relevé : pas de doublon
    assert len(store.lire_prix_instad()) == len(l2) + len(l3)
    r = sync.executer(session=FausseSession(jeu() * 2), pause=0)
    assert r["ok"] and r["instad"] == len(l2) + len(l3)
    e = store.etat_prix_hdx()
    assert e["date_max"] == "2026-11-22" and e["lignes"] == 12 + len(l2) + len(l3)
    core.reset_db()
    p = core.dernier_prix("Maize (white)", "Cotonou")
    assert p["prix"] == 242 and p["date"] == "2026-11-22" and p["marche"] == "INStaD"


def test_dossier_git_sans_neon(neon, monkeypatch, tmp_path):
    import shutil

    shutil.copy(S3, tmp_path / "a.docx")
    (tmp_path / "casse.docx").write_bytes(b"pas un docx")
    monkeypatch.setattr(sync, "DOSSIER_INSTAD", tmp_path)
    r = sync.executer(session=FausseSession(jeu() * 2), pause=0)
    n = len(instad.lire_docx(S3)[0])
    assert r["ok"] and r["instad"] == n and len(r["instad_erreurs"]) == 1
    assert store.etat_prix_hdx()["date_max"] == "2026-11-22"

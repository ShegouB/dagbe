import pytest

from agriprix import reponses_locales as rl


def test_nombres_en_francais():
    assert rl.nombre_parle(0) == "zéro"
    assert rl.nombre_parle(77) == "soixante-dix-sept"
    assert rl.nombre_parle(80_000) == "quatre-vingt mille"
    assert rl.nombre_parle(250) == "deux cent cinquante"
    assert rl.nombre_parle(1_250_000) == "un million deux cent cinquante mille"
    assert rl._decimal_parle(12.5) == "douze virgule cinq"


def test_phrase_non_traduite_leve_manque(monkeypatch):
    monkeypatch.setenv("REPONSES_IA", "0")
    with pytest.raises(rl.Manque):
        rl.dire("pour", "fon", qte="x", produit="y", lieu="z")


def test_retombe_sur_le_francais_sans_traduction(monkeypatch):
    monkeypatch.setenv("REPONSES_IA", "0")
    r = {"status": "needs_info", "reponse_texte": "Quel produit ?", "reponse_vocale": "Quel produit ?",
         "state": {"attendu": ["produit"]}}
    out = rl.localiser(r, "fon")
    assert out["langue_reponse"] == "fr" and out["reponse_vocale"] == "Quel produit ?"


def test_phrase_traduite_est_utilisee(monkeypatch):
    monkeypatch.setattr(rl, "_table", lambda: {"q_produit": {"fon": "TEXTE FON"}})
    r = {"status": "needs_info", "reponse_texte": "Quel produit ?", "reponse_vocale": "Quel produit ?",
         "state": {"attendu": ["produit"]}}
    out = rl.localiser(r, "fon")
    assert out["langue_reponse"] == "fon" and out["reponse_vocale"] == "TEXTE FON"
    assert rl.localiser(r, "fr")["langue_reponse"] == "fr"


def test_csv_complet_et_coherent():
    import csv

    lignes = list(csv.DictReader(open(rl.FICHIER, encoding="utf-8")))
    ids = [x["id"] for x in lignes]
    assert len(ids) == len(set(ids)) and "mois_12" in ids and "decision" in ids


def test_phrases_ia_utilisees_sauf_si_desactivees(monkeypatch):
    monkeypatch.delenv("REPONSES_IA", raising=False)
    assert rl.traduit("q_produit", "fon") and rl.traduit("q_produit", "yo")
    monkeypatch.setenv("REPONSES_IA", "0")
    assert rl.traduit("q_produit", "fon") is None


def test_trous_identiques_au_francais():
    import csv
    import re

    def trous(t):
        return sorted(re.findall(r"\{(\w+)\}", t))

    for x in csv.DictReader(open(rl.FICHIER, encoding="utf-8")):
        for lg in ("fon", "yo"):
            assert trous(x[lg]) == trous(x["fr"]), (x["id"], lg)


def test_segments_mixtes_si_demande(monkeypatch):
    monkeypatch.setenv("NOMBRES_FRANCAIS", "1")
    monkeypatch.setattr(rl, "_table", lambda: {"pour": {"fon": "Nú {produit} kiló {qte} ɖò {lieu}."}})
    s = rl.seg("pour", "fon", qte="mille", produit="gbǎdé", lieu="Allada")
    assert s == [("fon", "Nú gbǎdé kiló"), ("fr", "mille"), ("fon", "ɖò"), ("fr", "Allada")]


def test_date_mixte_mois_en_langue_annee_en_francais(monkeypatch):
    monkeypatch.setenv("NOMBRES_FRANCAIS", "1")
    monkeypatch.setattr(rl, "_table", lambda: {"mois_10": {"fon": "Kɔ́nyásùn"}})
    assert rl._date("2025-10-15", "fon") == [("fon", "Kɔ́nyásùn"), ("fr", "deux mille vingt-cinq")]


def test_tout_en_fon_par_defaut(monkeypatch):
    monkeypatch.delenv("NOMBRES_FRANCAIS", raising=False)
    monkeypatch.setattr(rl, "_table", lambda: {"pour": {"fon": "Nú {produit} kiló {qte} ɖò {lieu}."}})
    s = rl.seg("pour", "fon", qte="NOMBRE", produit="gbǎdé", lieu="Allada")
    assert [lg for lg, _ in s] == ["fon"]  # une seule langue, donc une seule voix


def test_nombre_absent_en_fon_donne_une_reponse_entierement_francaise(monkeypatch):
    monkeypatch.delenv("NOMBRES_FRANCAIS", raising=False)
    monkeypatch.setattr(rl.nombres_fon, "_table", lambda: {})
    with pytest.raises(rl.Manque):
        rl.nb(150, "fon")
    r = {"status": "confirm", "reponse_texte": "J'ai compris", "reponse_vocale": "J'ai compris",
         "donnees": {"produit": "Maize (white)", "lieu": "Allada", "quantite_kg": 500}}
    out = rl.localiser(r, "fon")
    assert out["langue_reponse"] == "fr" and "reponse_segments" not in out


def test_nombre_fon_valide_est_utilise(monkeypatch):
    monkeypatch.delenv("NOMBRES_FRANCAIS", raising=False)
    monkeypatch.setattr(rl.nombres_fon, "_table", lambda: {"0": "A", "100": "CENT", "50": "CINQ"})
    assert rl.nb(150, "fon") == "CENT CINQ"

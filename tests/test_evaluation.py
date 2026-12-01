import os

from agriprix import evaluation as ev

CORPUS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "corpus")


def test_comparer_nombres_et_inventions():
    assert ev.comparer("quantite_kg", 500, "500") == "ok"
    assert ev.comparer("quantite_kg", 500, 5000) == "faux"
    assert ev.comparer("prix_propose_kilo", 250, None) == "manque"
    assert ev.comparer("prix_propose_kilo", None, 250) == "invente"
    assert ev.comparer("cout_revient_kilo", "", None) == "ok_vide"


def test_comparer_textes():
    assert ev.comparer("produit", "maïs", "Maïs") == "ok"
    assert ev.comparer("produit", "niébé", "haricot") == "ok"
    assert ev.comparer("produit", "maïs", "manioc") == "faux"
    assert ev.comparer("lieu", "Abomey-Calavi", "abomey calavi") == "ok"
    assert ev.comparer("lieu", "Savè", "Save") == "ok"
    assert ev.comparer("lieu", "Parakou", "Cotonou") == "faux"
    assert (
        ev.comparer("produit", "riz", "rizière") == "faux"
    )  # sous-chaîne trop courte : pas d'indulgence


def test_resume():
    att = {
        "produit": "maïs",
        "quantite_kg": 500,
        "lieu": "Bohicon",
        "prix_propose_kilo": 250,
    }
    bon = ev.noter(
        att,
        {
            "produit": "maïs",
            "quantite_kg": 500,
            "lieu": "Bohicon",
            "prix_propose_kilo": 250,
        },
    )
    mauvais = ev.noter(
        att,
        {
            "produit": "maïs",
            "quantite_kg": 50,
            "lieu": None,
            "prix_propose_kilo": 250,
            "cout_revient_kilo": 100,
        },
    )
    assert ev.parfait(bon) and not ev.parfait(mauvais)
    r = ev.resume([bon, mauvais, ev.noter(att, None)])
    assert (
        r["phrases"] == 3
        and r["parfaites"] == 1
        and r["inventions"] == 1
        and r["faux"] == 1
    )
    assert r["par_champ"]["lieu"]["manque"] == 2


def test_corpus_livre_est_coherent(tmp_path):
    lignes = ev.charger(CORPUS)
    assert (
        len(lignes) == 30
        and lignes[0]["id"] == "P01"
        and lignes[0]["traduction_fon"] == ""
    )
    ids = [l["id"] for l in lignes]
    assert len(set(ids)) == 30
    for l in lignes:
        assert l["phrase_fr"].strip()
        assert l["produit"], l["id"]  # chaque phrase nomme un produit
    # la phrase « tonnes » est bien convertie en kg
    assert next(l for l in lignes if l["id"] == "P02")["quantite_kg"] == "2000"
    (tmp_path / "P01_fon.wav").write_bytes(b"x")
    (tmp_path / "P01_fon_B.mp3").write_bytes(b"x")
    (tmp_path / "P01_yoruba.wav").write_bytes(b"x")
    assert [p.split("/")[-1] for p in ev.audios(str(tmp_path), "P01", "fon")] == [
        "P01_fon.wav",
        "P01_fon_B.mp3",
    ]


def test_evaluer_saute_les_phrases_non_pretes_et_isole_les_pannes():
    lignes = [
        {
            "id": "A",
            "produit": "maïs",
            "quantite_kg": "500",
            "lieu": "",
            "prix_propose_kilo": "",
            "cout_revient_kilo": "",
        },
        {
            "id": "B",
            "produit": "maïs",
            "quantite_kg": "",
            "lieu": "",
            "prix_propose_kilo": "",
            "cout_revient_kilo": "",
        },
        {
            "id": "C",
            "produit": "maïs",
            "quantite_kg": "",
            "lieu": "",
            "prix_propose_kilo": "",
            "cout_revient_kilo": "",
        },
    ]

    def texte(l):
        if l["id"] == "C":
            return None  # pas de traduction
        if l["id"] == "B":
            raise RuntimeError("quota")
        return "t"

    pauses = []
    res = ev.evaluer(
        lignes,
        texte,
        lambda t: {"produit": "maïs", "quantite_kg": 500},
        pause=1,
        dormir=pauses.append,
    )
    assert [r["id"] for r in res] == ["A", "B"] and len(pauses) == 2
    assert res[0]["verdicts"]["quantite_kg"] == "ok" and res[1]["erreur"].startswith(
        "RuntimeError"
    )
    r = ev.resumer_essai(res)
    assert r["phrases"] == 1 and r["parfaites"] == 1 and r["erreurs_service"] == 1

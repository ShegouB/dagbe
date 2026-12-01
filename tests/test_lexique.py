from agriprix import core, lexique


def test_normaliser_sans_accents_ni_points():
    assert lexique.normaliser("Kutɔ́nu") == "kutonu"
    assert lexique.normaliser("gbǎdé") == "gbade"


def test_trouve_produit_et_lieu_mots_entiers():
    t = lexique.trouver("Mi na gbade 500 kg Kutɔnu", "fon")
    assert t == {"produit": "maïs", "lieu": "Cotonou"}
    assert lexique.trouver("gbadeX", "fon") == {}


def test_langue_specifique():
    assert lexique.trouver("agbado", "fon") == {}
    assert lexique.trouver("agbado", "yo") == {"produit": "maïs"}


def test_le_lexique_l_emporte_sur_le_llm():
    r = lexique.imposer({"produit": "gombo", "quantite_kg": 500}, "gbade", "fon")
    assert r == {"produit": "maïs", "quantite_kg": 500}
    assert lexique.imposer(None, "bonjour", "fon") is None


def test_confirmation_avant_calcul():
    llm = {"produit": "maïs", "lieu": "Allada", "quantite_kg": 1000}
    r = core.conseiller("x", None, llm, confirmer=True)
    assert r["status"] == "confirm"
    assert "C'est bien cela" in r["reponse_texte"]
    suite = core.conseiller("oui", r["state"], None)
    assert suite["status"] == "ok"

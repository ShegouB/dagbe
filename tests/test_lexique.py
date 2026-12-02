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


def test_expression_longue_prime_sur_le_mot_seul():
    assert lexique.trouver("gbǎdé wěwé 500 kg", "fon") == {"produit": "maïs blanc"}
    assert lexique.trouver("mɔ̌likún yovó tɔn", "fon") == {"produit": "riz importé"}


def test_phrase_reelle_en_fon():
    t = "Ajɔ̀tó ɖé ɖò 250 flán dó wè nú gbǎdé ce kilo ɖokpó. Un ɖó kilo 500 ɖò Bohicon."
    assert lexique.trouver(t, "fon") == {"produit": "maïs"}


def test_produit_toutes_langues_sans_parentheses():
    assert lexique.produit_toutes_langues("gbǎdé") == "maïs"
    assert lexique.produit_toutes_langues("hweví fàfà") == "poisson frais"
    assert lexique.produit_toutes_langues("bonjour") is None


def test_mot_ambigu_ne_declenche_pas_un_produit():
    assert lexique.trouver("é nɔ sú hɔn", "fon") == {}  # sú = payer, pas sǔ « chou »
    assert lexique.trouver("un ɖó sǔ", "fon") == {"produit": "chou"}
    assert lexique.trouver("blé blé", "fon") == {}


def test_variante_agbade_et_lieu_mal_ecrit(monkeypatch):
    from agriprix import core

    monkeypatch.setattr(core, "match_product", lambda t: "maïs" if "maïs" in t else None)
    monkeypatch.setattr(core, "match_zone", lambda t: "Bohicon" if t == "Bohicon" else None)
    monkeypatch.setattr(core, "load_lists", lambda: (["maïs"], ["Bohicon", "Cotonou", "Allada"]))
    llm = {"produit": "agbadé", "lieu": "bɔ̌likɔn", "quantite_kg": 500}
    r = lexique.appliquer(llm, "Un ɖó agbadé cinq cent kilo ɖo bɔ̌likɔn", "fon")
    assert r["produit"] == "maïs" and r["lieu"] == "Bohicon" and r["quantite_kg"] == 500


def test_lieu_trop_different_reste_tel_quel(monkeypatch):
    from agriprix import core

    monkeypatch.setattr(core, "match_product", lambda t: None)
    monkeypatch.setattr(core, "match_zone", lambda t: None)
    monkeypatch.setattr(core, "load_lists", lambda: ([], ["Bohicon", "Cotonou"]))
    r = lexique.appliquer({"lieu": "xyzabc"}, "xyzabc", "fon")
    assert r["lieu"] == "xyzabc"

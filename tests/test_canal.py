"""Canal WhatsApp (hors ligne) : conversation en plusieurs messages, message vocal, signature Twilio."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agriprix import canal, core, hdx, services, store  # noqa: E402
from test_sync import jeu  # noqa: E402


@pytest.fixture
def monde(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "neon.db"))
    monkeypatch.setattr(core, "DB_PATH", str(tmp_path / "prix.db"))
    monkeypatch.setattr(core, "CHEMIN_VIVANT", tmp_path / "vivant.db")
    lignes = hdx.construire_lignes(jeu() + jeu(zone="Cotonou"))[0]
    hdx.ecrire_sqlite(lignes, tmp_path / "prix.db")
    monkeypatch.setattr(services, "extraire_llm", lambda texte, langue="fr": None)
    core.reset_db()
    yield
    core.reset_db()


def test_accueil_et_recommencer(monde):
    cle = canal.cle_conversation("whatsapp", "whatsapp:+22900000000")
    assert canal.traiter(cle, "Bonjour !")["status"] == "accueil"
    store.ecrire_conversation(
        cle, {"donnees": {"produit": "Maize (white)"}, "attendu": ["lieu"]}
    )
    r = canal.traiter(cle, "nouveau")
    assert r["status"] == "accueil" and r["texte"].startswith("D'accord, on recommence")
    assert store.lire_conversation(cle) is None


def test_conversation_en_deux_messages(monde):
    cle = canal.cle_conversation("whatsapp", "whatsapp:+22900000001")
    r1 = canal.traiter(cle, "on m'offre 150 francs le kilo de maïs, j'en ai 1000 kilos")
    assert r1["status"] == "needs_info" and store.lire_conversation(
        cle
    )  # Dagbé demande le marché, et s'en souvient
    r2 = canal.traiter(cle, "à Allada")
    assert r2["status"] == "ok" and "150" in r2["texte"]
    assert store.lire_conversation(cle) is None  # dialogue terminé : état effacé


def test_correspondants_separes(monde):
    a, b = canal.cle_conversation("whatsapp", "+1"), canal.cle_conversation(
        "whatsapp", "+2"
    )
    assert a != b and "+1" not in a
    canal.traiter(a, "on m'offre 150 francs le kilo de maïs, j'en ai 1000 kilos")
    assert store.lire_conversation(a) and store.lire_conversation(b) is None


def test_message_vocal_transcrit_et_montre(monde, monkeypatch):
    monkeypatch.setattr(
        services,
        "transcrire",
        lambda data, nom, vocab: "j'ai 1000 kilos de maïs à Allada, on m'offre 150 francs le kilo",
    )
    r = canal.traiter("k", None, b"x" * 3000)
    assert r["status"] == "ok" and r["texte"].startswith(
        "🎙️ J'ai compris : « j'ai 1000 kilos"
    )


def test_vocal_trop_court_ou_service_en_panne(monde, monkeypatch):
    assert "rien entendu" in canal.traiter("k", None, b"x" * 10)["texte"]
    assert (
        "trop long" in canal.traiter("k", None, b"x" * (canal.MAX_AUDIO + 1))["texte"]
    )

    def panne(*a):
        raise services.ServiceIndisponible("x")

    monkeypatch.setattr(services, "transcrire", panne)
    r = canal.traiter("k", None, b"x" * 3000)
    assert r["status"] == "error" and "Écrivez" in r["texte"]


def test_sans_base_neon_chaque_message_est_traite_seul(monde, monkeypatch):
    monkeypatch.delenv("DATABASE_URL")
    r = canal.traiter(
        "k", "on m'offre 150 francs le kilo de maïs à Allada, j'ai 1000 kilos"
    )
    assert r["status"] == "ok"


def test_signature_twilio():
    url, jeton = "https://dagbe.exemple/api/whatsapp", "secret"
    params = {"From": "whatsapp:+22900000000", "Body": "bonjour", "NumMedia": "0"}
    sig = canal.signature_twilio(url, params, jeton)
    assert canal.signature_valide(url, params, sig, jeton)
    assert not canal.signature_valide(
        url, {**params, "Body": "autre"}, sig, jeton
    )  # corps modifié
    assert not canal.signature_valide(url + "x", params, sig, jeton)  # autre adresse
    assert not canal.signature_valide(url, params, sig, "autre-jeton")
    assert not canal.signature_valide(
        url, params, "", jeton
    ) and not canal.signature_valide(url, params, sig, "")


def test_media_jamais_hors_twilio():
    with pytest.raises(services.ServiceIndisponible):
        canal.telecharger_media("https://pirate.example/twilio.com/x", "sid", "jeton")
    with pytest.raises(services.ServiceIndisponible):
        canal.telecharger_media("http://api.twilio.com/x", "sid", "jeton")


def test_twiml_echappe():
    assert canal.twiml("a < b & c").endswith(
        "<Message>a &lt; b &amp; c</Message></Response>"
    )


def test_langue_locale_confirmation_puis_calcul(monde, monkeypatch):
    monkeypatch.setattr(
        services,
        "extraire_llm",
        lambda texte, langue="fr": {"produit": "gbadé", "lieu": "Allada", "quantite_kg": 1000, "prix_propose_kilo": 150},
    )
    cle = canal.cle_conversation("whatsapp", "x")
    r1 = canal.traiter(cle, "Un ɖó gbǎdé kilo 1000 ɖò Allada", langue="fon")
    assert r1["status"] == "confirm" and "oui" in r1["texte"].lower()
    r2 = canal.traiter(cle, "Oui", langue="fon")
    assert r2["status"] == "ok"


def test_langue_locale_non_recommence(monde, monkeypatch):
    monkeypatch.setattr(
        services,
        "extraire_llm",
        lambda texte, langue="fr": {"produit": "gbǎdé", "lieu": "Allada", "quantite_kg": 1000},
    )
    cle = canal.cle_conversation("whatsapp", "y")
    assert canal.traiter(cle, "gbǎdé", langue="fon")["status"] == "confirm"
    assert "Redites" in canal.traiter(cle, "non", langue="fon")["texte"]
    assert store.lire_conversation(cle) is None


def test_reponse_parlee_complete_avec_phrases_traduites(monde, monkeypatch):
    import csv

    from agriprix import reponses_locales as rl

    lignes = list(csv.DictReader(open(rl.FICHIER, encoding="utf-8")))
    monkeypatch.setenv("NOMBRES_FRANCAIS", "1")  # sans lexique de nombres fon, mode mixte pour le test
    monkeypatch.setattr(rl, "_table", lambda: {x["id"]: {"fon": x["fr"]} for x in lignes})
    monkeypatch.setattr(
        services,
        "extraire_llm",
        lambda texte, langue="fr": {"produit": "maïs", "lieu": "Allada", "quantite_kg": 1000, "prix_propose_kilo": 150, "cout_revient_kilo": 100},
    )
    cle = canal.cle_conversation("whatsapp", "z")
    canal.traiter(cle, "x", langue="fon")
    r = canal.traiter(cle, "oui", langue="fon")
    assert r["status"] == "ok" and r["langue_reponse"] == "fon"
    assert "mille" in r["vocal"] and "francs" in r["vocal"] and not any(c.isdigit() for c in r["vocal"])

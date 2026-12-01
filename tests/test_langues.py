import pytest

from agriprix import langues


class Rep:
    def __init__(self, code=200, js=None):
        self.status_code, self._js = code, js

    def json(self):
        return self._js


def test_meme_langue_sans_appel(monkeypatch):
    monkeypatch.setattr(langues.requests, "post", lambda *a, **k: pytest.fail("appel réseau"))
    assert langues.traduire("bonjour", "fr", "fr") == "bonjour"
    assert langues.comprendre("bonjour", "fr") == "bonjour"


def test_langue_inconnue():
    with pytest.raises(langues.LangueIndisponible):
        langues.traduire("x", "xx", "fr")


def test_yodi_corps_et_reponse_chaine(monkeypatch):
    monkeypatch.setenv("YODI_API_KEY", "cle")
    vu = {}

    def faux(url, **k):
        vu.update(url=url, **k)
        return Rep(200, {"status": "ok", "data": " 250 francs le kilo "})
    monkeypatch.setattr(langues.requests, "post", faux)
    assert langues.traduire("…", "fon", "fr") == "250 francs le kilo"
    assert vu["url"] == "https://api.yodi.tg/v1/ai/translate"
    assert vu["json"] == {"text": "…", "sourceLang": "fon_Latn", "targetLang": "fra_Latn"}
    assert vu["headers"]["Authorization"] == "Bearer cle"


def test_yodi_reponse_objet_et_inattendue(monkeypatch):
    monkeypatch.setenv("YODI_API_KEY", "cle")
    monkeypatch.setattr(langues.requests, "post", lambda *a, **k: Rep(200, {"data": {"translated": "ok"}}))
    assert langues.traduire("a", "fr", "fon") == "ok"
    monkeypatch.setattr(langues.requests, "post", lambda *a, **k: Rep(200, {"data": 12}))
    with pytest.raises(langues.LangueIndisponible):
        langues.traduire("a", "fr", "fon")


def test_yodi_refuse_le_yoruba_et_sans_cle(monkeypatch):
    monkeypatch.setenv("YODI_API_KEY", "cle")
    with pytest.raises(langues.LangueIndisponible):
        langues.traduire("a", "yo", "fr")
    monkeypatch.delenv("YODI_API_KEY")
    with pytest.raises(langues.LangueIndisponible):
        langues.traduire("a", "fon", "fr")


def test_yodi_erreur_http(monkeypatch):
    monkeypatch.setenv("YODI_API_KEY", "cle")
    monkeypatch.setattr(langues.requests, "post", lambda *a, **k: Rep(429))
    with pytest.raises(langues.LangueIndisponible):
        langues.traduire("a", "fon", "fr")


def test_traducteur_enregistre_et_choisi_par_env(monkeypatch):
    monkeypatch.setitem(langues.TRADUCTEURS, "faux", lambda t, s, c: f"{s}>{c}:{t}")
    monkeypatch.setenv("TRADUCTION_FOURNISSEUR", "faux")
    assert langues.comprendre("mi", "fon") == "fon>fr:mi"
    monkeypatch.setenv("TRADUCTION_FOURNISSEUR", "inconnu")
    with pytest.raises(langues.LangueIndisponible):
        langues.comprendre("mi", "fon")


def test_naija_yoruba(monkeypatch):
    monkeypatch.setenv("NAIJA_ASR_KEY", "nlb_x")
    vu = {}

    def faux(url, **k):
        vu.update(url=url, **k)
        return Rep(200, {"text": "ẹ ǹ lẹ́", "language": "yo"})
    monkeypatch.setattr(langues.requests, "post", faux)
    assert langues.transcrire(b"x", "a.wav", "yo") == "ẹ ǹ lẹ́"
    assert vu["url"] == "https://asr.naijallm.com/v1/audio/transcriptions"
    assert vu["data"] == {"language": "yo"}


def test_fon_sans_service_et_avec_service(monkeypatch):
    monkeypatch.delenv("FON_ASR_URL", raising=False)
    with pytest.raises(langues.LangueIndisponible):
        langues.transcrire(b"x", "a.wav", "fon")
    monkeypatch.setenv("FON_ASR_URL", "http://hote/v1")
    monkeypatch.setenv("FON_ASR_MODELE", "kanbior")
    vu = {}

    def faux(url, **k):
        vu.update(url=url, **k)
        return Rep(200, {"text": "mi"})
    monkeypatch.setattr(langues.requests, "post", faux)
    assert langues.transcrire(b"x", "a.wav", "fon") == "mi"
    assert vu["url"] == "http://hote/v1/audio/transcriptions" and vu["data"]["model"] == "kanbior"
    assert "headers" in vu and vu["headers"] == {}


def test_francais_passe_par_whisper(monkeypatch):
    monkeypatch.setattr(langues.services, "transcrire", lambda a, f: "bonjour")
    assert langues.transcrire(b"x", "a.wav", "fr") == "bonjour"

    def panne(a, f):
        raise langues.services.ServiceIndisponible("GROQ_API_KEY manquante")
    monkeypatch.setattr(langues.services, "transcrire", panne)
    with pytest.raises(langues.LangueIndisponible):
        langues.transcrire(b"x", "a.wav", "fr")

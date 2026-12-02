"""Langues locales : reconnaissance vocale et traduction, avec des fournisseurs interchangeables.

Principe de Dagbé : ces services ne font que COMPRENDRE (voix -> texte -> français). Les prix et les
calculs restent déterministes, dans core.py. Une traduction n'est jamais un fait : le canal doit
répéter ce qui a été compris avant de calculer.

Fournisseurs (clés lues dans l'environnement, jamais dans le code) :
  - Yodi (traduction fra_Latn <-> fon_Latn / ewe_Latn)   YODI_API_KEY, YODI_URL (défaut https://api.yodi.tg/v1) ; route /translations
    (l'ancienne /ai/translate répond « ROUTE_MOVED » ; la documentation de la nouvelle route n'est pas publiée)
  - Naija Speech API (reconnaissance du yoruba)           NAIJA_ASR_KEY, NAIJA_ASR_URL (défaut https://asr.naijallm.com/v1)
  - Service de reconnaissance du fon compatible OpenAI    FON_ASR_URL, FON_ASR_KEY (facultative), FON_ASR_MODELE
  - Français : Whisper via services.transcrire (GROQ_API_KEY)

Licences à vérifier avant tout usage commercial : Naija Speech est gratuite pour un usage non commercial
seulement ; NLLB-200 (CC-BY-NC) et les voix MMS-TTS sont non commerciales. Yodi : conditions non publiées
sur sa page de documentation.

Choix du fournisseur de traduction : variable TRADUCTION_FOURNISSEUR (défaut « yodi »). D'autres s'ajoutent
avec enregistrer_traducteur() (c'est ce que fait le cahier Colab pour NLLB, qui ne tourne pas sur Vercel).
"""

import os
import uuid
from urllib.parse import urlsplit

import requests

from . import services

YODI_URL = "https://api.yodi.tg/v1"
NAIJA_URL = "https://asr.naijallm.com/v1"
TIMEOUT = 40

# Codes courts de Dagbé -> codes de traduction (NLLB et Yodi)
CODES = {"fr": "fra_Latn", "fon": "fon_Latn", "ee": "ewe_Latn", "yo": "yor_Latn"}
YODI_LANGUES = {"fr", "fon", "ee"}


class LangueIndisponible(Exception):
    """Langue ou service non disponible : l'appelant doit répondre par un aveu d'ignorance, pas par une invention."""


def _langue(lang):
    if lang not in CODES:
        raise LangueIndisponible(f"langue inconnue : {lang!r}")
    return lang


def _cle(nom):
    v = os.getenv(nom)
    if not v:
        raise LangueIndisponible(f"{nom} manquante")
    return v


# ----------------------------------------------------------------------------- traduction
def _route_deplacee(rep, base):
    """Adresse complète indiquée par Yodi quand une route a changé (« moved_to »), ou None.

    On ne suit que les chemins /v1/... du même hôte : jamais une adresse externe.
    """
    try:
        nouveau = ((rep.json() or {}).get("meta") or {}).get("moved_to")
    except ValueError:
        return None
    if not isinstance(nouveau, str) or not nouveau.startswith("/v1/") or "//" in nouveau:
        return None
    hote = urlsplit(base)
    return f"{hote.scheme}://{hote.netloc}{nouveau}"


def _message_serveur(rep):
    try:
        m = (rep.json() or {}).get("message")
    except ValueError:
        return ""
    return str(m)[:80] if m else ""


def _yodi_traduire(texte, source, cible):
    if source not in YODI_LANGUES or cible not in YODI_LANGUES:
        raise LangueIndisponible(f"Yodi ne traduit pas {source} -> {cible}")
    base = os.getenv("YODI_URL", YODI_URL).rstrip("/")
    # En-tête d'authentification confirmé par un appel réel (x-api-key) ; Idempotency-Key évite un double débit si on réessaie.
    entetes = {"x-api-key": _cle("YODI_API_KEY"), "Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json"}
    # Le corps (text, sourceLang, targetLang) vient de l'ancienne route /ai/translate : à confirmer sur /translations.
    corps = {"text": texte, "sourceLang": CODES[source], "targetLang": CODES[cible]}
    r = requests.post(f"{base}/translations", headers=entetes, json=corps, timeout=TIMEOUT)
    if r.status_code == 404 and (nouveau := _route_deplacee(r, base)):
        r = requests.post(nouveau, headers=entetes, json=corps, timeout=TIMEOUT)
    if r.status_code != 200:
        raise LangueIndisponible(f"Yodi {r.status_code} {_message_serveur(r)}".strip())
    data = (r.json() or {}).get("data")
    # `data` est une chaîne dans l'ancienne documentation, mais ses exemples lisent un objet : on accepte les deux.
    if isinstance(data, dict):
        data = next((data[k] for k in ("translated", "translation", "translatedText", "text") if isinstance(data.get(k), str)), None)
    if not isinstance(data, str) or not data.strip():
        raise LangueIndisponible("Yodi : réponse inattendue")
    return data.strip()


TRADUCTEURS = {"yodi": _yodi_traduire}


def enregistrer_traducteur(nom, fonction):
    """fonction(texte, source, cible) -> str ; lève LangueIndisponible en cas d'échec."""
    TRADUCTEURS[nom] = fonction


def traduire(texte, source, cible, fournisseur=None):
    _langue(source), _langue(cible)
    if source == cible:
        return texte
    nom = fournisseur or os.getenv("TRADUCTION_FOURNISSEUR", "yodi")
    f = TRADUCTEURS.get(nom)
    if f is None:
        raise LangueIndisponible(f"fournisseur de traduction inconnu : {nom}")
    return f(texte, source, cible)


# ----------------------------------------------------------------------------- reconnaissance vocale
def _transcriptions_openai(url, cle, audio, filename, data):
    headers = {"Authorization": f"Bearer {cle}"} if cle else {}
    r = requests.post(
        url.rstrip("/") + "/audio/transcriptions",
        headers=headers,
        timeout=TIMEOUT,
        files={"file": (filename or "audio.webm", audio)},
        data=data,
    )
    if r.status_code != 200:
        raise LangueIndisponible(f"reconnaissance vocale {r.status_code}")
    texte = ((r.json() or {}).get("text") or "").strip()
    if not texte:
        raise LangueIndisponible("reconnaissance vocale : texte vide")
    return texte


def _naija_transcrire(audio, filename):
    return _transcriptions_openai(
        os.getenv("NAIJA_ASR_URL", NAIJA_URL),
        _cle("NAIJA_ASR_KEY"),
        audio,
        filename,
        {"language": "yo"},
    )  # pas de détection automatique : la langue est obligatoire


def _fon_transcrire(audio, filename):
    url = os.getenv("FON_ASR_URL")
    if not url:
        raise LangueIndisponible(
            "aucun service de reconnaissance du fon configuré (FON_ASR_URL)"
        )
    data = {"language": "fon"}
    if os.getenv("FON_ASR_MODELE"):
        data["model"] = os.environ["FON_ASR_MODELE"]
    return _transcriptions_openai(url, os.getenv("FON_ASR_KEY"), audio, filename, data)


def synthese(texte, langue):
    """Voix (octets WAV) dans la langue. Fon : même serveur que la reconnaissance (FON_TTS_URL, sinon FON_ASR_URL)."""
    _langue(langue)
    if langue != "fon":
        raise LangueIndisponible(f"pas de synthèse vocale pour {langue}")
    url = os.getenv("FON_TTS_URL") or os.getenv("FON_ASR_URL")
    if not url:
        raise LangueIndisponible("aucun service de voix fon configuré (FON_TTS_URL)")
    cle = os.getenv("FON_ASR_KEY")
    r = requests.post(
        url.rstrip("/") + "/audio/speech",
        headers={"Authorization": f"Bearer {cle}"} if cle else {},
        json={"input": texte, "language": "fon"},
        timeout=TIMEOUT,
    )
    if r.status_code != 200 or not r.content:
        raise LangueIndisponible(f"synthèse vocale {r.status_code}")
    return r.content


def transcrire(audio, filename, langue):
    """Texte dans la langue parlée (pas de traduction). Lève LangueIndisponible si le service manque."""
    _langue(langue)
    if langue == "fr":
        try:
            return services.transcrire(audio, filename)
        except services.ServiceIndisponible as e:
            raise LangueIndisponible(str(e))
    if langue == "yo":
        return _naija_transcrire(audio, filename)
    if langue == "fon":
        return _fon_transcrire(audio, filename)
    raise LangueIndisponible(f"pas de reconnaissance vocale pour {langue}")


def comprendre(texte, langue, fournisseur=None):
    """Texte français à passer à core.conseiller. Le texte d'origine est conservé par l'appelant pour l'écho."""
    return texte if langue == "fr" else traduire(texte, langue, "fr", fournisseur)

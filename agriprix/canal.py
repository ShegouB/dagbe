"""Canaux de messagerie (WhatsApp) : même moteur que l'application, une autre porte d'entrée.

Le moteur (`core.conseiller`) ne change pas : le canal ne fait que transporter le texte (ou la transcription d'un message
vocal) et l'état du dialogue. L'état est gardé 30 minutes dans la base Neon, sous une empreinte du numéro (jamais le numéro).
Sans base Neon, chaque message est traité seul : l'utilisateur doit tout dire dans un message.
"""

import base64
import hashlib
import hmac
import os
import re

import requests

from . import core, langues, lexique, reponses_locales, services, store

MAX_AUDIO = 4_000_000
MAX_TEXTE = 1500  # Twilio limite un message WhatsApp à 1600 caractères

ACCUEIL = (
    "Bonjour, je suis *Dagbé*, votre aide pour savoir si une offre est bonne.\n\n"
    "Envoyez-moi un message vocal ou écrit avec : le produit, le marché, la quantité et le prix proposé au kilo.\n\n"
    "Exemple : « On m'offre 150 francs le kilo de maïs à Allada, j'ai 1000 kilos. »\n\n"
    "Pour recommencer, écrivez *nouveau*."
)
SALUTS = {
    "bonjour",
    "bonsoir",
    "salut",
    "hello",
    "coucou",
    "aide",
    "menu",
    "start",
    "demarrer",
    "commencer",
    "hi",
}
OUI = {"oui", "o", "yes", "ok", "daccord", "d accord", "c est ca", "c est bien ca", "1"}
NON = {"non", "no", "n", "faux", "2"}
RECOMMENCER = {"nouveau", "nouvelle demande", "recommencer", "annuler", "reset", "stop"}


def cle_conversation(canal, identifiant):
    """Empreinte du correspondant : le numéro de téléphone n'est jamais enregistré."""
    return store.hash_ip(f"{canal}:{identifiant}")


def _vocabulaire():
    try:
        _, zones = core.load_lists()
        return (
            "Vocabulaire : "
            + ", ".join(sorted(set(core.LABEL_FR.values())) + sorted(zones)[:40])
            + ". Prix en francs CFA le kilo."
        )
    except Exception:
        return ""


def traiter(cle, texte=None, audio=None, nom_fichier="audio.ogg", langue="fr"):
    """Un message entrant -> {'texte': réponse, 'vocal': phrase à dire ou None, 'status': ...}.

    `langue` : fr, fon ou yo (langue du message). Hors français, Dagbé fait confirmer ce qu'il a compris avant de calculer.
    """
    transcrit = None
    if audio is not None:
        if len(audio) > MAX_AUDIO:
            return {
                "texte": "Votre message vocal est trop long. Parlez plus brièvement.",
                "vocal": None,
                "status": "error",
            }
        if len(audio) < 1500:
            return {
                "texte": "Je n'ai rien entendu. Pouvez-vous renvoyer votre message vocal ?",
                "vocal": None,
                "status": "error",
            }
        try:
            if langue != "fr":
                texte = transcrit = langues.transcrire(audio, nom_fichier, langue)
            else:
                texte = transcrit = services.transcrire(
                    audio, nom_fichier, _vocabulaire()
                )
        except (services.ServiceIndisponible, langues.LangueIndisponible):
            return {
                "texte": "Je n'arrive pas à comprendre le message vocal pour le moment. Écrivez votre demande, s'il vous plaît.",
                "vocal": None,
                "status": "error",
            }
    texte = (texte or "").strip()[:600]
    n = core.norm(texte)
    if not n:
        return {
            "texte": "Je n'ai rien reçu. Envoyez un message vocal ou écrit.",
            "vocal": None,
            "status": "error",
        }
    if n in SALUTS or n in RECOMMENCER:
        try:
            store.effacer_conversation(cle)
        except store.StoreIndisponible:
            pass
        return {
            "texte": (
                ACCUEIL if n in SALUTS else "D'accord, on recommence.\n\n" + ACCUEIL
            ),
            "vocal": None,
            "status": "accueil",
        }

    try:
        etat = store.lire_conversation(cle)
    except store.StoreIndisponible:
        etat = None
    llm, confirmer = None, False
    attend_oui = bool(etat and etat.get("confirmation"))  # réponse à « C'est bien cela ? »
    if attend_oui:
        try:
            store.effacer_conversation(cle)
        except store.StoreIndisponible:
            pass
        if n in NON:
            return {
                "texte": "D'accord. Redites votre demande.",
                "vocal": None,
                "status": "needs_info",
            }
        if n in OUI:
            texte = "oui"  # on calcule avec ce qui a été confirmé
        else:
            etat, attend_oui = None, False  # autre chose : c'est une nouvelle demande
    if not attend_oui:
        llm = services.extraire_llm(texte, langue)
        if langue != "fr":
            llm = lexique.appliquer(llm, texte, langue)
            confirmer = True
    try:
        r = core.conseiller(texte, etat, llm, confirmer=confirmer)
    except FileNotFoundError:
        return {
            "texte": "La base de prix n'est pas installée sur ce serveur.",
            "vocal": None,
            "status": "error",
        }
    except Exception:
        return {
            "texte": "Une erreur est survenue. Réessayez dans un instant.",
            "vocal": None,
            "status": "error",
        }

    try:
        if r["status"] == "needs_info" and r.get("state"):
            store.ecrire_conversation(cle, r["state"])
        elif r["status"] == "confirm":
            store.ecrire_conversation(cle, {**r["state"], "confirmation": True})
        else:
            store.effacer_conversation(cle)
    except store.StoreIndisponible:
        if r["status"] == "confirm":  # pas de mémoire du dialogue : on ne peut pas attendre le « oui »
            r = core.conseiller(texte, None, llm)
    r = reponses_locales.localiser(r, langue)
    rep = r.get("reponse_texte") or ""
    if r["status"] == "confirm":
        rep += "\n\nRépondez *oui* ou *non*."
    if transcrit:
        rep = f"🎙️ J'ai compris : « {transcrit} »\n\n{rep}"  # le producteur vérifie ce que Dagbé a entendu
    return {
        "texte": rep[:MAX_TEXTE],
        "vocal": r.get("reponse_vocale"),
        "status": r["status"],
        "langue_reponse": r.get("langue_reponse", "fr"),
        "segments": r.get("reponse_segments"),
    }


# ----------------------------------------------------------------------------- Twilio (bac à sable WhatsApp)
def signature_twilio(url, params, jeton):
    """HMAC-SHA1 (clé : jeton d'authentification) de l'URL suivie des paramètres triés (nom puis valeur), en base64."""
    s = url + "".join(k + str(params[k]) for k in sorted(params))
    return base64.b64encode(
        hmac.new(jeton.encode(), s.encode(), hashlib.sha1).digest()
    ).decode()


def signature_valide(url, params, signature, jeton):
    return bool(jeton and signature) and hmac.compare_digest(
        signature_twilio(url, params, jeton), signature
    )


def telecharger_media(url, sid, jeton):
    """Télécharge le message vocal chez Twilio (accès protégé par SID:jeton). Lève ServiceIndisponible en cas d'échec."""
    if not re.match(
        r"^https://[a-z0-9.-]*twilio\.com/", url
    ):  # on n'envoie jamais le jeton ailleurs que chez Twilio
        raise services.ServiceIndisponible("adresse du média inattendue")
    try:
        r = requests.get(url, auth=(sid, jeton), timeout=15)
    except requests.RequestException as e:
        raise services.ServiceIndisponible(type(e).__name__)
    if r.status_code != 200:
        raise services.ServiceIndisponible(f"média : HTTP {r.status_code}")
    return r.content


def twiml(texte):
    from xml.sax.saxutils import escape

    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(texte)}</Message></Response>'

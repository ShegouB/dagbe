"""Dagbé — API FastAPI (point d'entrée Vercel : `app`).

  POST /api/advice       voix (audio) ou texte  -> transcription -> extraction -> calcul -> réponse
  POST /api/tts          texte -> audio WAV (Gemini, palier gratuit) ; en cas d'échec le navigateur lit lui-même
  GET  /api/zones        zones et produits connus (listes de choix)
  GET  /api/prix         prix d'une zone (HDX croisé avec les contributions)
  POST /api/contribuer   un prix donné volontairement
  POST /api/extraire     voix/texte -> champs pour pré-remplir le formulaire de contribution
  POST /api/whatsapp     webhook Twilio (bac à sable WhatsApp) : message vocal ou écrit -> réponse
  POST /api/whatsapp/simuler  même chose pour la page de simulation /whatsapp.html
  POST /api/relais       relais WhatsApp (relais_whatsapp/, whatsapp-web.js), protégé par RELAIS_JETON
  GET  /api/cron/hdx     mise à jour des prix HDX (tâche planifiée, protégée par CRON_SECRET)
  GET  /api/health       état des clés et des bases

Aucun état n'est gardé sur le serveur (Vercel) : l'état du dialogue circule dans `state`.
"""

import hmac
import json
import os

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from agriprix import (
    api,
    canal,
    chemins,
    core,
    langues,
    lexique,
    reponses_locales,
    services,
    store,
    sync,
)

app = FastAPI(title="Dagbé")
PUBLIC = chemins.RACINE / "public"
MAX_AUDIO = 4_000_000  # Vercel limite le corps d'une requête à 4,5 Mo


def _erreur(message, code=200, **extra):
    """Erreur lisible ET dite à voix haute par le front (reponse_vocale)."""
    return JSONResponse(
        {
            "status": "error",
            "reponse_texte": message,
            "reponse_vocale": message,
            **extra,
        },
        status_code=code,
    )


def _ip(request: Request):
    return (
        (
            request.headers.get("x-forwarded-for")
            or (request.client.host if request.client else "")
        )
        .split(",")[0]
        .strip()
    )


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


def langues_actives():
    """Langues proposées : le français seul, sauf si LANGUES_LOCALES=1."""
    if os.getenv("LANGUES_LOCALES") == "1":
        return ["fr", "fon", "yo"]
    return ["fr"]


async def _texte_de(audio, text, langue="fr"):
    """Texte de la demande : transcription de l'audio, ou texte saisi."""
    if audio is not None:
        data = await audio.read()
        if len(data) > MAX_AUDIO:
            raise ValueError("L'enregistrement est trop long. Parlez plus brièvement.")
        if len(data) < 1500:
            raise ValueError("Je n'ai rien entendu. Appuyez sur le micro et parlez.")
        if langue != "fr":
            return langues.transcrire(data, audio.filename or "audio.webm", langue)
        return services.transcrire(data, audio.filename or "audio.webm", _vocabulaire())
    return (text or "").strip()[:600]


@app.post("/api/advice")
async def advice(
    text: str = Form(None),
    state: str = Form(None),
    audio: UploadFile = File(None),
    langue: str = Form("fr"),
    confirme: str = Form(None),
):
    langue = langue if langue in langues_actives() else "fr"
    try:
        etat = json.loads(state) if state else None
    except ValueError:
        etat = None
    try:
        try:
            if confirme and etat:  # « Oui » : on calcule avec ce qui a été confirmé
                return reponses_locales.localiser(
                    core.conseiller("oui", etat, None), langue
                )
            texte = (await _texte_de(audio, text, langue))[:600]
        except ValueError as e:
            return _erreur(str(e), state=etat)
        except langues.LangueIndisponible as e:
            return _erreur(
                "Je ne sais pas encore comprendre la voix dans cette langue. Vous pouvez écrire votre demande.",
                detail=str(e),
                state=etat,
            )
        except services.ServiceIndisponible as e:
            return _erreur(
                "Je n'arrive pas à comprendre l'enregistrement pour le moment. Vous pouvez écrire votre demande.",
                detail=str(e),
                state=etat,
            )
        llm = services.extraire_llm(texte, langue) if texte else None
        if langue != "fr":
            llm = lexique.appliquer(llm, texte, langue)
        elif llm and llm.get("produit") and not core.match_product(llm["produit"]):
            # langue non choisie : un produit inconnu en français est cherché dans le lexique local
            local = lexique.produit_toutes_langues(str(llm["produit"]))
            if local:
                llm = {**llm, "produit": local}
        r = core.conseiller(texte, etat, llm, confirmer=langue != "fr")
        return reponses_locales.localiser(r, langue)
    except FileNotFoundError as e:
        return _erreur(
            "La base de prix n'est pas installée sur ce serveur.", detail=str(e)
        )
    except Exception as e:  # on ne laisse jamais le front sans réponse parlable
        return _erreur(
            "Une erreur est survenue. Réessayez ou voyez l'agent de la coopérative.",
            detail=type(e).__name__,
            state=etat,
        )


@app.post("/api/tts")
async def tts(text: str = Form(...), langue: str = Form("fr")):
    text = text.strip()[:900]
    if not text:
        return Response(status_code=400)
    try:
        wav = (
            await run_in_threadpool(langues.synthese, text, langue)
            if langue in ("fon", "yo")
            else services.synthese_wav(text)
        )
        return Response(
            wav,
            media_type="audio/wav",
            headers={"Cache-Control": "no-store"},
        )
    except (services.ServiceIndisponible, langues.LangueIndisponible) as e:
        return JSONResponse(
            {"error": "tts_indisponible", "detail": str(e)}, status_code=503
        )


@app.get("/api/zones")
def zones():
    try:
        return api.zones_et_produits()
    except FileNotFoundError:
        return JSONResponse({"erreur": "base_absente"}, status_code=503)


@app.get("/api/prix")
def prix(zone: str, produit: str = None):
    try:
        r = api.prix_zone(zone, produit)
    except FileNotFoundError:
        return JSONResponse({"erreur": "base_absente"}, status_code=503)
    return JSONResponse(r, status_code=404 if r.get("erreur") else 200)


@app.post("/api/contribuer")
async def contribuer(request: Request):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return JSONResponse(
            {"ok": False, "message": "Requête invalide."}, status_code=400
        )
    code, rep = api.contribuer(data, _ip(request))
    return JSONResponse(rep, status_code=code)


@app.post("/api/extraire")
async def extraire(text: str = Form(None), audio: UploadFile = File(None)):
    try:
        texte = await _texte_de(audio, text)
    except ValueError as e:
        return JSONResponse({"erreur": str(e)}, status_code=422)
    except services.ServiceIndisponible:
        return JSONResponse(
            {
                "erreur": "Je n'arrive pas à comprendre l'enregistrement. Remplissez le formulaire."
            },
            status_code=503,
        )
    if not texte:
        return JSONResponse({"erreur": "Je n'ai rien entendu."}, status_code=422)
    return api.extraire_contribution(texte, services.extraire_llm(texte))


@app.post("/api/whatsapp")
async def whatsapp(request: Request):
    """Webhook Twilio. La signature est vérifiée : sans TWILIO_AUTH_TOKEN, ou si elle ne correspond pas, on refuse."""
    jeton, sid = os.getenv("TWILIO_AUTH_TOKEN", ""), os.getenv("TWILIO_ACCOUNT_SID", "")
    if not jeton:
        return Response("TWILIO_AUTH_TOKEN absent", status_code=503)
    params = {k: str(v) for k, v in (await request.form()).items()}
    base = (
        os.getenv("PUBLIC_URL", "").rstrip("/")
        or f"https://{request.headers.get('x-forwarded-host') or request.headers.get('host', '')}"
    )
    url = (
        base
        + request.url.path
        + (("?" + request.url.query) if request.url.query else "")
    )
    if not canal.signature_valide(
        url, params, request.headers.get("x-twilio-signature", ""), jeton
    ):
        return Response("signature invalide", status_code=403)
    cle = canal.cle_conversation("whatsapp", params.get("From", "?"))
    audio = None
    if params.get("NumMedia", "0") not in ("", "0") and params.get(
        "MediaContentType0", ""
    ).startswith("audio"):
        try:
            if not sid:
                raise services.ServiceIndisponible("TWILIO_ACCOUNT_SID absent")
            audio = await run_in_threadpool(
                canal.telecharger_media, params.get("MediaUrl0", ""), sid, jeton
            )
        except services.ServiceIndisponible:
            return Response(
                canal.twiml(
                    "Je n'arrive pas à récupérer votre message vocal. Écrivez votre demande, s'il vous plaît."
                ),
                media_type="application/xml",
            )
    r = await run_in_threadpool(
        canal.traiter, cle, params.get("Body"), audio, "audio.ogg"
    )
    return Response(canal.twiml(r["texte"]), media_type="application/xml")


@app.post("/api/whatsapp/simuler")
async def whatsapp_simuler(
    session: str = Form(...),
    text: str = Form(None),
    audio: UploadFile = File(None),
    langue: str = Form("fr"),
):
    """Page /whatsapp.html : mêmes réponses que sur WhatsApp, sans compte ni téléphone."""
    cle = canal.cle_conversation("simulation", session[:64])
    data = await audio.read() if audio is not None else None
    r = await run_in_threadpool(
        canal.traiter,
        cle,
        text,
        data,
        (audio.filename if audio is not None else None) or "audio.webm",
        langue if langue in langues_actives() else "fr",
    )
    return JSONResponse(r)


@app.post("/api/relais")
async def relais(
    request: Request,
    session: str = Form(...),
    text: str = Form(None),
    audio: UploadFile = File(None),
    langue: str = Form("fr"),
):
    """Relais WhatsApp (vrais messages) : mêmes réponses que la simulation, accès protégé par un jeton."""
    jeton = os.getenv("RELAIS_JETON", "")
    if not jeton:
        return JSONResponse({"erreur": "RELAIS_JETON absent"}, status_code=503)
    if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {jeton}"):
        return JSONResponse({"erreur": "jeton invalide"}, status_code=401)
    cle = canal.cle_conversation("whatsapp", session[:64])
    data = await audio.read() if audio is not None else None
    r = await run_in_threadpool(
        canal.traiter,
        cle,
        text,
        data,
        (audio.filename if audio is not None else None) or "audio.ogg",
        langue if langue in langues_actives() else "fr",
    )
    return JSONResponse(r)


@app.get("/api/cron/hdx")
def cron_hdx(request: Request):
    """Appelée chaque jour par la tâche planifiée Vercel (vercel.json) : API HDX -> base Neon."""
    secret = os.getenv("CRON_SECRET", "")
    if not secret:
        return JSONResponse({"erreur": "CRON_SECRET absent"}, status_code=503)
    if not hmac.compare_digest(
        request.headers.get("authorization", ""), f"Bearer {secret}"
    ):
        return JSONResponse({"erreur": "non autorisé"}, status_code=401)
    r = sync.executer(ecrire_neon=True)
    core._live["verif"] = (
        0.0  # cette instance relit la nouvelle copie dès la prochaine requête
    )
    return JSONResponse(r, status_code=200 if r["ok"] else 502)


@app.get("/api/health")
def health():
    try:
        produits, zones_ = core.load_lists()
        base = {
            "ok": True,
            "produits": len(produits),
            "zones": len(zones_),
        }
    except Exception as e:
        base = {"ok": False, "detail": str(e)}
    collecte = {"configuree": store.configure(), "ok": False}
    if collecte["configuree"]:
        try:
            store.recentes(1)
            collecte["ok"] = True
        except store.StoreIndisponible as e:
            collecte["detail"] = str(e)
    prix_hdx = core.source_prix()
    if collecte["configuree"]:
        try:
            prix_hdx["synchro"] = store.etat_prix_hdx()
        except store.StoreIndisponible:
            pass
    return {
        "base": base,
        "langues": langues_actives(),
        "prix_hdx": prix_hdx,
        "collecte": collecte,
        "asr": bool(os.getenv("GROQ_API_KEY")),
        "llm": bool(os.getenv("GEMINI_API_KEY")),
        "tts": bool(os.getenv("GEMINI_API_KEY")),
        "hypotheses": {
            "transport_fcfa_par_kg_km": core.TRANSPORT_FCFA_PAR_KG_KM,
            "distance_max_km": core.MAX_DISTANCE_KM,
        },
    }


# Fichiers de l'interface (en local ; sur Vercel, public/ est servi directement par le CDN). Monté en dernier : l'API a priorité.
if PUBLIC.is_dir():
    app.mount("/", StaticFiles(directory=PUBLIC, html=True), name="public")

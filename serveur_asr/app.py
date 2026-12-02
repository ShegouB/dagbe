"""Petit serveur de voix fon (reconnaissance et synthèse), compatible avec FON_ASR_URL de Dagbé.

    pip install fastapi uvicorn python-multipart transformers torch
    ASR_JETON=un-secret uvicorn app:app --host 0.0.0.0 --port 8001

Dagbé appelle  POST <FON_ASR_URL>/audio/transcriptions  (champ `file`) et lit `{"text": ...}`.
Mettre FON_ASR_URL=https://<adresse>/v1 et FON_ASR_KEY=<ASR_JETON> dans le .env de Dagbé.
Modèle : dyeto/kanbior-fon-asr-v1 (Whisper-small, CC-BY-SA-4.0). Le jeton de langue reste « fr » : c'est ainsi qu'il a été entraîné.
Les formats webm/ogg/m4a envoyés par les navigateurs sont décodés par ffmpeg (doit être installé).
"""

import hmac
import io
import os
import tempfile
import wave

import torch
from fastapi import Body, FastAPI, File, Header, HTTPException, Response, UploadFile
from transformers import pipeline

MODELE = os.getenv("ASR_MODELE", "dyeto/kanbior-fon-asr-v1")
JETON = os.getenv("ASR_JETON", "")
MODELE_VOIX = os.getenv("TTS_MODELE", "facebook/mms-tts-fon")  # licence CC-BY-NC-4.0 : usage non commercial
app = FastAPI(title="Voix fon")
_asr = None
_voix = None


def asr():
    """Charge le modèle à la première demande (le démarrage reste rapide)."""
    global _asr
    if _asr is None:
        _asr = pipeline(
            "automatic-speech-recognition",
            model=MODELE,
            device=0 if torch.cuda.is_available() else -1,
            chunk_length_s=30,
            generate_kwargs={"language": "fr", "task": "transcribe"},
        )
    return _asr


@app.get("/health")
def health():
    return {"ok": True, "modele": MODELE, "gpu": torch.cuda.is_available()}


@app.post("/v1/audio/transcriptions")
async def transcriptions(
    file: UploadFile = File(...), authorization: str = Header("")
):
    if JETON and not hmac.compare_digest(authorization, f"Bearer {JETON}"):
        raise HTTPException(401, "jeton invalide")
    audio = await file.read()
    if not audio or len(audio) > 10_000_000:
        raise HTTPException(400, "audio vide ou trop long")
    suffixe = os.path.splitext(file.filename or "")[1] or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffixe) as f:
        f.write(audio)
        f.flush()
        return {"text": asr()(f.name)["text"].strip()}


def voix():
    """Charge la synthèse vocale (VITS) à la première demande."""
    global _voix
    if _voix is None:
        from transformers import AutoTokenizer, VitsModel

        _voix = (
            AutoTokenizer.from_pretrained(MODELE_VOIX),
            VitsModel.from_pretrained(MODELE_VOIX).eval(),
        )
    return _voix


@app.post("/v1/audio/speech")
def parole(corps: dict = Body(...), authorization: str = Header("")):
    """Texte fon -> WAV mono 16 bits."""
    if JETON and not hmac.compare_digest(authorization, f"Bearer {JETON}"):
        raise HTTPException(401, "jeton invalide")
    texte = str(corps.get("input") or "").strip()[:900]
    if not texte:
        raise HTTPException(400, "texte vide")
    tokenizer, modele = voix()
    with torch.no_grad():
        onde = modele(**tokenizer(texte, return_tensors="pt")).waveform[0]
    pcm = (onde.clamp(-1, 1) * 32767).short().cpu().numpy().tobytes()
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(modele.config.sampling_rate)
        w.writeframes(pcm)
    return Response(tampon.getvalue(), media_type="audio/wav")

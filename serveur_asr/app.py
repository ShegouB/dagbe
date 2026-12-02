"""Petit serveur de reconnaissance vocale fon, compatible avec FON_ASR_URL de Dagbé.

    pip install fastapi uvicorn python-multipart transformers torch
    ASR_JETON=un-secret uvicorn app:app --host 0.0.0.0 --port 8001

Dagbé appelle  POST <FON_ASR_URL>/audio/transcriptions  (champ `file`) et lit `{"text": ...}`.
Mettre FON_ASR_URL=https://<adresse>/v1 et FON_ASR_KEY=<ASR_JETON> dans le .env de Dagbé.
Modèle : dyeto/kanbior-fon-asr-v1 (Whisper-small, CC-BY-SA-4.0). Le jeton de langue reste « fr » : c'est ainsi qu'il a été entraîné.
Les formats webm/ogg/m4a envoyés par les navigateurs sont décodés par ffmpeg (doit être installé).
"""

import hmac
import os
import tempfile

import torch
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from transformers import pipeline

MODELE = os.getenv("ASR_MODELE", "dyeto/kanbior-fon-asr-v1")
JETON = os.getenv("ASR_JETON", "")
app = FastAPI(title="ASR fon")
_asr = None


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

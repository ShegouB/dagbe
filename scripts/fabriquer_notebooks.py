"""Fabrique les notebooks en double (Colab et Kaggle) à partir d'un seul gabarit.

  python scripts/fabriquer_notebooks.py

Le lexique et le serveur de voix sont incrustés dans les notebooks (%%writefile) : rien à téléverser.
Ce script n'est pas dans l'archive équipe.
"""

import json
from pathlib import Path

PROJET = Path(__file__).resolve().parent.parent
SORTIE = PROJET / "notebooks"

PLATEFORMES = {
    "colab": {
        "nom": "Colab",
        "gpu": "Exécution > Modifier le type d'exécution > GPU (T4).",
        "dossier": "/content",
        "telecharger": "from google.colab import files\nfiles.download('resultats_asr_fon.csv')",
    },
    "kaggle": {
        "nom": "Kaggle",
        "gpu": "Panneau de droite (Settings) : Accelerator = **GPU T4 x2** (éviter P100, trop ancien pour PyTorch récent) et **Internet = On** (compte vérifié par téléphone).",
        "dossier": "/kaggle/working",
        "telecharger": "print('Fichier dans /kaggle/working : onglet Output (à droite) ou clic droit dans l\\'explorateur.')",
    },
}


def md(t):
    return {"cell_type": "markdown", "metadata": {}, "source": t.splitlines(True)}


def code(t):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t.splitlines(True)}


def ecrire(nom, cellules):
    nb = {
        "cells": cellules,
        "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3"}},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    (SORTIE / nom).write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")


def ecrire_fichier_cellule(chemin, contenu):
    return code(f"%%writefile {chemin}\n{contenu.rstrip()}\n")


def notebook_asr(p, cle):
    lexique = (PROJET / "agriprix" / "lexique_local.csv").read_text(encoding="utf-8")
    return [
        md(f"""# Voix fon sur le jeu J'aime ma langue — kanbior et MMS ({p['nom']})
Jeu : `JaimeMaLangue/JML-fon-speech-v1` (CC-BY-SA-4.0, 650 locuteurs, WAV 16 kHz).
On compare deux modèles sur des phrases qui contiennent des mots de produit du lexique :
- **kanbior** (`dyeto/kanbior-fon-asr-v1`, Whisper-small, CC-BY-SA-4.0) : écrit du fon avec ses tons ;
- **MMS zero-shot** (`mms-meta/mms-zeroshot-300m`, licence **CC-BY-NC-4.0**, non commerciale) : écrit en « uroman » (lettres latines sans tons), donc comparé sur la forme romanisée.
Ce qu'on mesure : l'erreur au caractère (CER) et **la part des mots de produit retrouvés** (ce qui permet à Dagbé de reconnaître un produit).
**GPU requis** : {p['gpu']} Environ 3 Go à télécharger."""),
        md("## 1. Installation, lexique, données"),
        code("!pip -q install transformers huggingface_hub soundfile librosa pandas uroman"),
        ecrire_fichier_cellule("lexique_local.csv", lexique),
        code("""import os, re, tarfile, unicodedata
import pandas as pd
from huggingface_hub import hf_hub_download
REPO = "JaimeMaLangue/JML-fon-speech-v1"
df = pd.read_csv(hf_hub_download(REPO, "transcribed.csv", repo_type="dataset"))

EQUIV = str.maketrans({"ɔ": "o", "ɛ": "e", "ɖ": "d", "ɓ": "b", "ŋ": "n"})
def norm(t):
    t = unicodedata.normalize("NFD", str(t).lower().translate(EQUIV))
    return "".join(c for c in t if not unicodedata.combining(c))
def mots_de(t): return re.findall(r"\\w+", norm(t))
def contient(texte, mot):
    return f" {mot} " in " " + " ".join(mots_de(texte)) + " "

# mots du lexique fon sans ambiguïté (on laisse de côté « sú/sǔ » et « blé »)
lex = pd.read_csv("lexique_local.csv")
lex = lex[(lex.langue == "fon") & (lex.statut == "a_valider")]
mots = {" ".join(mots_de(m)): fr for m, fr in zip(lex["mot"], lex["mot_fr"])}
df["produits"] = df["transcription"].map(lambda t: [m for m in sorted(mots, key=len, reverse=True) if contient(t, m)])
avec = df[df["produits"].map(len) > 0]
print(len(avec), "phrases sur", len(df), "contiennent un mot de produit")"""),
        md("## 2. Échantillon audio (60 phrases de la première archive)"),
        code("""tar_path = hf_hub_download(REPO, "audio_transcribed_000.tar", repo_type="dataset")
with tarfile.open(tar_path) as t:
    noms = {os.path.basename(m.name): m.name for m in t.getmembers() if m.isfile()}
avec = avec.assign(base=avec["audio_path"].map(os.path.basename))
echantillon = avec[avec["base"].isin(noms)].head(60).copy()
os.makedirs("audio", exist_ok=True)
with tarfile.open(tar_path) as t:
    for b in echantillon["base"]:
        t.extract(noms[b], "audio")
chemins = {b: os.path.join("audio", noms[b]) for b in echantillon["base"]}
print(len(echantillon), "phrases retenues")"""),
        md("## 3. kanbior"),
        code("""import torch
from transformers import pipeline
dev = 0 if torch.cuda.is_available() else -1
print("GPU :", torch.cuda.is_available())
asr = pipeline("automatic-speech-recognition", model="dyeto/kanbior-fon-asr-v1", device=dev, chunk_length_s=30,
               generate_kwargs={"language": "fr", "task": "transcribe"})
echantillon["kanbior"] = [asr(chemins[b])["text"].strip() for b in echantillon["base"]]
echantillon[["transcription", "kanbior"]].head(8)"""),
        md("## 4. MMS zero-shot\nSortie en uroman (lettres latines sans tons) : on compare à la référence romanisée avec le même outil."),
        code("""import librosa, numpy as np
from transformers import Wav2Vec2ForCTC, AutoProcessor
try:
    import uroman as ur
    _u = ur.Uroman()
    romaniser = lambda t: _u.romanize_string(str(t))
except Exception as e:                      # secours : simple repli sans accents
    print("uroman indisponible, repli sans accents :", e)
    romaniser = norm

MMS = "mms-meta/mms-zeroshot-300m"
proc = AutoProcessor.from_pretrained(MMS)
mms = Wav2Vec2ForCTC.from_pretrained(MMS).to("cuda" if dev == 0 else "cpu").eval()

def transcrire_mms(chemin):
    y, _ = librosa.load(chemin, sr=16000)
    entree = proc(y, sampling_rate=16000, return_tensors="pt").to(mms.device)
    with torch.no_grad():
        logits = mms(**entree).logits
    return proc.batch_decode(logits.argmax(-1))[0]

echantillon["mms"] = [transcrire_mms(chemins[b]) for b in echantillon["base"]]
echantillon[["transcription", "mms"]].head(8)"""),
        md("## 5. Résultats"),
        code("""def lettres(t): return re.sub(r"[^a-z]", "", norm(t))
def cer(a, b):
    a, b = lettres(a), lettres(b)
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j-1] + 1, prev + (ca != cb))
    return d[-1] / max(len(a), 1)

# kanbior : mots entiers, comme Dagbé
echantillon["cer_kanbior"] = [cer(a, b) for a, b in zip(echantillon["transcription"], echantillon["kanbior"])]
k_ok = sum(contient(l.kanbior, m) for l in echantillon.itertuples() for m in l.produits)
total = sum(len(p) for p in echantillon["produits"])

# MMS : comparaison sur la forme romanisée, mot cherché sans espaces (plus indulgent)
echantillon["ref_uroman"] = echantillon["transcription"].map(romaniser)
echantillon["cer_mms"] = [cer(romaniser(a), b) for a, b in zip(echantillon["transcription"], echantillon["mms"])]
m_ok = sum(lettres(romaniser(m)) in lettres(l.mms) for l in echantillon.itertuples() for m in l.produits)

print(f"kanbior : CER moyen {echantillon['cer_kanbior'].mean():.0%} (médian {echantillon['cer_kanbior'].median():.0%}) ; mots de produit retrouvés {k_ok}/{total} ({k_ok/max(total,1):.0%})")
print(f"MMS     : CER moyen {echantillon['cer_mms'].mean():.0%} (médian {echantillon['cer_mms'].median():.0%}) ; mots de produit retrouvés (indulgent) {m_ok}/{total} ({m_ok/max(total,1):.0%})")
echantillon.to_csv("resultats_asr_fon.csv", index=False)
""" + p["telecharger"]),
        md("""## 6. Comment lire
- **Mots retrouvés ≥ 80 %** : la voix peut alimenter le lexique directement.
- **40 à 80 %** : il faut un rapprochement approché sur les mots du lexique, plus la confirmation avec photo.
- **< 40 %** : on garde l'écrit en fon.
Le test du MMS est indulgent (le mot est cherché sans espaces dans une chaîne de lettres) : s'il perd quand même contre kanbior, l'écart est réel. N'oubliez pas que MMS est non commercial."""),
    ]


def notebook_serveur(p, cle):
    app = (PROJET / "serveur_asr" / "app.py").read_text(encoding="utf-8")
    return [
        md(f"""# Serveur de voix fon pour Dagbé ({p['nom']})
Lance le serveur de voix fon (reconnaissance kanbior et synthèse MMS-TTS, cette dernière non commerciale) sur le GPU gratuit et l'expose par une adresse publique temporaire.
**À faire avant** : {p['gpu']}

**Adresse et clé fixes (recommandé)** : créer un compte gratuit sur ngrok.com, copier son *authtoken* et son *domaine statique gratuit* (Dashboard → Domains), puis ajouter trois secrets au notebook (Kaggle : *Add-ons → Secrets* ; Colab : icône clé) : `NGROK_AUTHTOKEN`, `NGROK_DOMAINE` (ex. `mon-nom.ngrok-free.app`) et `ASR_JETON` (une longue chaîne au choix). Dagbé se règle alors **une seule fois** (`FON_ASR_URL=https://<domaine>/v1`, `FON_ASR_KEY=<ASR_JETON>`) : il suffit ensuite d'exécuter le notebook avant une démo.
Sans ces secrets, le notebook utilise une adresse temporaire et une clé aléatoire, à recopier dans le `.env` à chaque session. Garder la session ouverte pendant la démo."""),
        code("""!pip -q install fastapi uvicorn python-multipart transformers
!wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared && chmod +x cloudflared
!mkdir -p serveur_asr"""),
        ecrire_fichier_cellule("serveur_asr/app.py", app),
        code("""import os, re, secrets, subprocess, time
import requests
subprocess.run(["pkill", "-f", "uvicorn"])      # relancer cette cellule ne doit pas laisser un ancien serveur (et son ancienne clé)
subprocess.run(["pkill", "-f", "cloudflared"])
time.sleep(2)
def secret(nom):
    # secret du notebook (Kaggle ou Colab), sinon variable d'environnement, sinon None
    try:
        from kaggle_secrets import UserSecretsClient
        return UserSecretsClient().get_secret(nom)
    except Exception:
        pass
    try:
        from google.colab import userdata
        return userdata.get(nom)
    except Exception:
        return os.environ.get(nom)

NGROK_TOKEN, NGROK_DOMAINE = secret("NGROK_AUTHTOKEN"), secret("NGROK_DOMAINE")
FIXE = bool(NGROK_TOKEN and NGROK_DOMAINE)
JETON = secret("ASR_JETON") or secrets.token_urlsafe(16)
serveur = subprocess.Popen(["python", "-m", "uvicorn", "app:app", "--port", "8001"], cwd="serveur_asr",
                           env={**os.environ, "ASR_JETON": JETON})
for _ in range(30):
    try:
        print(requests.get("http://localhost:8001/health", timeout=2).json())
        print("Serveur prêt. Clé de cette session :", JETON); break
    except Exception:
        time.sleep(1)"""),
        code("""if FIXE:
    subprocess.run(["python", "-m", "pip", "-q", "install", "-U", "pyngrok"])
    from pyngrok import conf, ngrok
    domaine = NGROK_DOMAINE.replace("https://", "").strip("/ ")
    url = "https://" + domaine
    ngrok.kill()
    conf.get_default().auth_token = NGROK_TOKEN  # sans réécrire le fichier de config (« déjà enregistré » au 2e lancement)
    try:
        ngrok.connect(8001, "http", url=url)         # ngrok v3 (récent) : option « url »
    except Exception:
        ngrok.connect(8001, "http", domain=domaine)  # ancien format : option « domain »
    print("Adresse fixe active. Dans le .env de Dagbé (à faire une seule fois) :\\n")
else:
    tunnel = subprocess.Popen(["./cloudflared", "tunnel", "--url", "http://localhost:8001"],
                              stderr=subprocess.PIPE, text=True)
    for ligne in tunnel.stderr:
        m = re.search(r"https://[-a-z0-9]+\\.trycloudflare\\.com", ligne)
        if m:
            url = m.group(0)
            print("Adresse temporaire. À mettre dans le .env de Dagbé à chaque session :\\n")
            break
print(f"FON_ASR_URL={url}/v1")
print(f"FON_ASR_KEY={JETON}")
print("LANGUES_LOCALES=1")"""),
        md("""Test rapide depuis votre ordinateur (avec un vocal `vocal.wav`) :
```
curl -H "Authorization: Bearer <FON_ASR_KEY>" -F file=@vocal.wav <FON_ASR_URL>/audio/transcriptions
```
Le premier appel est lent (chargement du modèle, environ 1 Go)."""),
    ]


def main():
    for cle, p in PLATEFORMES.items():
        ecrire(f"asr_fon_jml_{cle}.ipynb", notebook_asr(p, cle))
        ecrire(f"serveur_asr_{cle}.ipynb", notebook_serveur(p, cle))
    ancien = SORTIE / "asr_fon_jml.ipynb"  # ancien nom, avant la séparation Colab / Kaggle
    if ancien.exists():
        ancien.unlink()


if __name__ == "__main__":
    main()

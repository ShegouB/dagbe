# Dagbé — « Le bon prix, à voix haute »

Solution du groupe 11 (WinIA-Tech) pour le cas d'usage **Aide à la décision tarifaire sur les marchés** (Les Samedis de l'IA).

## Pourquoi cette solution

Un producteur à qui l'on propose un prix pour sa récolte n'a pas de moyen simple de savoir si l'offre est bonne : les prix des autres marchés ne sont pas à portée de main, le transport pèse sur la marge, et beaucoup de producteurs lisent peu ou pas du tout.
Dagbé répond à une question précise : **« on m'offre tel prix pour tant de kilos à tel endroit : est-ce bon, et où vendre mieux ? »**
Le producteur parle (ou écrit) ; Dagbé répond **à voix haute** avec un verdict simple (vert / orange / rouge), la marge, et les marchés accessibles, transport déduit.

Principe central : **le modèle d'IA comprend, il ne calcule pas.** Il extrait le produit, le lieu, la quantité et les prix de la phrase ; tous les chiffres viennent des données (prix du PAM/WFP via HDX HAPI et contributions des utilisateurs) et d'un calcul déterministe. Si une donnée manque, Dagbé pose la question ; si un produit ou un lieu est inconnu, il le dit au lieu d'inventer.

## Comment ça marche

```
voix ─→ reconnaissance vocale (Whisper, Groq) ─→ extraction (Gemini, JSON)
     ─→ calcul déterministe sur les prix (SQLite) ─→ texte + phrase à dire ─→ voix (Gemini TTS)
```

Langues locales (fon, yoruba), désactivées par défaut (`LANGUES_LOCALES=1`) : le texte écrit est lu par Gemini, un lexique fixe les noms de produits et de lieux, et le producteur **confirme** (photo du produit + chiffres compris) avant tout calcul. La voix fon passe par un petit serveur séparé (voir `notebooks/`).

## Structure

```
01-agriculture/
├── src/
│   ├── app.py               API FastAPI + service de l'interface
│   └── agriprix/
│       ├── core.py          extraction par règles, rapprochement produit/lieu, calcul, rédaction de la réponse
│       ├── services.py      appels Groq (voix → texte), Gemini (extraction, voix)
│       ├── api.py, store.py prix par zone, contributions des utilisateurs (SQLite/Postgres)
│       ├── hdx.py, sync.py  téléchargement des prix HDX HAPI
│       ├── langues.py, lexique.py (+ lexique_local.csv)   fon / yoruba
│       ├── evaluation.py    banc d'essai des langues locales
│       ├── canal.py         porte d'entrée WhatsApp (simulation)
│       └── admin.py, chemins.py
├── public/                  interface mobile installable (PWA)
├── data/                    prices.db (créée localement, non versionnée)
├── tests/                   tests pytest
├── corpus/                  30 phrases de test pour les langues locales
├── notebooks/               bancs d'essai et serveur de voix (Colab et Kaggle)
├── docs/dagbe.md            ce document
└── requirements.txt
```

## Lancer en local

Python 3.11 ou plus. Depuis le dossier `01-agriculture` :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env            # puis remplir les clés (voir plus bas)
```

**1. Les clés (fichier `.env`, jamais versionné)**

| Variable | À quoi elle sert | Où l'obtenir |
|---|---|---|
| `GROQ_API_KEY` | reconnaissance vocale (français) | console.groq.com (gratuit) |
| `GEMINI_API_KEY` | extraction, voix de réponse | aistudio.google.com (gratuit) |
| `HDX_EMAIL` | télécharger les prix (étape 2) | votre adresse e-mail suffit |
| `DATABASE_URL=sqlite:///contrib.db` | enregistrer les prix donnés par les utilisateurs | optionnel, en local |
| `LANGUES_LOCALES=1` | active fon / yoruba | optionnel |
| `FON_ASR_URL`, `FON_ASR_KEY` | voix en fon (serveur du notebook) | optionnel |
| `NAIJA_ASR_KEY` | voix en yoruba (usage non commercial) | optionnel |

Sans clé, l'application démarre mais ne comprend pas la voix : le texte écrit marche avec les règles locales seulement.

**2. Les prix** (une fois)

```bash
export HDX_EMAIL=vous@exemple.org
PYTHONPATH=src python -m agriprix.sync --sans-neon --fichier data/prices.db
```

**3. Démarrer**

```bash
python -m uvicorn app:app --app-dir src --env-file .env --reload
```
Ouvrir http://127.0.0.1:8000 (le micro demande l'autorisation du navigateur). `/api/health` indique ce qui est configuré. Aperçu sans clés : `http://127.0.0.1:8000/?exemple`.

**4. Tests**

```bash
PYTHONPATH=src python -m pytest
```

## Notebooks (`notebooks/`)

Les deux notebooks de voix existent en version **Colab** et **Kaggle** (GPU gratuit dans les deux cas) :
- `asr_fon_jml_colab` / `_kaggle` : mesure la reconnaissance vocale fon sur le jeu J'aime ma langue (kanbior et MMS comparés) ;
- `serveur_asr_colab` / `_kaggle` : lance le serveur de voix fon et donne les valeurs de `FON_ASR_URL` et `FON_ASR_KEY` ;
- `comparaison_langues` (Colab) : banc d'essai écrit fon / yoruba (corpus de 30 phrases).

## Sources et limites

Prix : WFP via HDX HAPI et contributions volontaires. La décision de vendre appartient au producteur ; chaque chiffre est calculé, jamais inventé par l'IA. Licences : le jeu J'aime ma langue est en CC-BY-SA-4.0 ; certains modèles de voix (MMS-TTS, Naija Speech) sont non commerciaux.

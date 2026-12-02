# Dagbé — le bon prix, à voix haute

Un micro, une question en français, une réponse **parlée** : l'agriculteur dit l'offre qu'on lui fait,
l'application compare avec les prix du registre public et dit si l'offre est bonne, avec la marge et les
marchés accessibles (transport déduit).

```
micro (navigateur) ─audio→ /api/advice ─→ Whisper (Groq) ─→ Gemini (extraction JSON)
                                       ─→ calcul déterministe sur data/prices.db ─→ texte + phrase à dire
navigateur ─texte→ /api/tts ─→ Gemini TTS (gratuit)  ──(sinon)──→ voix du navigateur
```

Règle d'or : le modèle comprend, il ne calcule pas. Prix, distances, marges viennent de `data/prices.db` et
de `agriprix/core.py`. Information manquante → le serveur pose la question **à voix haute** et le micro se rouvre.
Produit ou lieu inconnu → il le dit au lieu d'inventer.

## 0. Application mobile installable (PWA)
Dagbé est pensé pour le téléphone : bulle vocale au pouce, résultat en feuille avec feu tricolore (vert / orange / rouge)
et un seul chiffre clé, détails repliés. Dès l'ouverture sur le site déployé, un bandeau propose l'installation :
- **Android / Chrome** : bouton « Installer » (invite native captée) ; sinon mode d'emploi en 2 étapes.
- **iPhone / Safari** : pas d'invite native possible, le bandeau explique « Partager → Sur l'écran d'accueil ».
- **Lien ouvert depuis WhatsApp / Facebook** : ces navigateurs intégrés ne peuvent pas installer ; le bandeau demande
  d'ouvrir dans Chrome et propose « Copier le lien ».
L'application s'ouvre ensuite en plein écran et reste lisible hors connexion (écran d'accueil + exemple). Menu ☰ :
« Économiser mes données » (voix du téléphone au lieu de la voix Gemini, ~0,5–1 Mo par réponse), exemple, saisie au clavier.
`/qr.html` affiche un QR code à faire scanner pendant la démo. Aperçus sans serveur : `/?exemple`, `/?exemple=question`,
`/?sim=ios|android|inapp`.

## Prix collectés auprès des utilisateurs (nouveau)
Onglets **Parler** (conseil sur une offre), **Prix** (choisir une zone et voir les prix, avec source, date, fiabilité et marchés
voisins) et **Contribuer** (donner un prix au formulaire ou à la voix ; la voix ne fait que pré-remplir, l'utilisateur confirme).

Croisement avec HDX (`agriprix/core.py`, fonction `resoudre`) :
- contributions des **14 derniers jours**, médiane par marché et produit, sans mélanger détail et gros ;
- **≥ 3 contributions** : le prix collecté fait référence. Fiabilité « Fiable » s'il est à ±25 % du dernier prix HDX, sinon « Indicatif ».
  Moins de 3 : HDX reste la référence et la collecte est mentionnée ; sans HDX : « Peu de données » ;
- une contribution à moins de 0,4× ou plus de 2,5× le dernier prix HDX est enregistrée « à vérifier » et **n'est pas utilisée** ;
- limites : 10 contributions par appareil et 30 par adresse réseau et par 24 h ; prix entre 10 et 50 000 F/kg.

**Si HDX ou la base des contributions est indisponible**, Dagbé répond quand même : copie HDX embarquée (`data/prices.db`) et/ou
contributions ; si aucune source n'a de prix, il le dit sans rien inventer.

**Activer la collecte** (Vercel ne peut pas écrire sur son disque) : *Vercel → projet → Storage → Create Database → Neon (Postgres)*
puis le connecter au projet : la variable `DATABASE_URL` est ajoutée automatiquement ; *Redeploy*. La table se crée toute seule.
`/api/health` indique `collecte.ok`. Modération dans la console SQL de Neon :
```sql
SELECT id, product, zone, price, created_at FROM contributions WHERE status = 'a_verifier' ORDER BY id DESC;
UPDATE contributions SET status = 'ok' WHERE id = 123;       -- confirmer
DELETE FROM contributions WHERE id = 123;                    -- supprimer
```
Sans `DATABASE_URL`, tout le reste fonctionne ; seul l'envoi d'une contribution répond « collecte pas encore activée ».
Pour tester en local sans Postgres : `DATABASE_URL=sqlite:///contrib.db`.

## 1. Préparer les données

Plus besoin de télécharger le CSV : la mise à jour se fait directement depuis l'API HDX HAPI.

1. **Identifiant HDX (gratuit, sans compte).** Dans un navigateur, ouvrir
   `https://hapi.humdata.org/api/v2/encode_app_identifier?application=dagbe&email=VOTRE_EMAIL` et copier la valeur renvoyée
   (ou simplement définir `HDX_EMAIL`, l'identifiant est alors calculé).
2. **Première copie embarquée (une fois, sur votre machine).**
```bash
export HDX_APP_IDENTIFIER=...      # ou HDX_EMAIL=...
python -m agriprix.sync --sans-neon --fichier data/prices.db
```
Cela crée `data/prices.db` (prix au kilo, 15 derniers mois). **Ce fichier est versionné** : c'est la copie de secours que
Vercel déploie. L'ancienne méthode (`scripts/build_data.py` sur un CSV) reste disponible en dépannage.

### Mise à jour automatique des prix HDX

```
HDX HAPI (WFP) ──► python -m agriprix.sync ──► table prix_hdx dans Neon ──► l'application (relue toutes les 5 min)
                                          └──► data/prices.db (copie de secours, versionnée seulement si elle change)
```
* **Où ça tourne.** Deux déclencheurs, au choix ou ensemble :
  * **GitHub Actions** (recommandé, pas de limite de durée) : `.github/workflows/sync-hdx.yml`, chaque jour. Secrets à créer
    dans GitHub : `DATABASE_URL` et `HDX_APP_IDENTIFIER` (ou `HDX_EMAIL`). Lancement manuel possible (onglet *Actions*).
  * **Tâche planifiée Vercel** : `vercel.json` appelle `/api/cron/hdx` chaque jour à 4 h. Définir `CRON_SECRET` (longue chaîne
    aléatoire) dans les variables Vercel. Attention : une fonction Vercel a une durée maximale ; si le téléchargement dépasse
    la limite, la tâche échoue sans rien casser et GitHub Actions prend le relais.
* **Garde-fous.** Une mise à jour est refusée si elle contient trop peu de lignes (< 200), si le nombre de lignes chute de plus
  de moitié, ou si le relevé le plus récent est plus ancien qu'avant. La copie précédente reste alors en place et l'échec est noté.
  `--force` passe outre.
* **Résilience (règle des mentors).** Neon injoignable, HDX en panne ou mise à jour refusée : l'application répond avec la
  dernière copie valide, puis avec `data/prices.db`. Une copie Neon plus ancienne que celle embarquée est ignorée.
* **Suivi.** `GET /api/health` affiche `prix_hdx` : source utilisée (`neon` ou `embarquee`), date du relevé le plus récent,
  dernière synchronisation et son résultat.
* **Commandes utiles.** `python -m agriprix.sync` (API → Neon, `DATABASE_URL` requise) ; sans `DATABASE_URL` ni `--fichier`,
  c'est une simulation qui n'écrit rien ; `--sans-neon`, `--fichier chemin`, `--force`.

## 2. Lancer en local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # puis remplir GROQ_API_KEY et GEMINI_API_KEY
uvicorn app:app --env-file .env --reload
```
Ouvrir http://localhost:8000 (ou l'adresse HTTPS de Vercel sur téléphone) (le micro fonctionne sur `localhost` et en HTTPS). Tests : `python -m pytest -q`.

## 3. Déployer sur Vercel (gratuit, offre Hobby)

Vercel exécute FastAPI nativement ; `app.py` expose `app`, `public/` est servi en statique.
1. Mettre le dossier sur GitHub (avec `data/prices.db`, **sans** `.env`).
2. vercel.com → *Add New… → Project* → importer le dépôt (preset FastAPI détecté tout seul).
3. *Settings → Environment Variables* : `GROQ_API_KEY`, `GEMINI_API_KEY` → *Deploy*.
   (ou en ligne de commande : `npm i -g vercel`, `vercel`, puis `vercel --prod`).
4. L'adresse `https://….vercel.app` est en HTTPS : le micro marche, y compris sur téléphone.
5. Vérifier `https://…/api/health` : `base.ok`, `asr`, `llm` doivent être vrais.

Limites Vercel à connaître : corps de requête ≤ 4,5 Mo (un enregistrement de 30 s fait ~0,3 Mo, c'est large) ;
aucune mémoire entre deux requêtes (c'est pourquoi l'état du dialogue voyage dans le navigateur).

## 4. La voix gratuite (Gemini TTS)
La même clé Gemini sert à la voix : créez-la sur https://aistudio.google.com/apikey (palier gratuit, quotas limités,
modèles encore en « preview »). Aucune configuration de plus. Si le quota est dépassé ou le modèle indisponible, le
navigateur lit la réponse avec sa propre voix française : la démo ne tombe jamais en silence.
Réglages optionnels (variables d'environnement) : `TTS_MODELS`, `TTS_VOICE` (ex. `Kore`, `Puck`), `GEMINI_MODEL`.

## 5. Hypothèses à valider avec l'équipe
- Transport : 0,15 F/kg/km × distance routière (1,3 × vol d'oiseau), marchés à ≤ 150 km (`TRANSPORT_FCFA_PAR_KG_KM`, `MAX_DISTANCE_KM`).
- Prix de référence : dernier prix **de détail** observé dans la zone ; verdict ±10 %. Un producteur vend souvent en gros : à trancher (les contributions distinguent détail et gros).
- Un prix de plus de 90 jours (par rapport au plus récent du produit) n'est pas proposé comme alternative.
- Produits reconnus : synonymes français dans `agriprix/core.py` (`SYNONYMS`) ; à compléter avec la liste réelle.

Sécurité : ne jamais mettre les clés dans le code ni sur GitHub ; révoquer toute clé déjà exposée.

## Noms de produits en français

Les noms HDX (anglais) sont traduits par `core.label()`. Pour lister ceux qui ne le sont pas encore
(avec `data/prices.db` présent) :

```bash
python -c "from agriprix import core; print(core.non_traduits())"
```

Ajoutez les entrées manquantes dans `BASE_FR` / `QUAL_FR` de `agriprix/core.py`.

## Produits et marchés proposés par les contributeurs

Dans l'onglet Contribuer, « Autre produit… » et « Autre localité… » permettent de proposer un nom absent des listes
(lettres seulement, 2 à 40 caractères). La contribution est enregistrée avec le statut `en_attente` : elle n'entre dans
aucun calcul tant que l'administrateur n'a pas validé le produit et/ou le marché. Un nom qui existe déjà (nom français,
pluriel, accents) n'est pas une proposition : la contribution est traitée normalement.

L'administrateur travaille depuis son ordinateur, avec `DATABASE_URL` (l'adresse de la base Neon) dans l'environnement :

```bash
python -m agriprix.admin attente                        # propositions en attente, regroupées
python -m agriprix.admin renommer produit "piment rouge" "Piment"   # regrouper des variantes d'écriture
python -m agriprix.admin produit "Piment"               # accepter un produit
python -m agriprix.admin zone "Dassa-Zoumè" 7.75 2.18   # accepter un marché (latitude, longitude)
python -m agriprix.admin rejeter produit "texte refusé" # écarter
```

Dès que le produit et le marché d'une contribution sont connus, elle est activée après le contrôle de plausibilité
habituel. Un marché doit avoir des coordonnées : sans elles, le transport vers les autres marchés ne peut pas être calculé.

Règle de fiabilité pour ce qui n'a aucun relevé HDX : il faut au moins 5 appareils différents (3 contributions
suffisent quand un relevé HDX permet la comparaison) ; en dessous, le prix est affiché « Peu de données ».
Les produits et marchés acceptés sont stockés dans la table `ajouts` de la base (relue toutes les 60 s) ; si la base est
indisponible, l'application revient à la liste HDX.


## Photos des produits

Les photos sont dans `public/produits/` (144 px, carrées) : `mais`, `haricot`, `haricot-vert`, `tomate`, `gari`, `igname`, `riz`.
Le code attend aussi `manioc.jpg`, `piment.jpg`, `oignon.jpg` et `arachide.jpg` : tant qu'elles sont absentes, le dessin de secours est affiché.
Pour un autre produit, déposer `nom.jpg` puis ajouter une ligne dans `PHOTOS` (`public/app.js`).
Avant diffusion publique, utiliser des photos libres de droits (par exemple Pexels, licence sans attribution obligatoire) ou ses propres photos.

## Ordinateur

À partir de 900 px de large, la page passe en pleine largeur (navigation en haut, accueil en deux colonnes, verdict à gauche et détails à droite, prix en grille, formulaire en deux colonnes) et affiche un QR code « Ouvrir sur votre téléphone ». Le QR est généré dans le navigateur (`public/qr.js`, bibliothèque MIT de Kazuhiko Arase), sans service externe. En dessous de 900 px, la mise en page téléphone est inchangée.


## Canal WhatsApp (simulation et bac à sable Twilio)

Même moteur que l'application (`core.conseiller`) : seule la porte d'entrée change (`agriprix/canal.py`).
Le producteur envoie un message **vocal ou écrit** ; Dagbé répond en texte et, pour un vocal, répète d'abord ce qu'il a compris
(« 🎙️ J'ai compris : … »). Si une information manque, il pose une question et se souvient de la conversation pendant 30 minutes
(base Neon, sous une empreinte du numéro : le numéro n'est jamais enregistré). Sans base Neon, chaque message est traité seul.
Commandes : *bonjour* / *aide* (accueil), *nouveau* (recommencer).

1. **Simulation (aucun compte)** : ouvrir `/whatsapp.html` (lien dans Réglages). Bulles de discussion, micro, bouton « Écouter ».
2. **Vrai WhatsApp via le bac à sable Twilio** (gratuit, pour la démonstration) :
   * Créer un compte Twilio, ouvrir *Messaging → Try it out → Send a WhatsApp message* ; envoyer le message « join … » affiché
     au numéro du bac à sable depuis son téléphone.
   * Dans la page *Sandbox settings*, champ « When a message comes in » : `https://VOTRE-SITE.vercel.app/api/whatsapp`, méthode POST.
   * Variables Vercel : `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` (la signature `X-Twilio-Signature` est vérifiée : sans jeton
     ou signature invalide, la requête est refusée) ; `PUBLIC_URL=https://VOTRE-SITE.vercel.app` si le site est derrière un domaine personnalisé.
   * Limites actuelles : réponse en **texte** seulement (pas de note vocale en retour : WhatsApp n'accepte pas le WAV produit par
     la synthèse, il faudrait une conversion en OGG/MP3) ; le bac à sable n'accepte que les numéros qui ont envoyé le code « join ».

## Langues locales (fon, yoruba) : banc d'essai

Principe : ces outils ne font que **comprendre** (voix → texte → français). Les prix et les calculs restent dans `core.py`.
Une traduction n'est jamais un fait : le canal doit répéter ce qui a été compris avant de calculer.

- `agriprix/langues.py` : `transcrire(audio, nom, langue)`, `traduire(texte, source, cible)`, `comprendre(texte, langue)`.
  Fournisseurs interchangeables (`TRADUCTION_FOURNISSEUR`, défaut `yodi`) ; variables : `YODI_API_KEY`, `NAIJA_ASR_KEY`,
  `FON_ASR_URL` (+ `FON_ASR_KEY`, `FON_ASR_MODELE`). Pas encore branché dans l'application : on choisit d'abord avec le banc d'essai.
- `corpus/` : 30 phrases françaises (`attendus.csv` = réponses attendues, **à ne pas montrer au traducteur** ; `a_traduire.csv` = à remplir)
  et `FICHE_TRADUCTEUR.md` (consignes de traduction et d'enregistrement).
- `agriprix/evaluation.py` : note le produit, la quantité, le lieu et les prix ; compte à part les valeurs **inventées**.
- `notebooks/comparaison_langues.ipynb` : essais sur Colab (Yodi, NLLB, kanbior pour le fon, Naija Speech pour le yoruba).

Non vérifié (aucun accès réseau ni aux clés pendant le développement) : les appels réels à Yodi, Naija Speech, NLLB et kanbior. La forme de la réponse de Yodi
est gérée sous deux formes car sa documentation est ambiguë. Licences : NLLB, MMS-TTS et Naija Speech sont non commerciaux.

## Deux archives à chaque livraison

`python scripts/livrer.py v15 [dossier]` fabrique :
- `dagbe-principal-<v>.zip` : le projet tel quel (dépôt Vercel indépendant) ;
- `dagbe-equipe-<v>.zip` : le même code rangé pour le Quality Guard du dépôt de l'équipe : `src/agriprix/`, `src/app.py`,
  `tests/`, `requirements.txt` à la racine de la session, `docs/dagbe.md` (ce README). Il ne contient ni `scripts/`, ni `vercel.json`, ni `.github/`.

Les archives n'ont pas de dossier racine : on les extrait **dans** le dossier voulu (`unzip -o archive.zip -d 01-agriculture`).
Elles ne contiennent jamais `.env` ni la vraie base `data/prices.db`.

Disposition équipe : lancer le serveur avec `uvicorn app:app --app-dir src`, les tests avec `PYTHONPATH=src pytest`.
Avant de pousser : `black . && isort --profile black .` dans la session, puis `python .github/quality_guard/qg.py 01-agriculture`.

## Langues locales dans l'application (fon, yoruba)

Désactivées par défaut. `LANGUES_LOCALES=1` les active : `/api/health` renvoie `langues`, et le sélecteur apparaît dans Réglages.
- Texte écrit : Gemini lit la phrase telle quelle ; `agriprix/lexique.py` (fichier `lexique_local.csv`) fixe le produit et le lieu par correspondance exacte et l'emporte sur le LLM.
- Confirmation obligatoire (photo du produit + chiffres compris, Oui/Non) avant tout calcul.
- Voix : fon via `FON_ASR_URL`, yoruba via `NAIJA_ASR_KEY` ; sinon Dagbé dit qu'il ne comprend pas encore et propose d'écrire.
- Les mots du lexique sont « a_valider » tant qu'un locuteur ne les a pas relus ; les réponses restent en français.

## Voix fon (serveur séparé)

La reconnaissance vocale fon (`dyeto/kanbior-fon-asr-v1`, Whisper-small) ne tourne pas sur Vercel. `serveur_asr/app.py` l'expose avec la même API que `FON_ASR_URL` attend ; pour une démo, `notebooks/serveur_asr_colab.ipynb` (ou `_kaggle`) le lance sur un GPU gratuit avec une adresse temporaire. Test sur 60 phrases du jeu J'aime ma langue : erreur au caractère médiane ≈ 5 %, mots de produit retrouvés ≈ 90 % (le modèle a peut-être vu ce jeu à l'entraînement : à confirmer sur de vrais vocaux de terrain).
Mots ambigus du lexique : « sú » (payer) et « sǔ » (chou) ne diffèrent que par le ton, donc `sǔ` est en `ton_exact` ; `blé` est en `ambigu` (« blé blé » = vite).

## Réponses en fon : une seule langue, une seule voix
Une réponse parlée est soit **entièrement en fon**, soit **entièrement en français**. Les nombres viennent de `agriprix/nombres_fon.csv` (`n,fon,statut` ; seules les lignes `valide` servent) et les noms de lieux du lexique (`lieu`), sinon le nom tel quel. Tant qu'un nombre manque, la phrase concernée est dite en français, sans mélange. `NOMBRES_FRANCAIS=1` rétablit l'ancien mode (nombres et lieux en français au milieu d'une phrase fon). `REPONSES_IA=0` n'utilise que les phrases relues par un locuteur.

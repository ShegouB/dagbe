# Dagbé — Pipelines des données et des modèles

Document pour l'équipe. Il décrit d'où viennent les chiffres, comment ils sont traités, et quels modèles, clés et hébergements font tourner la voix.
Les valeurs entre parenthèses sont celles du code ; les points marqués **à confirmer** n'ont pas été vérifiés.

Principe : **les modèles comprennent et parlent, ils ne calculent jamais.** Tous les prix et toutes les marges viennent des données et d'un calcul déterministe.

## 1. Pipeline des données

### Sources
| Source | Ce qu'elle apporte | Fréquence réelle |
|---|---|---|
| **WFP via HDX HAPI** (`hapi.humdata.org`, jeu « food prices market monitor », pays BEN) | prix de marché par produit, zone, marché, date, avec coordonnées | selon la publication du PAM ; le relevé le plus récent date du 14 novembre 2026 (au 5 décembre), donc **pas quotidien** |
| **INStaD** (DCNSE/INStaD), relevé hebdomadaire de prix de détail en 6 villes (Cotonou, Porto-Novo, Parakou, Natitingou, Bohicon, Lokossa) | prix moyen au kilo de 10 produits (maïs, riz, sorgho, mil, gari, haricot blanc, igname, tomate, piment frais, oignon), publié environ 2 jours après la fin de la semaine | **hebdomadaire** : fichier Word à charger par un membre (voir plus bas) |
| **Contributions des utilisateurs** (formulaire « donner un prix », base Neon) | prix récents donnés par des producteurs | en continu, mais soumises à contrôle (voir plus bas) |
| **Lexique local** (`agriprix/lexique_local.csv`) | noms de produits et de lieux en fon / yoruba | manuel, à faire valider par un locuteur |

Aucune source de prix **mise à jour chaque jour** n'existe publiquement pour le Bénin ; INStaD (hebdomadaire) est la plus fraîche. C'est le principal point ouvert (voir section 3).

### Traitement (`agriprix/hdx.py`, `sync.py`)
1. Téléchargement par pages de 5 000 lignes (jusqu'à 200 pages), avec 3 essais en cas de panne réseau ou de limite d'appels. Il faut un identifiant d'application gratuit : `HDX_EMAIL` (ou `HDX_APP_IDENTIFIER`).
2. Tri : on ne garde que les prix **au kilogramme**, strictement positifs, avec produit, zone et date renseignés, sur les **15 derniers mois** par rapport au relevé le plus récent.
3. Contrôles avant d'écraser la copie en base : au moins 200 prix exploitables (`HDX_MIN_LIGNES`) ; refus si le nombre de prix tombe sous la moitié de la copie précédente ; refus si le relevé le plus récent est plus ancien que celui déjà en base. Un refus est noté (`synchro.message`) et l'ancienne copie reste en service.
4. Écriture dans la table `prix_hdx` de la base **Neon** (Postgres), avec un numéro de version.

### Relevés INStaD (`agriprix/instad.py`)
**Méthode simple (sans rien exécuter en local)** : déposer le fichier Word de la semaine dans `data/instad/` et faire `git push`. La synchronisation lit tous les `.docx` de ce dossier ; elle tourne chaque jour à 4 h, ou tout de suite si on appelle `/api/cron/hdx`. Un fichier illisible est ignoré et signalé dans le résultat de la synchronisation. Un fichier du dossier prime sur la base Neon pour la même semaine.

**Méthode par commande** (si besoin) :
1. Télécharger le fichier Word « Maquette de publications hebdo » de la semaine sur le site de l'INStaD.
2. `python -m agriprix.instad releve.docx` : lit et affiche (rien n'est écrit). Un fichier qui n'a pas la forme attendue est **refusé**.
3. `python -m agriprix.instad releve.docx --neon --synchroniser` : enregistre dans la table `prix_instad` (cumul ; relire une semaine remplace ses lignes) puis republie la copie des prix. La synchronisation quotidienne ajoute ensuite ces lignes à celles de HDX.
4. Seuls les produits listés dans `PRODUITS` et vendus **au kilo** sont gardés (pas d'huile au litre, gaz, ciment…). La date retenue est la **fin de la semaine** ; la source affichée est « INStaD ».
5. Correspondances à valider avec un connaisseur des marchés : riz « grains longs » rangé sous « Rice (imported) », sorgho sous « Sorghum (red) ». Certaines valeurs ne bougent pas d'une semaine à l'autre (riz, sorgho) : relevé probablement reconduit.

### Mise à jour et repli
- Une **tâche planifiée Vercel** appelle `/api/cron/hdx` chaque jour à 4 h (protégée par `CRON_SECRET`).
- À l'usage, chaque instance de l'application regarde toutes les 5 minutes si Neon a une version plus récente ; si oui, elle la copie dans un fichier SQLite temporaire et s'en sert.
- Si Neon ou HDX tombe, l'application retombe sur la copie **embarquée** `data/prices.db` : jamais d'erreur visible pour l'utilisateur.
- `/api/health` montre la source utilisée (`prix_hdx.source`), la date du relevé le plus récent (`date_max`) et le dernier essai de synchronisation.
- Commande manuelle : `python -m agriprix.sync --fichier data/prices.db`.

### Du prix à la réponse (`agriprix/core.py`)
- Un prix de référence par produit et par zone : le plus récent, mais pas plus vieux que **90 jours** par rapport au plus récent du produit.
- Les contributions comptent **14 jours** ; il en faut au moins **3** cohérentes pour qu'un prix collecté fasse référence (**5 appareils** différents pour un produit ou un marché sans relevé HDX) ; collecte et HDX « concordent » à ±25 %.
- Limites contre les abus : 10 contributions par appareil et 30 par adresse réseau et par jour ; le numéro de téléphone n'est jamais gardé, seulement une empreinte.
- Verdict : ±10 % autour du prix de référence (vert / orange / rouge).
- Transport : distance à vol d'oiseau × 1,3, plafonnée à 150 km, coût de **0,15 FCFA par kilo et par km**. **Hypothèse à valider avec le terrain.**

## 2. Pipeline des modèles

Chemin d'un message vocal :
`voix → reconnaissance → extraction → rapprochement produit / lieu → calcul → réponse écrite → voix`

| Étape | Modèle ou outil | Clé / variable | Où ça tourne | Remarques |
|---|---|---|---|---|
| Reconnaissance, **français** | Whisper large-v3 | `GROQ_API_KEY` | Groq (API) | palier gratuit, limites de débit **à confirmer** |
| Extraction (produit, lieu, quantité, prix) | Gemini (flash-lite) | `GEMINI_API_KEY`, `GEMINI_MODEL` | API Google | sortie JSON ; les règles locales complètent ; palier gratuit, quotas **à confirmer** |
| Reconnaissance, **fon** | `kanbior-fon-asr-v1` (Whisper-small, CC-BY-SA-4.0) | `FON_ASR_URL`, `FON_ASR_KEY` (= `ASR_JETON` du serveur) | **serveur séparé** : GPU Kaggle ou Colab + tunnel ngrok à adresse fixe | CER moyen ≈ 8 % sur 60 phrases ; ~1 Go en mémoire ; premier appel lent |
| Voix de réponse, **français** | Gemini TTS | `GEMINI_API_KEY`, `TTS_MODELS`, `TTS_VOICE` | API Google | repli : voix du navigateur |
| Voix de réponse, **fon** | MMS-TTS fon (Meta, **CC-BY-NC**) | `FON_TTS_URL` (sinon même serveur que la reconnaissance) | même serveur séparé | **usage non commercial** ; qualité non validée par un locuteur |
| Rapprochement produit / lieu fon | lexique + recherche approchée | aucune | dans l'application | confirmation avec photo avant tout calcul |
| Phrases de réponse en fon | modèles de phrases (`reponses_locales.csv`) et nombres (`nombres_fon.csv`) | `REPONSES_IA=0` pour ne garder que le validé | dans l'application | écrits par IA, **à faire valider par un locuteur** ; si un mot manque, réponse entière en français |
| Yoruba | traduction (Yodi) et reconnaissance (Naija Speech) | `YODI_URL`, `NAIJA_ASR_URL`, `NAIJA_ASR_KEY` | services externes | mis de côté pour l'instant ; Naija Speech non commercial |
| WhatsApp (vrais messages) | whatsapp-web.js | `RELAIS_JETON`, `DAGBE_URL` | machine allumée (hors Vercel) | non officiel, risque de bannissement ; voir `relais_whatsapp/` |

### Hébergement
| Élément | Hébergé sur | Variables à définir | Statut |
|---|---|---|---|
| Application (API + interface) | Vercel | `GROQ_API_KEY`, `GEMINI_API_KEY`, `HDX_EMAIL`, `DATABASE_URL`, `CRON_SECRET`, `LANGUES_LOCALES=1`, `FON_ASR_URL`, `FON_ASR_KEY` | en ligne |
| Base de données (contributions, copie HDX, état des conversations) | Neon | `DATABASE_URL` | en ligne |
| Serveur de voix fon | Kaggle / Colab (provisoire) | `ASR_JETON`, `NGROK_AUTHTOKEN`, `NGROK_DOMAINE` (secrets du notebook) | à relancer à la main à chaque session ; **demande d'hébergement permanent en cours** |
| Relais WhatsApp | une machine de l'équipe (provisoire) | `.env` du dossier `relais_whatsapp/` | à tester avec un vrai numéro |

Besoin estimé pour un hébergement permanent du serveur de voix (estimation, pas une mesure) : 1 serveur Linux allumé en continu, 4 vCPU, 8 Go de RAM, 20 Go de disque, HTTPS et jeton.

Aucune clé n'est dans le dépôt : tout passe par `.env` (local) ou les variables de Vercel. Les clés qui ont déjà circulé dans des captures ou des messages doivent être régénérées.

## 3. Points ouverts
1. **Source de prix mise à jour chaque jour** : n'existe pas publiquement ; INStaD hebdomadaire est branché (chargement manuel). À obtenir : un accès régulier (courriel ou API) auprès de l'INStaD / SIM-Agricole.
2. **Valider avec un locuteur fon** : lexique, phrases de réponse, nombres, et le rendu de la voix.
3. **Serveur de voix fon permanent** (voir demande d'hébergement), pour ne plus dépendre de Kaggle.
4. **Hypothèse de transport** (0,15 FCFA/kg/km) et seuil du verdict (±10 %) à confronter au terrain.
5. **Licences** : MMS-TTS et Naija Speech sont non commerciaux ; kanbior et le jeu J'aime ma langue sont en CC-BY-SA-4.0 (attribution à garder).
6. **Quotas des paliers gratuits** (Groq, Gemini) à vérifier avant une démo à plusieurs personnes.

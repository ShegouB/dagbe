# Relais WhatsApp de Dagbé

Fait arriver de **vrais messages WhatsApp** (texte et vocaux) à Dagbé, et renvoie la réponse écrite et une note vocale.
Utilise [whatsapp-web.js](https://wwebjs.dev) : bibliothèque **non officielle** qui pilote WhatsApp Web dans un Chrome.
Adaptée à la démo et au prototype ; pour une vraie mise en service, passer à l'API Cloud officielle de Meta
(le moteur de Dagbé ne change pas : seul ce relais est remplacé).

## Avant de commencer
- Un **numéro dédié** à Dagbé (jamais le numéro personnel d'un membre) : l'usage non officiel peut faire bannir le compte.
- Une machine qui reste allumée (Node 18 ou plus, ffmpeg, 1 Go de RAM libre pour Chrome). Ce relais **ne tourne pas sur Vercel**.
- Sur Dagbé (Vercel) : variable `RELAIS_JETON` = une longue chaîne aléatoire, puis redéployer.

## Lancer
```bash
cd relais_whatsapp
npm install
cp .env.example .env          # y mettre DAGBE_URL et le même RELAIS_JETON (le fichier .env est lu tout seul)
npm start
```
Au premier lancement, un **code QR** s'affiche : sur le téléphone du numéro Dagbé, WhatsApp > Appareils connectés > Connecter un appareil. La session est gardée dans `.session/` : pas de QR aux lancements suivants.

**Erreur « Could not find expected browser (chrome) »** : npm bloque parfois le téléchargement de Chromium. Deux solutions : (1) utiliser un Chrome déjà installé : `which google-chrome chromium chromium-browser`, puis `CHROME_PATH=<ce chemin>` dans `.env` ; (2) `npm install-scripts approve puppeteer` puis `npm rebuild puppeteer`.
Sous Linux, si Chrome ne démarre pas : `sudo apt install -y chromium ffmpeg` puis `export PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium`.
Pour qu'il redémarre seul : `npm i -g pm2 && pm2 start index.js --name dagbe-relais`.

## Utilisation
- Écrire ou envoyer un vocal au numéro Dagbé. La personne qui envoie un vocal reçoit aussi une **note vocale** (`REPONSE_VOCALE=toujours` pour l'avoir toujours).
- Écrire **fon** : les réponses passent en fon (texte et voix). Écrire **français** pour revenir. Le choix est gardé par correspondant (`langues.json`).
- `NUMEROS_AUTORISES` : liste blanche pour la démo (sinon tout le monde peut écrire au numéro).
- La voix fon demande le serveur de voix (`FON_ASR_URL`) et `LANGUES_LOCALES=1` sur Dagbé.

## Points à tester en premier
1. Un message écrit en français (le plus simple).
2. Un vocal en français, puis en fon (le premier appel fon est lent : chargement du modèle).
3. La note vocale reçue sur le téléphone : si elle apparaît comme un fichier audio et non comme un vocal, ou n'est pas envoyée, le texte reste envoyé (journal : « Voix indisponible »). Des problèmes d'envoi audio sont signalés dans la bibliothèque.
4. Le relais se déconnecte si WhatsApp Web change : il s'arrête, un superviseur (pm2) le relance ; mettre à jour `whatsapp-web.js` (`npm update`).

Vie privée : Dagbé ne garde jamais le numéro, seulement une empreinte (voir `agriprix/canal.py`).

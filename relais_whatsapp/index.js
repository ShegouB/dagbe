'use strict';
/*
 * Relais WhatsApp de Dagbé (whatsapp-web.js).
 * Reçoit les vrais messages d'un numéro WhatsApp dédié, les envoie à Dagbé (POST /api/relais),
 * puis renvoie la réponse écrite et, si la personne a parlé, une note vocale.
 * Bibliothèque non officielle : pour la démo et le prototype. Voir README.md.
 */
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const { Client, LocalAuth, MessageMedia } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');

// Lit le fichier .env placé à côté de ce script (sans dépendance) ; une variable déjà définie dans le terminal est conservée.
try {
  for (const ligne of fs.readFileSync(path.join(__dirname, '.env'), 'utf8').split(/\r?\n/)) {
    const m = ligne.match(/^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
    if (!m || ligne.trim().startsWith('#')) continue;
    if (process.env[m[1]] === undefined) process.env[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2');
  }
} catch (_) { /* pas de .env : on utilise les variables du terminal */ }

const DAGBE_URL = (process.env.DAGBE_URL || 'https://dagbe.vercel.app').replace(/\/$/, '');
const JETON = process.env.RELAIS_JETON || '';
const LANGUE_DEFAUT = process.env.LANGUE_DEFAUT || 'fr';
const TOUJOURS_VOIX = process.env.REPONSE_VOCALE === 'toujours'; // sinon : voix seulement si la personne a envoyé un vocal
const AUTORISES = (process.env.NUMEROS_AUTORISES || '').split(',').map((s) => s.replace(/\D/g, '')).filter(Boolean);
const DELAI_MS = 90000; // le premier appel du serveur de voix fon peut être lent (chargement du modèle)
const FICHIER_LANGUES = path.join(__dirname, 'langues.json'); // langue choisie par correspondant

if (!JETON) {
  console.error('RELAIS_JETON manquant (le même que sur Dagbé). Voir README.md.');
  process.exit(1);
}

let langues = {};
try { langues = JSON.parse(fs.readFileSync(FICHIER_LANGUES, 'utf8')); } catch (_) { /* premier lancement */ }
const sauverLangues = () => fs.writeFile(FICHIER_LANGUES, JSON.stringify(langues), () => {});

const norm = (t) => (t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').trim();

function choixLangue(texte) {
  const n = norm(texte);
  if (['fon', 'langue fon', 'fongbe'].includes(n)) return 'fon';
  if (['francais', 'langue francais', 'french'].includes(n)) return 'fr';
  return null;
}

function wavVersOgg(wav) {
  // WhatsApp attend une note vocale en Ogg/Opus
  return new Promise((resolve, reject) => {
    const ff = spawn('ffmpeg', ['-v', 'error', '-i', 'pipe:0', '-c:a', 'libopus', '-b:a', '32k', '-ar', '24000', '-ac', '1', '-f', 'ogg', 'pipe:1']);
    const morceaux = [];
    ff.stdout.on('data', (d) => morceaux.push(d));
    ff.on('error', reject);
    ff.on('close', (code) => (code === 0 ? resolve(Buffer.concat(morceaux)) : reject(new Error('ffmpeg code ' + code))));
    ff.stdin.on('error', () => {});
    ff.stdin.end(wav);
  });
}

async function appelerDagbe(msg, langue) {
  const form = new FormData();
  form.append('session', msg.from);
  form.append('langue', langue);
  let parle = false;
  if (msg.hasMedia && (msg.type === 'ptt' || msg.type === 'audio')) {
    const media = await msg.downloadMedia();
    if (media && media.data) {
      form.append('audio', new Blob([Buffer.from(media.data, 'base64')], { type: 'audio/ogg' }), 'audio.ogg');
      parle = true;
    }
  }
  if (!parle) form.append('text', msg.body || '');
  const res = await fetch(`${DAGBE_URL}/api/relais`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${JETON}` },
    body: form,
    signal: AbortSignal.timeout(DELAI_MS),
  });
  if (!res.ok) throw new Error(`Dagbé a répondu ${res.status}`);
  return { reponse: await res.json(), parle };
}

async function voix(texte, langueReponse) {
  const form = new FormData();
  form.append('text', texte);
  form.append('langue', langueReponse || 'fr');
  const res = await fetch(`${DAGBE_URL}/api/tts`, { method: 'POST', body: form, signal: AbortSignal.timeout(DELAI_MS) });
  if (!res.ok) return null; // pas de voix disponible : le texte suffit
  return wavVersOgg(Buffer.from(await res.arrayBuffer()));
}

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: path.join(__dirname, '.session') }),
  puppeteer: { headless: true, executablePath: process.env.CHROME_PATH || process.env.PUPPETEER_EXECUTABLE_PATH || undefined, args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'] },
});

client.on('qr', (qr) => {
  console.log('Scannez ce code avec le téléphone du numéro Dagbé (WhatsApp > Appareils connectés > Connecter un appareil) :');
  qrcode.generate(qr, { small: true });
});
client.on('authenticated', () => console.log('Session WhatsApp enregistrée.'));
client.on('auth_failure', (m) => console.error('Échec de connexion WhatsApp :', m));
client.on('ready', () => console.log('Dagbé est connecté à WhatsApp. En attente de messages.'));
client.on('disconnected', (raison) => { console.error('Déconnecté :', raison); process.exit(1); }); // un superviseur (pm2, systemd) relance

client.on('message', async (msg) => {
  try {
    if (msg.fromMe || msg.isStatus || msg.from.endsWith('@g.us') || msg.from === 'status@broadcast') return;
    if (AUTORISES.length && !AUTORISES.includes(msg.from.replace(/\D/g, ''))) return; // liste blanche de démo
    if (!['chat', 'ptt', 'audio'].includes(msg.type)) return;

    const choix = msg.type === 'chat' ? choixLangue(msg.body) : null;
    if (choix) {
      langues[msg.from] = choix;
      sauverLangues();
      await client.sendMessage(msg.from, choix === 'fon'
        ? 'Langue : fon. Envoyez votre demande (vocal ou écrit). Pour revenir au français, écrivez *français*.'
        : 'Langue : français. Pour parler en fon, écrivez *fon*.');
      return;
    }

    const chat = await msg.getChat();
    chat.sendStateTyping().catch(() => {});
    const langue = langues[msg.from] || LANGUE_DEFAUT;
    const { reponse, parle } = await appelerDagbe(msg, langue);
    await client.sendMessage(msg.from, reponse.texte || 'Je n’ai pas pu répondre. Réessayez dans un instant.');

    if ((parle || TOUJOURS_VOIX) && reponse.vocal) {
      try {
        const ogg = await voix(reponse.vocal, reponse.langue_reponse);
        if (ogg) {
          const media = new MessageMedia('audio/ogg; codecs=opus', ogg.toString('base64'), 'dagbe.ogg');
          await client.sendMessage(msg.from, media, { sendAudioAsVoice: true });
        }
      } catch (e) {
        console.error('Voix indisponible, texte seul :', e.message);
      }
    }
  } catch (e) {
    console.error('Erreur :', e.message);
    try { await client.sendMessage(msg.from, 'Dagbé a un souci technique. Réessayez dans un instant.'); } catch (_) { /* rien */ }
  } finally {
    chat_fini(msg);
  }
});

function chat_fini(msg) { msg.getChat().then((c) => c.clearState()).catch(() => {}); }

client.initialize();

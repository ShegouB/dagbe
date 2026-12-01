# Fiche pour la personne qui traduit et enregistre

**But.** Mesurer si les outils de reconnaissance et de traduction du fon et du yoruba comprennent bien ce que dit un producteur : le **produit**, la **quantité**, le **prix** et le **lieu**. Ce n'est pas un examen de langue : on teste les machines, pas vous.

**Ce qu'on vous demande** : 30 phrases, à traduire puis à dire à voix haute. Comptez 1 à 2 heures par langue.

## 1. Traduire (fichier `a_traduire.csv`)

Ouvrez le fichier dans Excel ou Google Sheets (encodage UTF-8). Remplissez, pour chaque ligne :

| Colonne | Quoi mettre |
|---|---|
| `traduction_fon` | La phrase en fon, comme un producteur la dirait (pas mot à mot). |
| `traduction_yoruba` | La phrase en yoruba. Laissez vide si vous ne parlez pas yoruba : une autre personne fera cette colonne. |
| `locuteur` | Votre prénom ou un code (ex. « A », « B »), et la langue entre parenthèses. |
| `remarques` | Ce qui peut gêner : mot français gardé, variante locale, phrase impossible à dire naturellement. |

**Règles**
1. **Écrivez comme on parle.** Une phrase naturelle vaut mieux qu'une phrase « correcte » que personne ne dirait.
2. **Les nombres et les mots courants** (kilo, franc, tonne, noms de villes) : gardez la forme que vous diriez vraiment dans la vie. Si on dit « 250 » en français au marché, écrivez-le ainsi. Si on le dit en fon ou en yoruba, écrivez-le en toutes lettres.
3. **Les noms de produits** : utilisez le mot que les vendeurs emploient (par exemple le nom local du maïs, du gari, du niébé). Si le mot local diffère d'une région à l'autre, notez la région dans `remarques`.
4. **Ne changez pas le sens** : gardez les mêmes chiffres, le même produit et le même lieu que dans la phrase française.
5. **Les tons** : si vous écrivez les tons (accents), faites-le de la même façon partout. Sinon, ne les écrivez pas, mais dites la phrase avec les tons à l'enregistrement.

## 2. Enregistrer la voix

- Un téléphone suffit. Un endroit calme, le micro à 20 cm de la bouche.
- Parlez **à vitesse normale**, comme à un acheteur. Une phrase par enregistrement, 5 à 15 secondes.
- Nommez les fichiers `P01_fon.wav`, `P02_fon.wav`, … et `P01_yoruba.wav`, … (format WAV, MP3 ou M4A acceptés).
- Si vous vous trompez, refaites l'enregistrement en entier.
- Si possible, faites enregistrer les mêmes phrases par **une deuxième personne** d'une autre région : les accents changent beaucoup les résultats. Ajoutez le code du locuteur : `P01_fon_B.wav`.

## 3. Accord pour la voix

Une voix est une donnée personnelle. Avant d'enregistrer, la personne qui parle doit savoir que son enregistrement servira **uniquement à tester Dagbé** et accepter. Ne partagez pas ces fichiers en dehors de l'équipe.

## 4. À rendre

- `a_traduire.csv` rempli.
- Le dossier des enregistrements (zip).
- Une phrase par langue qui décrit le parler : par exemple « fongbé de Cotonou », « yoruba de Kétou ».

**À ne pas faire :** ne regardez pas le fichier `attendus.csv`. Il contient les réponses attendues du test, il ne vous sert pas pour traduire.

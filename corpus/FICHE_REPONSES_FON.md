# Fiche : phrases de réponse de Dagbé à traduire en fon

Dagbé répondra en fon avec ces phrases. Elles sont lues à voix haute par une voix de synthèse, puis relues par un locuteur : **écrivez-les comme on les dit, avec les tons**, dans l'orthographe usuelle du fon.

Fichier : `reponses_locales.csv` (colonnes `id`, `fr`, `fon`, `yo`, `statut`). Remplir **seulement la colonne `fon`** (la colonne `yo`, pour le yoruba, sera remplie plus tard).

## Les trous `{...}`
Les mots entre accolades sont remplacés par le programme. **Recopiez-les tels quels, à l'endroit où ils vont dans votre phrase** :
- `{qte}` quantité, `{prix}`, `{offre}`, `{cout}`, `{marge}`, `{perte}`, `{gain}` : des nombres ;
- `{produit}`, `{lieu}`, `{marche}` : noms de produit et de marché ;
- `{ecart}` : un pourcentage (« douze virgule cinq ») ; `{km}` : distance ; `{n}` : nombre de personnes ; `{date}` : mois et année ; `{type}` : « prix de détail » / « prix de gros » ; `{cible}` : « votre offre » / « la vente sur place ».

## Trois points à confirmer avec le traducteur
1. **Les nombres.** Pour l'instant Dagbé dit les prix et les quantités **en français** au milieu de la phrase fon (« cent cinquante francs »), car c'est ainsi que les prix se disent souvent sur les marchés. Est-ce naturel pour vous ? Sinon, il faudra nous donner les nombres en fon.
2. **Les mots simples** à la fin du fichier : `t_detail`, `t_gros`, `t_prix` (type de prix), `cible_offre`, `cible_place`, et les 12 mois `mois_1` à `mois_12`.
3. **« Francs »** (monnaie) : quel mot utilise-t-on en fon ? Le laisser en « francs » convient aussi.

## Ce qu'il ne faut pas faire
- Ne pas traduire mot à mot si la phrase n'est pas naturelle : une phrase courte et claire vaut mieux.
- Ne pas supprimer ni changer le nom d'un `{trou}` : chaque trou de la phrase française doit rester dans la phrase fon.
- Ne rien remplir au hasard : une case vide est sans risque (Dagbé répond alors en français), une phrase fausse ne l'est pas.

Quand une phrase est relue par un second locuteur, passer sa case `statut` à `valide`.

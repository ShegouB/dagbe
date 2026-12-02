# Fiche : les nombres en fon pour Dagbé

Dagbé doit dire à voix haute des prix, des quantités et des gains (de 0 jusqu'à plusieurs millions de francs). Pour que la voix fon dise ces nombres sans passer par le français, il nous faut **la façon naturelle de les dire en fon**.

Fichier : `nombres_a_traduire.csv`. Remplir la colonne **`fon`**, avec les tons, **tels qu'on les dit au marché**.

## Pourquoi cette liste
Je ne connais pas les règles de formation des nombres en fon (comment on combine, quand on ajoute, quand on multiplie, quels mots de liaison). Plutôt que de deviner, la liste couvre :
- tous les nombres de 0 à 20 ;
- les dizaines (30, 40… 90), puis des nombres composés (21, 22, 25, 29, 31, 99, 101, 110, 199, 201, 999, 1001) qui montrent **comment on assemble** ;
- les centaines, les milliers, les années (2025, 2026) et le million ;
- trois mots à part : « virgule », « pour cent » et « franc ».

Avec ces exemples, le programme déduit les règles puis les **vérifie sur chaque ligne** : s'il se trompe sur un nombre, on le voit tout de suite.

## Conseils
- Écrire comme on parle, pas comme dans un livre d'école. Si on dit couramment le nombre en français pour certains montants, le noter dans `remarque` (« au marché on dit plutôt en français »).
- Si deux façons existent (selon la région), mettre la plus courante et noter l'autre dans `remarque`.
- Écrire les mots de liaison (par ex. le « et ») exactement comme ils se disent.

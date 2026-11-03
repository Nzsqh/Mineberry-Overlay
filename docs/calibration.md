# 🧪 Calibration des messages de partie

MineBerry n'a pas de documentation de ses messages de chat. Pour que l'overlay reconnaisse les joueurs de ta partie, il faut connaître le texte **exact** de ces messages.

## Ce qu'il faut récupérer

1. Lance l'overlay (avec `capture_chat` à `true`, c'est le défaut).
2. Joue **une partie complète** de BedWars : salle d'attente, début, quelques kills, un final kill, un lit cassé, la fin.
3. Retourne au lobby et fais un `/stat` sur quelqu'un.
4. Ouvre `chat_capture.txt` dans le dossier de l'overlay.

## Ce qui nous intéresse

| Moment | Exemple de ce qu'on cherche |
|---|---|
| Un joueur arrive en salle d'attente | `Pseudo has joined (3/8)` |
| Un joueur part | `Pseudo has quit` |
| Début de partie | `The game has started` |
| Kill normal | `A was killed by B` |
| Mort dans le vide, chute… | `A fell into the void` |
| Final kill | `… FINAL KILL!` |
| Lit cassé | `Red Bed was destroyed by B` |
| Victoire / fin | `Victory!` |

## Partager

Ouvre une [issue](../../../issues/new) avec le titre **« Calibration »** et colle les lignes concernées.

> [!WARNING]
> Supprime les messages privés et tout ce que tu ne veux pas rendre public avant de partager le fichier.

## Tester une règle soi-même

1. Copie une ligne du fichier sur [regex101.com](https://regex101.com/) en choisissant la saveur **Python**.
2. Ajuste la regex jusqu'à ce qu'elle reconnaisse la ligne et remplisse les bons groupes (`player`, `victim`, `killer`…).
3. Ajoute-la dans `config.json` (voir [configuration.md](configuration.md#messages-du-serveur-patterns)).
4. Relis un ancien log pour vérifier : `python mineberry_overlay.py --log chemin/vers/latest.log --replay`

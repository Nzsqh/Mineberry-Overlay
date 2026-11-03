# ⚙️ Configuration

`config.json` est créé à côté du programme au premier lancement. Tu peux le modifier avec n'importe quel éditeur de texte, **overlay fermé** (il réécrit ses réglages en se fermant).

## Réglages généraux

| Clé | Par défaut | Rôle |
|---|---|---|
| `log_path` | `""` | Chemin du `latest.log`. Vide = détection automatique. |
| `username` | `""` | Ton pseudo. Vide = lu dans le log (`Setting user: …`). |
| `opacity` | `0.92` | Opacité de la fenêtre (0.3 à 1). |
| `window` | `{x, y, w, h}` | Position et taille, mémorisées à la fermeture. |
| `stale_days` | `7` | Au-delà de ce nombre de jours, un joueur revient dans la file de `/stat`. |
| `capture_chat` | `true` | Copie le chat dans `chat_capture.txt` (utile pour la calibration). |

## Couleurs

```json
"fkdr_colors": [
  [0.0, "#9aa0a6"],
  [0.5, "#e8eaed"],
  [1.0, "#fdd663"],
  [2.0, "#f6a04d"],
  [4.0, "#f28b82"],
  [8.0, "#c58af9"]
]
```

Chaque paire = `[seuil de FKDR, couleur]`. La dernière couleur dont le seuil est atteint gagne.

## Messages du serveur (`patterns`)

Les règles qui reconnaissent les messages du chat sont des [expressions régulières](https://regex101.com/) (Python). Elles ne sont **pas** écrites dans `config.json` par défaut : ajoute uniquement celles que tu veux remplacer, le reste garde les valeurs intégrées.

| Clé | Groupes nommés attendus | Exemple de message |
|---|---|---|
| `stat_header` | `player` | `Statistics BedWars - yoelMC` |
| `join` | `player`, optionnel `count`, `max` | `yoelMC has joined (3/8)!` |
| `quit` | `player` | `yoelMC has quit!` |
| `game_start` | — | `The game has started!` |
| `kill` | `victim`, optionnel `killer` | `A was killed by B.` |
| `final_marker` | — | `FINAL KILL!` (cherché dans la ligne du kill) |
| `bed` | `player` | `BED DESTRUCTION > Red Bed was destroyed by B!` |
| `game_end` | — | `Victory!` |
| `win` | — | message qui n'apparaît que si **tu** gagnes |

Exemple pour remplacer seulement la règle d'arrivée :

```json
{
  "patterns": {
    "join": ["^(?P<player>[A-Za-z0-9_]{2,16}) a rejoint la partie \\((?P<count>\\d+)/(?P<max>\\d+)\\)"]
  }
}
```

> [!TIP]
> Dans un fichier JSON, chaque `\` d'une regex s'écrit `\\`.

Les codes couleur Minecraft (`§a`, `§l`…) sont retirés avant l'analyse : pas besoin de les prévoir.

## Fichiers créés

| Fichier | Contenu |
|---|---|
| `stats.db` | Base SQLite des joueurs (stats, rangs au classement, date de mise à jour, nombre de rencontres) |
| `chat_capture.txt` | Chat horodaté, sans codes couleur |

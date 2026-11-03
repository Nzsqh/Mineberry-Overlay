# Changelog

## [0.1.0] - 2026-11-03

Première version.

### Ajouté
- Overlay transparent, toujours au-dessus, déplaçable, redimensionnable, mode compact, opacité réglable.
- Détection automatique du `latest.log` (Minecraft, TLauncher, Lunar Client, Badlion).
- Lecture des résultats de `/stat` (kills, deaths, finals, final deaths, games, wins, lits, temps de jeu, rangs).
- Base locale SQLite `stats.db`.
- Calcul du FKDR, WLR et KDR, avec code couleur.
- File de `/stat` à faire au lobby, avec copie dans le presse-papiers.
- Suivi de partie (kills, final kills, lits) et stats de session.
- Capture du chat dans `chat_capture.txt` pour la calibration.
- Règles de messages configurables dans `config.json`.
- Build automatique de l'`.exe` Windows via GitHub Actions.

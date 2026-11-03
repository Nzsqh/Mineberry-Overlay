# 🤝 Contribuer

Merci de vouloir aider !

## Signaler un bug

Ouvre une issue avec :
- ce que tu faisais,
- ce qui s'est passé et ce que tu attendais,
- ton launcher (vanilla, Lunar, Badlion, TLauncher…) et ta version de Windows,
- si possible, les lignes concernées de `chat_capture.txt` (sans messages privés).

## Proposer du code

1. Fork le dépôt et crée une branche : `git checkout -b ma-fonctionnalite`
2. Garde le programme en **un seul fichier** (`mineberry_overlay.py`) tant que c'est raisonnable : ça simplifie l'installation.
3. Vérifie que ça tourne : `python mineberry_overlay.py --log un_log_de_test.log --replay`
4. Ouvre une pull request en expliquant ce que ça change.

## Règle d'or

L'overlay **lit** le log et c'est tout. Pas d'injection dans le jeu, pas d'envoi automatique de commandes ou de messages : on ne veut faire bannir personne.

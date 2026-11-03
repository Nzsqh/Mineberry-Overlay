<div align="center">

# 🍒 MineBerry BedWars Overlay

**Les stats BedWars de tes adversaires, par-dessus ton jeu, sur [MineBerry](https://mineberry.org).**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/UI-PySide6-41CD52?logo=qt&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Licence](https://img.shields.io/badge/licence-MIT-c2185b)
![Statut](https://img.shields.io/badge/statut-bêta-f6a04d)

<img src="assets/apercu.png" alt="Aperçu de l'overlay" width="560">

</div>

---

## ✨ Pourquoi ?

Sur Hypixel, les overlays de stats sont partout grâce à l'API officielle.
**MineBerry n'a pas d'API publique**, et la commande `/stat` ne marche qu'au lobby.

Cet overlay contourne le problème proprement : il **lit uniquement ton fichier de log**, retient chaque joueur que tu croises et construit **ta propre base de stats**. Plus tu joues, plus elle est complète.

## 🚀 Fonctionnalités

| | |
|---|---|
| 🎯 **Tableau de partie** | Tous les joueurs de ta game, triés par niveau de menace |
| 📊 **Ratios calculés** | FKDR, WLR, KDR, finals, wins, games |
| 🌈 **Code couleur** | Du gris (débutant) au violet (tryhard), selon le FKDR |
| ⚔️ **Suivi en direct** | Kills, final kills et lits cassés pendant la partie, joueurs éliminés barrés |
| 🗂️ **Base locale** | Chaque `/stat` lu est sauvegardé dans `stats.db`, partageable entre potes |
| 📋 **File de `/stat`** | Un bouton copie la prochaine commande à taper au lobby |
| 📈 **Stats de session** | Tes kills, finals, FKDR, lits et victoires depuis le lancement |
| 🪟 **Overlay discret** | Transparent, toujours au-dessus, déplaçable, redimensionnable, mode compact |
| 🔍 **Détection auto du log** | Minecraft, TLauncher, Lunar Client, Badlion |

## 📦 Installation

### Option 1 : l'exécutable (le plus simple)

Télécharge `MineBerryOverlay.exe` dans l'onglet **[Releases](../../releases)** et lance-le. C'est tout.

### Option 2 : depuis le code

1. Installe [Python 3.10+](https://www.python.org/downloads/) en cochant **« Add python.exe to PATH »**.
2. Télécharge le projet (**Code → Download ZIP**) et dézippe-le.
3. Double-clique sur **`Lancer.bat`**.

<details>
<summary>En ligne de commande</summary>

```bash
git clone https://github.com/Nzsqh/mineberry-overlay.git
cd mineberry-overlay
pip install -r requirements.txt
python mineberry_overlay.py
```

Options : `--log CHEMIN` pour forcer un fichier log, `--replay` pour relire tout le log depuis le début (pratique pour tester).
</details>

## 🎮 Utilisation

> [!IMPORTANT]
> Mets Minecraft en **fenêtré** ou **plein écran fenêtré**. En plein écran exclusif, rien ne peut s'afficher par-dessus le jeu.

```
 En partie                          Au lobby
 ─────────                          ────────
 L'overlay note chaque joueur  ───►  « Copier /stat Pseudo »
 qui rejoint ou se fait tuer         T → Ctrl+V → Entrée
                                            │
 Partie suivante : stats        ◄───  Résultat lu dans le log
 affichées instantanément             et enregistré dans stats.db
```

| Contrôle | Action |
|---|---|
| Clic-glisser | Déplacer l'overlay |
| Coin bas-droite | Redimensionner |
| `–` / `+` | Mode compact |
| 📂 | Choisir le `latest.log` à la main |
| Curseur | Opacité |
| ● vert / rouge | Log trouvé / introuvable |

### Lire le tableau

- **Couleur du pseudo et du FKDR** : ![](https://img.shields.io/badge/<0.5-9aa0a6) ![](https://img.shields.io/badge/<1-e8eaed) ![](https://img.shields.io/badge/<2-fdd663) ![](https://img.shields.io/badge/<4-f6a04d) ![](https://img.shields.io/badge/<8-f28b82) ![](https://img.shields.io/badge/8+-c58af9)
- **`?`** : joueur pas encore dans ta base, fais-lui un `/stat` au lobby.
- **~~✝ Pseudo~~** : éliminé (final kill).
- **Partie** : kills `k`, finals `f` et lits 🛏 dans la game en cours.

## ⚙️ Configuration

Tout se règle dans `config.json`, créé au premier lancement. Détails dans **[docs/configuration.md](docs/configuration.md)**.

## 🧪 Statut et calibration

| Élément | État |
|---|---|
| Lecture de `/stat` | ✅ Calé sur le vrai format du serveur |
| Base de stats, overlay, session | ✅ Fonctionnel |
| Messages de partie (arrivées, kills, lits) | 🟡 Formats supposés, à confirmer |

Les messages de partie de MineBerry ne sont pas encore tous connus. L'overlay enregistre le chat dans `chat_capture.txt` pour pouvoir les calibrer : **[docs/calibration.md](docs/calibration.md)** explique comment aider.

## 🗺️ Feuille de route

- [ ] Calibrer les messages de partie sur de vrais logs
- [ ] Détection des équipes et des couleurs
- [ ] Fusion de bases `stats.db` entre amis
- [ ] Raccourci clavier global pour afficher / masquer
- [ ] Liste noire / liste blanche de joueurs avec notes
- [ ] Interface en anglais

## ❓ FAQ

<details>
<summary><b>Est-ce que je risque un ban ?</b></summary>

L'overlay **ne touche pas au jeu** : pas de mod, pas d'injection, pas de commande envoyée automatiquement. Il lit seulement un fichier texte que Minecraft écrit lui-même. Cela dit, chaque serveur a ses règles : en cas de doute, demande au staff sur le [Discord MineBerry](https://discord.gg/38BpaBT).
</details>

<details>
<summary><b>Pourquoi les stats ne s'affichent pas en salle d'attente ?</b></summary>

`/stat` ne fonctionne qu'au lobby. L'overlay affiche donc ce qu'il connaît déjà de chaque joueur. Pense à faire tes `/stat` entre deux games pour remplir ta base.
</details>

<details>
<summary><b>Le point est rouge / le log est introuvable</b></summary>

Clique sur 📂 et sélectionne le `latest.log` de ton launcher, dans le dossier `logs` de ton instance Minecraft. Le chemin est mémorisé.
</details>

<details>
<summary><b>Comment partager ma base avec des potes ?</b></summary>

Envoie-leur ton fichier `stats.db`. Une fusion automatique est prévue dans la feuille de route.
</details>

## 🤝 Contribuer

Les issues et pull requests sont les bienvenues. Le plus utile en ce moment : partager des extraits de `chat_capture.txt` pour la calibration (voir [docs/calibration.md](docs/calibration.md)). Les règles sont dans [CONTRIBUTING.md](CONTRIBUTING.md).

## 📄 Licence

[MIT](LICENSE). Projet de fan, **non affilié à MineBerry** ni à Mojang / Microsoft.

# TeamTask

Gestion de tâches et d'activités pour petites équipes, **sans serveur**. Les utilisateurs
partagent un simple dossier (partage réseau, lecteur synchronisé…) ; chaque instance garde un
cache SQLite local et échange de petits fichiers d'action JSON via ce dossier.

> Entièrement générique et configurable : champs, listes déroulantes, identifiants de tâches, modèles de configuration,
> import CSV, interface anglais/français (une langue de plus = un fichier JSON). English: [README.md](README.md).

## Lancer

```bash
pip install -r requirements.txt
python main.py            # démarrage normal
python main.py --demo     # données d'exemple fictives dans un dossier temporaire
```

Au premier lancement, ouvrir les paramètres (engrenage) et choisir le dossier de synchronisation partagé.
Sans choix, un dossier local du répertoire de données utilisateur est utilisé (mode mono-utilisateur).

## Langues

Anglais et français inclus (**Paramètres → Langue**). Ajouter une langue = un fichier JSON :
voir [docs/translations.md](docs/translations.md) (en anglais).

## Variables d'environnement

- `TEAMTASK_DATA_DIR` : dossier de données (cache local, paramètres locaux, dossier de synchro par défaut). Par défaut : **à côté de l'exécutable** (mode portable) ; depuis les sources : `data/` du dépôt. Repli sur le dossier de données de l'utilisateur si ce dossier est en lecture seule.
- `TEAMTASK_SYNC_DIR` : dossier de synchronisation partagé (prioritaire sur le réglage enregistré).
- `TEAMTASK_LANG` : langue de l'interface (prioritaire sur le réglage enregistré).
- `TEAMTASK_ADMIN=1` : donne toujours les droits d'administrateur (récupération). Normalement inutile : tant qu'aucun administrateur n'est listé dans la configuration, tout le monde peut configurer (voir `docs/configuration.md`, en anglais). Simple confort,
  **pas une sécurité** : la vraie protection est celle des droits sur le dossier partagé.
- `TEAMTASK_DEBUG=1` : outils de développement de la fenêtre.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
cd tests/js && npm install && npm test   # tests de bout en bout : vraie interface + vrai backend (optionnels, Node.js 18+)
```

## Construire l'exécutable

```bash
pip install pyinstaller
pyinstaller --onefile --noconsole --name TeamTask --icon icon.ico --add-data "gui;gui" --add-data "config;config" --add-data "locales;locales" --add-data "teamtask;teamtask" main.py
```

Produit `dist/TeamTask.exe` (un seul fichier, avec l'icône `icon.ico`). Le séparateur `;` de `--add-data` est celui de
Windows ; sous Linux et macOS, utiliser `:`. Il faut embarquer `gui/`, `locales/`, `config/` et le paquet `teamtask` :
en oublier un provoque l'erreur « fichier embarqué introuvable ». Pour voir les messages techniques, remplacer
`--noconsole` par `--console`. Équivalent décrit dans un fichier : `pyinstaller teamtask.spec`.

## Documentation et contribution

Documentation (en anglais) : [installation](docs/installation.md), [configuration](docs/configuration.md),
[modèles, import CSV et vues](docs/templates-import-views.md), [développement](docs/development.md),
[architecture](docs/architecture.md). Contribuer : [CONTRIBUTING.md](CONTRIBUTING.md) ·
[Code de conduite](CODE_OF_CONDUCT.md) · [SECURITY.md](SECURITY.md).

## Licence

Apache License 2.0 — voir [LICENSE](LICENSE) et [NOTICE](NOTICE).

# Méthode de travail

## La spec d'abord

1. Toute fonctionnalité a une spec dans `docs/spec/NNN-nom.md`, écrite **avant** le code.
2. Chaque critère d'acceptation a un identifiant (`SOC-01`, `LNK-03`, `DEY-02`…).
3. Chaque critère est couvert par au moins un test marqué `@pytest.mark.spec("LNK-03")`.
4. Une modification de comportement met à jour la spec **dans la même PR**.
5. Une décision structurante (technologie, découpage, protocole) donne lieu à un ADR dans `docs/adr/`.

Pour retrouver les tests d'un critère : `grep -rn 'spec("LNK-03")' tests`.

## Architecture

Ports et adaptateurs (voir [ADR 0002](docs/adr/0002-architecture-ports-adaptateurs.md)) :

- `domain/` : objets métier purs. Aucun import de framework ni d'I/O.
- `ports/` : interfaces `Protocol` (Source, Repository, Notifier, Actuator).
- `adapters/` : implémentations concrètes (TIC série, Deye, SQLite, web…).
- `core/` : configuration, bus d'événements, orchestration.

Règle de dépendance : `adapters` → `core` → `ports` → `domain`, jamais l'inverse.

## Conventions

- **Langue** : identifiants du code en anglais ; docstrings, specs, docs, messages et commits en français.
- **Typage** : `mypy --strict` obligatoire.
- **Dates** : toujours avec fuseau horaire (`datetime` *aware*).
- **Config** : tout ce qui dépend de l'installation (IP, numéros de série, ports série) va dans le YAML, jamais dans le code. Le fichier `energiezh.yaml` réel n'est pas versionné.
- **Tests** : unitaires sans réseau ni matériel. Le matériel est remplacé par des simulateurs ou des enregistrements (`tests/fixtures/`).
- **Pages web** : pour les mettre au point sans vraies données, `uv run scripts/demo_history.py` crée une base d'historique simulée (`data/demo.sqlite`, non versionnée) et indique la commande de lancement. Vérifier aussi l'affichage en mode sombre et à la largeur d'un téléphone (375 px).

## Branches et versions

- `main` est toujours déployable ; travail sur des branches + pull request (CI verte obligatoire).
- Versionnage [SemVer](https://semver.org/lang/fr/). La version est dans `pyproject.toml`.
- Release : mettre à jour `version` et `CHANGELOG.md`, puis `git tag vX.Y.Z && git push --tags`.

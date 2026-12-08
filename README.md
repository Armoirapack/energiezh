# energiezh

> *Energiezh* : « énergie » en breton.

Le cerveau de gestion énergétique de la maison. L'application tourne sur un Raspberry Pi. Elle collecte les données du compteur **Linky** (sortie TIC) et de l'onduleur solaire **Deye**, les stocke et les affiche. Elle vous prévient aussi quand c'est le bon moment pour consommer (surplus solaire, prévisions météo).

## État

**Version 0.1.0** : affichage en temps réel du Linky (via PiTInfo) et de l'onduleur Deye, en service sur Raspberry Pi. Prochaine étape : historique et statistiques. Voir la [feuille de route](docs/spec/000-vision.md#feuille-de-route).

## Démarrage rapide

Prérequis : [uv](https://docs.astral.sh/uv/getting-started/installation/). uv installe aussi Python 3.12 si besoin.

```sh
uv sync                       # installe les dépendances (environnement .venv)
uv run energiezh              # démarre sur http://127.0.0.1:8000
curl http://127.0.0.1:8000/health
```

Avec un fichier de configuration :

```sh
cp deploy/energiezh.example.yaml energiezh.yaml   # ignoré par git ; y mettre l'IP et le n° de série du Deye
uv run energiezh --config energiezh.yaml
```

Puis ouvrir http://127.0.0.1:8000 : la page se met à jour toute seule.

## Développement

| Commande | Rôle |
|---|---|
| `uv run pytest` | tests unitaires et d'intégration |
| `uv run pytest --cov` | tests avec couverture (seuil 80 %) |
| `uv run ruff check .` / `uv run ruff format .` | lint / formatage |
| `uv run mypy` | typage strict |
| `uv run pre-commit install` | active les vérifications automatiques à chaque commit |

Ces commandes sont identiques sous macOS, Windows et Linux.

## Documentation

- [Vision et feuille de route](docs/spec/000-vision.md)
- [Spécifications fonctionnelles](docs/spec/)
- [Décisions d'architecture (ADR)](docs/adr/)
- [Études](docs/etudes/) : [pilotage des volets Velux](docs/etudes/velux.md)
- [Déploiement sur Raspberry Pi](docs/deploiement-raspberry.md)
- [Méthode de travail et conventions](CONTRIBUTING.md)

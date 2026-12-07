# energiezh — consignes pour Claude

Lire [CONTRIBUTING.md](CONTRIBUTING.md) (méthode « spec d'abord », architecture, conventions) et [docs/spec/000-vision.md](docs/spec/000-vision.md) (feuille de route).

- Avant de coder une fonctionnalité, écrire ou mettre à jour sa spec dans `docs/spec/`. Chaque critère a un ID, couvert par un test `@pytest.mark.spec("ID")`.
- Vérifier avant tout commit : `uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest --cov`.
- Code en anglais, docs, specs et commits en français.
- Jamais de valeurs propres à l'installation (IP, numéros de série) dans le code ou les docs versionnées : elles vont dans `energiezh.yaml` (non versionné).

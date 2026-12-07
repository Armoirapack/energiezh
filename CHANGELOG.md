# Journal des modifications

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Socle du projet : structure ports et adaptateurs, configuration YAML validée, endpoint `/health`.
- Outillage : uv, ruff, mypy strict, pytest avec couverture, pre-commit.
- CI GitHub Actions (Linux, macOS, Windows) et construction de l'image Docker arm64.
- Workflow de release : image multi-architecture publiée sur GHCR et release GitHub.
- Specs 000 (vision) et 001 (temps réel Linky + Deye), ADR 0001 à 0004.

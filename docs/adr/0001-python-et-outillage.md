# 0001 — Python 3.12 et outillage

**Statut** : acceptée — 2026-12-07

## Contexte
L'application tourne sur un Raspberry Pi. Le développement se fait sur Mac, puis bientôt sur Windows. Elle doit dialoguer avec du matériel (port série, Modbus, plus tard MQTT et Zigbee).

## Décision
- **Python 3.12**, très bien supporté sur Raspberry Pi OS, avec un riche écosystème domotique (`pyserial`, `pysolarmanv5`, MQTT…).
- **uv** pour Python, les dépendances et le verrouillage (`uv.lock`) : un seul outil, identique sur les 3 OS.
- **ruff** (lint et formatage), **mypy --strict**, **pytest** avec couverture minimale de 80 %, **pre-commit**.
- **FastAPI** pour l'API et le WebSocket.

## Conséquences
- Aucun script shell nécessaire pour développer : tout passe par `uv run …`, qui fonctionne aussi sous Windows.
- Le typage strict demande un peu plus de rigueur, mais sécurise les évolutions.

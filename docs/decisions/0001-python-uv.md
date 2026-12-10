# 0001 — Python 3.12 et uv

**Statut** : adoptée (2026-12-10)

## Contexte

Le logiciel doit fonctionner à l'identique sous Windows et macOS, être
réinstallable rapidement sur une nouvelle machine, et reprendre des
traitements jusqu'ici écrits en Python.

## Décision

- Python 3.12, version fixée par `.python-version`.
- `uv` gère l'installation de Python, l'environnement virtuel et les
  dépendances ; `uv.lock` fige les versions exactes.
- Dépendances limitées au nécessaire (`httpx`, `selectolax`), le reste via la
  bibliothèque standard.

## Conséquences

- Installation complète en deux commandes (`uv sync`, `uv run audit initialiser`).
- Mêmes versions sur toutes les machines grâce au fichier de verrouillage.

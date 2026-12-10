"""Localisation de l'espace de travail privé (hors dépôt).

Ordre de résolution :
1. chemin passé explicitement (option --espace) ;
2. variable d'environnement AUDIT_ESPACE ;
3. ligne AUDIT_ESPACE=... du fichier .env à la racine du dépôt (fichier ignoré par Git).
"""

from __future__ import annotations

import os
from pathlib import Path

RACINE_DEPOT = Path(__file__).resolve().parents[2]
VARIABLE_ESPACE = "AUDIT_ESPACE"


class EspaceIntrouvable(Exception):
    """Aucun espace de travail n'a été indiqué."""


def lire_fichier_env(chemin: Path) -> dict[str, str]:
    """Lit un fichier .env simple (CLE=valeur, commentaires #)."""
    valeurs: dict[str, str] = {}
    if not chemin.is_file():
        return valeurs
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        valeurs[cle.strip()] = valeur.strip().strip('"').strip("'")
    return valeurs


def resoudre_espace(explicite: str | Path | None = None) -> Path:
    """Renvoie le chemin absolu de l'espace de travail."""
    if explicite:
        return Path(explicite).expanduser().resolve()
    if os.environ.get(VARIABLE_ESPACE):
        return Path(os.environ[VARIABLE_ESPACE]).expanduser().resolve()
    env = lire_fichier_env(RACINE_DEPOT / ".env")
    if env.get(VARIABLE_ESPACE):
        return Path(env[VARIABLE_ESPACE]).expanduser().resolve()
    raise EspaceIntrouvable(
        "Espace de travail non configuré : renseignez AUDIT_ESPACE dans le fichier .env "
        "à la racine du dépôt (voir .env.exemple) ou utilisez l'option --espace."
    )

"""Structure de l'espace de travail privé et écriture sans écrasement."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

SOUS_DOSSIERS = (
    "profils",          # profils de site (domaines, sélecteurs, exclusions)
    "references",       # relevés de suivi (problématiques, constats, transmissions)
    "confidentialite",  # motifs interdits à la publication
    "decisions",        # décisions propres au site audité
    "base",             # base SQLite locale
    "collectes",        # HTML brut, un dossier par collecte, jamais réécrit
    "imports",          # données reçues d'autres outils, en lecture seule
    "resultats",        # un nouveau dossier par exécution : <date>_<étape>
    "sauvegardes",      # archives datées de la base et des références
)

MOTIF_IDENTIFIANT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def chemin_base(espace: Path) -> Path:
    return espace / "base" / "audit.sqlite"


def initialiser_espace(espace: Path) -> list[Path]:
    """Crée les dossiers manquants. Ne supprime ni ne modifie rien d'existant."""
    crees = []
    for nom in SOUS_DOSSIERS:
        dossier = espace / nom
        if not dossier.exists():
            dossier.mkdir(parents=True)
            crees.append(dossier)
    return crees


def valider_identifiant(valeur: str, quoi: str = "identifiant") -> str:
    if not MOTIF_IDENTIFIANT.match(valeur):
        raise ValueError(
            f"{quoi} invalide : « {valeur} » (lettres, chiffres, point, tiret, souligné uniquement)"
        )
    return valeur


def nouveau_dossier_resultats(espace: Path, etape: str, aujourd_hui: dt.date | None = None) -> Path:
    """Crée resultats/<AAAA-MM-JJ>_<étape>/ ; ajoute _2, _3… si le dossier existe déjà.

    Un dossier de résultats existant n'est jamais réutilisé.
    """
    jour = (aujourd_hui or dt.date.today()).isoformat()
    nom_etape = re.sub(r"[^A-Za-z0-9_-]+", "-", etape).strip("-") or "etape"
    base = espace / "resultats" / f"{jour}_{nom_etape}"
    candidat, n = base, 2
    while candidat.exists():
        candidat = base.with_name(f"{base.name}_{n}")
        n += 1
    candidat.mkdir(parents=True)
    return candidat


def ecrire_nouveau_fichier(chemin: Path, contenu: str | bytes, encodage: str = "utf-8") -> Path:
    """Écrit un fichier qui ne doit pas exister : lève FileExistsError sinon."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(contenu, bytes):
        with open(chemin, "xb") as f:
            f.write(contenu)
    else:
        with open(chemin, "x", encoding=encodage, newline="") as f:
            f.write(contenu)
    return chemin

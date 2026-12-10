"""Import de pages HTML déjà présentes sur disque (aucune requête réseau).

Sert aux tests sur données fictives et servira de base à l'import des
collectes de l'ancien logiciel, dont le format reste à étudier.

Le manifeste est un CSV (UTF-8, séparateur virgule ou point-virgule) avec
les colonnes : url, fichier, et facultativement statut_http, recupere_le.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from .collecte import creer_collecte, enregistrer_page


def lire_manifeste(chemin: Path) -> list[dict[str, str]]:
    texte = chemin.read_text(encoding="utf-8-sig")
    dialecte = csv.Sniffer().sniff(texte.splitlines()[0], delimiters=",;")
    lignes = list(csv.DictReader(texte.splitlines(), dialect=dialecte))
    for col in ("url", "fichier"):
        if lignes and col not in lignes[0]:
            raise ValueError(f"Colonne « {col} » absente du manifeste {chemin.name}.")
    return lignes


def importer_dossier(
    cx: sqlite3.Connection,
    espace: Path,
    collecte_id: str,
    dossier: Path,
    manifeste: Path,
    *,
    profil: str,
    origine: str = "import",
    description: str = "",
) -> int:
    lignes = lire_manifeste(manifeste)
    manquants = [l["fichier"] for l in lignes if not (dossier / l["fichier"]).is_file()]
    if manquants:
        raise FileNotFoundError(f"Fichiers absents du dossier : {', '.join(manquants[:5])}")
    creer_collecte(cx, collecte_id, profil, origine, description)
    for l in lignes:
        statut = l.get("statut_http") or ""
        enregistrer_page(
            cx, espace, collecte_id, l["url"],
            contenu=(dossier / l["fichier"]).read_bytes(),
            statut_http=int(statut) if statut.strip() else None,
            type_contenu="text/html",
            recupere_le=(l.get("recupere_le") or None),
        )
    return len(lignes)

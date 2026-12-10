"""Sauvegarde datée de l'espace de travail (hors HTML brut des collectes).

L'archive contient une copie cohérente de la base (API de sauvegarde SQLite)
et les dossiers de paramétrage. Les collectes, volumineuses et jamais
réécrites, se sauvegardent à part, par simple copie de leur dossier.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from .espace import chemin_base

DOSSIERS_SAUVEGARDES = ("profils", "references", "decisions", "confidentialite")


def sauvegarder(espace: Path) -> Path:
    horodatage = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    cible = espace / "sauvegardes" / f"audit_{horodatage}.zip"
    cible.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copie = Path(tmp) / "audit.sqlite"
        source = chemin_base(espace)
        if source.exists():
            src, dst = sqlite3.connect(source), sqlite3.connect(copie)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        with open(cible, "xb") as brut, zipfile.ZipFile(brut, "w", zipfile.ZIP_DEFLATED) as z:
            if copie.exists():
                z.write(copie, "base/audit.sqlite")
            for nom in DOSSIERS_SAUVEGARDES:
                dossier = espace / nom
                if dossier.is_dir():
                    for f in sorted(dossier.rglob("*")):
                        if f.is_file():
                            z.write(f, f.relative_to(espace).as_posix())
    return cible

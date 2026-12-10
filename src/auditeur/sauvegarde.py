"""Sauvegarde, vérification et restauration de l'espace de travail.

L'archive datée contient TOUT l'espace de travail, sauf les archives
précédentes : base (copie cohérente par l'API de sauvegarde SQLite), HTML brut
des collectes et journaux, imports, réglages (profils), références, décisions,
résultats, outils privés, règles de confidentialité.

Un manifeste (MANIFESTE.json) liste chaque fichier avec son empreinte SHA-256
et résume la base (version du schéma, nombre de lignes par table) : une
restauration peut ainsi être vérifiée intégralement.

La restauration n'écrase jamais rien : elle se fait dans un dossier neuf.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .espace import chemin_base

EXCLUS = ("sauvegardes",)                 # dossiers de premier niveau non archivés
IGNORES = ("__pycache__", ".pytest_cache")
MANIFESTE = "MANIFESTE.json"
BASE_ARCHIVE = "base/audit.sqlite"


def _sha256(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def resume_base(chemin: Path) -> dict:
    cx = sqlite3.connect(chemin)
    try:
        tables = [r[0] for r in cx.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        version = cx.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0] \
            if "schema_version" in tables else 0
        return {"schema": version, "lignes": {t: cx.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables},
                "integrite": cx.execute("PRAGMA integrity_check").fetchone()[0]}
    finally:
        cx.close()


def _fichiers(espace: Path) -> list[Path]:
    base = chemin_base(espace).resolve()
    sortie = []
    for f in sorted(espace.rglob("*")):
        rel = f.relative_to(espace)
        if not f.is_file() or rel.parts[0] in EXCLUS or any(p in IGNORES for p in rel.parts):
            continue
        if f.resolve() == base or f.name.startswith(base.name + "-"):  # base et fichiers -wal / -journal
            continue
        sortie.append(f)
    return sortie


def sauvegarder(espace: Path) -> Path:
    horodatage = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    cible = espace / "sauvegardes" / f"audit_{horodatage}.zip"
    cible.parent.mkdir(parents=True, exist_ok=True)
    manifeste = {"cree_le": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "fichiers": {}}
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
                z.write(copie, BASE_ARCHIVE)
                manifeste["fichiers"][BASE_ARCHIVE] = {"sha256": _sha256(copie), "taille": copie.stat().st_size}
                manifeste["base"] = resume_base(copie)
            for f in _fichiers(espace):
                nom = f.relative_to(espace).as_posix()
                z.write(f, nom)
                manifeste["fichiers"][nom] = {"sha256": _sha256(f), "taille": f.stat().st_size}
            z.writestr(MANIFESTE, json.dumps(manifeste, ensure_ascii=False, indent=1))
    return cible


@dataclass
class ControleSauvegarde:
    fichiers: int = 0
    octets: int = 0
    erreurs: list[str] = field(default_factory=list)
    base: dict = field(default_factory=dict)
    dossiers: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.erreurs


def _nom_sur(nom: str) -> bool:
    p = PurePosixPath(nom)
    return not p.is_absolute() and ".." not in p.parts and ":" not in nom and "\\" not in nom


def restaurer(archive: Path, destination: Path) -> ControleSauvegarde:
    """Restaure l'archive dans un dossier neuf, puis vérifie chaque fichier et la base."""
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(f"Le dossier de restauration doit être neuf ou vide : {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    c = ControleSauvegarde()
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            c.erreurs.append("Archive corrompue (CRC).")
        manifeste = json.loads(z.read(MANIFESTE))
        for nom in z.namelist():
            if not _nom_sur(nom):
                c.erreurs.append(f"Chemin refusé dans l'archive : {nom}")
                continue
            if nom != MANIFESTE:
                z.extract(nom, destination)
    for nom, attendu in manifeste["fichiers"].items():
        f = destination / nom
        if not f.is_file():
            c.erreurs.append(f"Fichier manquant : {nom}")
            continue
        if _sha256(f) != attendu["sha256"]:
            c.erreurs.append(f"Empreinte différente : {nom}")
        c.fichiers += 1
        c.octets += attendu["taille"]
        dossier = nom.split("/", 1)[0] if "/" in nom else "(racine)"
        c.dossiers[dossier] = c.dossiers.get(dossier, 0) + 1
    base = destination / BASE_ARCHIVE
    if base.is_file():
        c.base = resume_base(base)
        if c.base["integrite"] != "ok":
            c.erreurs.append(f"Base restaurée non intègre : {c.base['integrite']}")
        if manifeste.get("base") and c.base["lignes"] != manifeste["base"]["lignes"]:
            c.erreurs.append("Nombre de lignes de la base différent du manifeste.")
    elif BASE_ARCHIVE in manifeste["fichiers"]:
        c.erreurs.append("Base absente de la restauration.")
    return c

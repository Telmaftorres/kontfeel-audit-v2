"""Connexion à la base SQLite locale et application des migrations."""

from __future__ import annotations

import datetime as dt
import sqlite3
from importlib import resources
from pathlib import Path


def maintenant() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def connecter(chemin: Path | str) -> sqlite3.Connection:
    """Ouvre la base (la crée au besoin) et applique les migrations manquantes."""
    if str(chemin) != ":memory:":
        Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(chemin)
    cx.row_factory = sqlite3.Row
    cx.execute("PRAGMA foreign_keys = ON")
    migrer(cx)
    return cx


def _migrations() -> list[tuple[int, str, str]]:
    dossier = resources.files("auditeur.migrations")
    liste = []
    for f in dossier.iterdir():
        if f.name.endswith(".sql"):
            liste.append((int(f.name.split("_", 1)[0]), f.name, f.read_text(encoding="utf-8")))
    return sorted(liste)


def migrer(cx: sqlite3.Connection) -> list[str]:
    cx.execute(
        "CREATE TABLE IF NOT EXISTS schema_version "
        "(version INTEGER PRIMARY KEY, fichier TEXT NOT NULL, applique_le TEXT NOT NULL)"
    )
    deja = {r[0] for r in cx.execute("SELECT version FROM schema_version")}
    appliquees = []
    for version, nom, sql in _migrations():
        if version in deja:
            continue
        cx.executescript("BEGIN;\n" + sql + "\nCOMMIT;")
        cx.execute(
            "INSERT INTO schema_version (version, fichier, applique_le) VALUES (?, ?, ?)",
            (version, nom, maintenant()),
        )
        cx.commit()
        appliquees.append(nom)
    return appliquees


def version_schema(cx: sqlite3.Connection) -> int:
    return cx.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0]

"""Outils communs aux tests. Toutes les données utilisées sont fictives."""

from __future__ import annotations

from pathlib import Path

import pytest

from auditeur.base import connecter
from auditeur.espace import chemin_base, initialiser_espace
from auditeur.profil import charger_profil

FIXTURES = Path(__file__).parent / "fixtures" / "site_fictif"


@pytest.fixture
def profil():
    return charger_profil(FIXTURES / "profil_fictif.toml")


@pytest.fixture
def espace(tmp_path: Path) -> Path:
    e = tmp_path / "espace"
    initialiser_espace(e)
    return e


@pytest.fixture
def cx(espace: Path):
    connexion = connecter(chemin_base(espace))
    yield connexion
    connexion.close()

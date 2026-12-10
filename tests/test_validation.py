"""Validation humaine et interface locale (données fictives, sans réseau)."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from auditeur.extraction import extraire_collecte
from auditeur.importation import importer_dossier
from auditeur.interface import creer_app
from auditeur.validation import avis_courants, construire_groupes, enregistrer_avis, valider_regle

from conftest import FIXTURES


def _preparer(cx, espace, profil):
    dossier = FIXTURES / "collecte_a"
    importer_dossier(cx, espace, "collecte_a", dossier, dossier / "manifeste.csv", profil=profil.nom, origine="fictif")
    extraire_collecte(cx, espace, "collecte_a", profil)


def test_groupes_et_regle_commune(cx, espace, profil):
    _preparer(cx, espace, profil)
    groupes = {g.cle: g for g in construire_groupes(cx, espace, "collecte_a")}
    g = groupes["controle:type_page"]
    assert len(g.elements) == 2
    n = valider_regle(cx, "collecte_a", g)
    avis = avis_courants(cx, "collecte_a")
    exceptions = [e for e in g.elements if e.exception]
    assert n == len(g.elements) - len(exceptions)
    assert all((e.type_cible, e.cible) not in avis for e in exceptions)  # exceptions jamais validées en bloc
    assert any(k.startswith("nature:") for k in groupes)


def test_avis_ajout_seul_et_valeurs_controlees(cx, espace, profil):
    _preparer(cx, espace, profil)
    enregistrer_avis(cx, "collecte_a", "nature_image", "https://x.test/a.jpg", "photographie")
    with pytest.raises(ValueError):
        enregistrer_avis(cx, "collecte_a", "nature_image", "https://x.test/a.jpg", "jolie")
    with pytest.raises(sqlite3.DatabaseError):
        cx.execute("UPDATE validation SET valeur = 'illustration'")
    with pytest.raises(sqlite3.DatabaseError):
        cx.execute("DELETE FROM validation")


def test_interface_locale(cx, espace, profil):
    _preparer(cx, espace, profil)
    client = TestClient(creer_app(espace, "collecte_a", "test"))
    accueil = client.get("/")
    assert accueil.status_code == 200 and "Validation de l" in accueil.text
    assert "<img" not in accueil.text
    page = client.get("/groupe", params={"cle": "controle:type_page"})
    assert page.status_code == 200 and "Valider la règle" in page.text
    r = client.post("/api/avis", json={"type_cible": "controle", "cible": "x|type_page", "valeur": "rejete"})
    assert r.status_code == 200
    assert client.post("/api/avis", json={"type_cible": "controle", "cible": "x", "valeur": "?"}).status_code == 400
    assert "rejet" in client.get("/export.csv").content.decode("utf-8-sig").lower()

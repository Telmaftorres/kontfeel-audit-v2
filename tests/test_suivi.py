import datetime as dt
import sqlite3

import pytest

from auditeur.base import connecter, version_schema
from auditeur.espace import chemin_base, nouveau_dossier_resultats
from auditeur.sauvegarde import sauvegarder
from auditeur.suivi import (
    ProblematiqueCloturee,
    ajouter_anomalie,
    charger_references,
    decision_courante,
    enregistrer_decision,
)

# DONNÉES FICTIVES : relevé de suivi inventé.
RELEVE = """
[[probleme]]
code = "P01"
intitule = "Problématique fictive close"
statut = "termine_transmis"

[[probleme]]
code = "P02"
intitule = "Problématique fictive en cours"
statut = "en_cours"

[[constat]]
id = "FIC-007"
probleme = "P02"
intitule = "Constat fictif"
statut = "toujours_present"

[[transmission]]
reference = "P01-transmission-1"
probleme = "P01"
fichier = "fichier_fictif.csv"
destinataire = "Correcteur fictif"

[[point_suivi]]
cle = "P02-point-1"
probleme = "P02"
description = "Point fictif mis de côté"
"""


@pytest.fixture
def releve(tmp_path):
    chemin = tmp_path / "suivi.toml"
    chemin.write_text(RELEVE, encoding="utf-8")
    return chemin


def test_migrations_idempotentes(espace):
    cx = connecter(chemin_base(espace))
    v = version_schema(cx)
    cx.close()
    cx = connecter(chemin_base(espace))
    assert version_schema(cx) == v == 4
    cx.close()


def test_problematique_absente_du_releve_signalee_sans_suppression(cx, releve, tmp_path):
    charger_references(cx, releve)
    reduit = tmp_path / "reduit.toml"
    reduit.write_text('[[probleme]]\ncode = "P01"\nstatut = "termine_transmis"\n', encoding="utf-8")
    b = charger_references(cx, reduit)
    assert b.problemes_absents_du_releve == ["P02"]
    assert cx.execute("SELECT COUNT(*) FROM probleme WHERE code = 'P02'").fetchone()[0] == 1


def test_rechargement_sans_doublon_ni_renumerotation(cx, releve, profil):
    charger_references(cx, releve, profil)
    b = charger_references(cx, releve, profil)
    assert b.transmissions_existantes == 1 and b.transmissions_ajoutees == 0
    assert cx.execute("SELECT id FROM constat").fetchall()[0][0] == "FIC-007"
    assert cx.execute("SELECT COUNT(*) FROM point_suivi").fetchone()[0] == 1


def test_format_identifiant_verifie(cx, tmp_path, profil):
    mauvais = tmp_path / "mauvais.toml"
    mauvais.write_text('[[constat]]\nid = "XYZ-1"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="format"):
        charger_references(cx, mauvais, profil)


def test_problematique_close_non_rouverte(cx, releve):
    charger_references(cx, releve)
    with pytest.raises(ProblematiqueCloturee):
        ajouter_anomalie(cx, probleme_code="P01", description="x", certitude="certain")
    # Une correction complémentaire reste possible, explicitement marquée.
    aid = ajouter_anomalie(cx, probleme_code="P01", description="manque avéré", certitude="certain",
                           complementaire=True)
    assert cx.execute("SELECT complementaire FROM anomalie WHERE id = ?", (aid,)).fetchone()[0] == 1


def test_journal_des_decisions(cx, releve):
    charger_references(cx, releve)
    aid = ajouter_anomalie(cx, probleme_code="P02", famille="F1", description="anomalie fictive",
                           certitude="a_verifier", constat_id="FIC-007")
    enregistrer_decision(cx, anomalie_id=aid, valeur="conserver", decide_par="testeur")
    enregistrer_decision(cx, anomalie_id=aid, valeur="remplacer", decide_par="testeur")
    assert decision_courante(cx, aid)["valeur"] == "remplacer"
    with pytest.raises(sqlite3.IntegrityError):
        cx.execute("UPDATE decision SET valeur = 'autre'")
    with pytest.raises(sqlite3.IntegrityError):
        cx.execute("DELETE FROM decision")


def test_transmission_immuable(cx, releve):
    charger_references(cx, releve)
    with pytest.raises(sqlite3.IntegrityError):
        cx.execute("UPDATE transmission SET fichier = 'autre.csv'")
    with pytest.raises(sqlite3.IntegrityError):
        cx.execute("DELETE FROM transmission")


def test_dossiers_resultats_jamais_reutilises(espace):
    jour = dt.date(2026, 1, 2)
    a = nouveau_dossier_resultats(espace, "contre audit", jour)
    b = nouveau_dossier_resultats(espace, "contre audit", jour)
    assert a.name == "2026-01-02_contre-audit" and b.name == "2026-01-02_contre-audit_2"


def test_sauvegarde(cx, espace, releve):
    charger_references(cx, releve)
    archive = sauvegarder(espace)
    import zipfile

    with zipfile.ZipFile(archive) as z:
        assert "base/audit.sqlite" in z.namelist()

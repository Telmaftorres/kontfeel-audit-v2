import json

import pytest

from auditeur.collecte import CollecteRefusee
from auditeur.comparaison import comparer, exporter
from auditeur.espace import nouveau_dossier_resultats
from auditeur.extraction import extraire_collecte
from auditeur.importation import importer_dossier

from conftest import FIXTURES


def _importer(cx, espace, profil, nom):
    dossier = FIXTURES / nom
    importer_dossier(cx, espace, nom, dossier, dossier / "manifeste.csv", profil=profil.nom, origine="fictif")
    return extraire_collecte(cx, espace, nom, profil)


def test_import_et_extraction(cx, espace, profil):
    bilan = _importer(cx, espace, profil, "collecte_a")
    assert bilan.pages_extraites == 2 and not bilan.erreurs
    e = cx.execute(
        "SELECT e.* FROM page_extraite e JOIN page p ON p.id = e.page_id WHERE p.url LIKE '%presentoir-fictif'"
    ).fetchone()
    assert e["h1"] == "Présentoir fictif en carton"
    assert json.loads(e["fil_ariane"]) == ["Accueil", "Présentoirs", "Présentoir fictif"]
    assert cx.execute("SELECT COUNT(*) FROM caracteristique").fetchone()[0] == 2
    assert cx.execute("SELECT origine FROM collecte").fetchone()[0] == "fictif"


def test_reextraction_idempotente(cx, espace, profil):
    _importer(cx, espace, profil, "collecte_a")
    avant = cx.execute("SELECT COUNT(*) FROM image").fetchone()[0]
    extraire_collecte(cx, espace, "collecte_a", profil)
    assert cx.execute("SELECT COUNT(*) FROM image").fetchone()[0] == avant


def test_import_refuse_collecte_existante(cx, espace, profil):
    _importer(cx, espace, profil, "collecte_a")
    with pytest.raises(CollecteRefusee):
        _importer(cx, espace, profil, "collecte_a")


def test_controle_extraction(cx, espace, profil):
    from auditeur.controle import CRITERES, generer_controle

    _importer(cx, espace, profil, "collecte_a")
    dossier = nouveau_dossier_resultats(espace, "controle")
    grille, rapport = generer_controle(cx, "collecte_a", dossier)
    import csv

    lignes = list(csv.reader(grille.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
    assert len(lignes) == 1 + 2 * len(CRITERES)  # en-tête + 2 pages × critères, une ligne chacune
    contenu = rapport.read_text(encoding="utf-8")
    assert "Présentoir fictif en carton" in contenu
    assert "<img" not in contenu  # aucune ressource du site chargée automatiquement
    assert "Avis clients" in contenu  # zone exclue signalée
    with pytest.raises(FileExistsError):
        generer_controle(cx, "collecte_a", dossier)


def test_comparaison(cx, espace, profil):
    _importer(cx, espace, profil, "collecte_a")
    _importer(cx, espace, profil, "collecte_b")
    comp = comparer(cx, "collecte_a", "collecte_b")
    assert comp.ajoutees == ["https://www.boutique-fictive.test/presentoirs/nouveaute-fictive"]
    assert comp.supprimees == ["https://www.boutique-fictive.test/blog/article-fictif"]
    champs = {c for _, c, _, _ in comp.modifications}
    assert {"titre", "nb_images_sans_alt", "sha256_brut"} <= champs
    assert "h1" not in champs
    sans_alt = next(m for m in comp.modifications if m[1] == "nb_images_sans_alt")
    assert (sans_alt[2], sans_alt[3]) == (2, 3)  # alt vide + alt absent, puis un de plus

    dossier = nouveau_dossier_resultats(espace, "comparaison")
    fichiers = exporter(comp, dossier)
    assert all(f.exists() for f in fichiers)
    assert fichiers[2].read_bytes().startswith(b"\xef\xbb\xbf")  # BOM pour Excel
    with pytest.raises(FileExistsError):
        exporter(comp, dossier)  # jamais d'écrasement

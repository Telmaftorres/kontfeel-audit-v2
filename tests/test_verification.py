"""Vérification croisée de l'extraction (données fictives, sans réseau)."""

from auditeur.espace import nouveau_dossier_resultats
from auditeur.extraction import extraire_collecte
from auditeur.importation import importer_dossier
from auditeur.verification import STATUTS, generer_verification, relever, verifier_collecte

from conftest import FIXTURES


def _preparer(cx, espace, profil):
    dossier = FIXTURES / "collecte_a"
    importer_dossier(cx, espace, "collecte_a", dossier, dossier / "manifeste.csv", profil=profil.nom, origine="fictif")
    extraire_collecte(cx, espace, "collecte_a", profil)


def _statuts(resultats):
    return {(r.url.rsplit("/", 1)[-1], v.champ): v.statut for r in resultats for v in r.verifications}


def test_releve_independant():
    r = relever(
        b"<html><head><title> Ma  page </title><meta name=description content='Desc'>"
        b"<link rel=canonical href='/p'></head><body><main><h1>Titre <span>un</span></h1>"
        b"<p>Texte</p><img src=a.jpg alt=''><noscript><img src=b.jpg></noscript>"
        b"<script type='application/ld+json'>{\"@type\":\"Thing\"}</script></main></body></html>"
    )
    assert r.titre == "Ma page" and r.metas["description"] == "Desc" and r.canonical == "/p"
    assert r.titres == [(1, "Titre un")]
    assert [i["_noscript"] for i in r.images] == [False, True]
    assert r.lignes_main == ["Titre un", "Texte"]
    assert len(r.jsonld) == 1


def test_extraction_fictive_conforme(cx, espace, profil):
    _preparer(cx, espace, profil)
    st = _statuts(verifier_collecte(cx, espace, "collecte_a"))
    assert "incorrect" not in st.values()
    assert st[("presentoir-fictif", "titre")] == "conforme"
    assert st[("presentoir-fictif", "titres")] == "conforme"
    assert st[("presentoir-fictif", "dynamique")] == "non_verifiable"
    assert set(st.values()) <= set(STATUTS)


def test_detecte_une_extraction_alteree(cx, espace, profil):
    _preparer(cx, espace, profil)
    cx.execute("UPDATE page_extraite SET titre = 'Titre inventé', texte_editorial = texte_editorial || "
               "char(10) || 'Phrase absente de la source'")
    cx.execute("DELETE FROM titre WHERE ordre = 0")
    cx.execute("DELETE FROM image WHERE ordre = 0")
    cx.commit()
    st = _statuts(verifier_collecte(cx, espace, "collecte_a"))
    assert st[("presentoir-fictif", "titre")] == "incorrect"
    assert st[("presentoir-fictif", "texte_fidelite")] == "incorrect"
    assert st[("presentoir-fictif", "titres")] == "incorrect"
    assert st[("presentoir-fictif", "images")] == "incorrect"


def test_rapport_et_csv(cx, espace, profil):
    _preparer(cx, espace, profil)
    dossier = nouveau_dossier_resultats(espace, "verification")
    rapport, grille, observations = generer_verification(cx, espace, "collecte_a", dossier,
                                           sections=[("Section du site", "<p>Contenu propre</p>")])
    texte = rapport.read_text(encoding="utf-8")
    assert "Conforme au HTML source" in texte and "Section du site" in texte
    assert "<img" not in texte  # aucune ressource chargée automatiquement
    assert grille.read_text(encoding="utf-8-sig").startswith("url;champ;statut")

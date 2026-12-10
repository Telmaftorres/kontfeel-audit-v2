"""Les valeurs sensibles sont assemblées à l'exécution pour ne jamais figurer
telles quelles dans le dépôt."""

import re

from auditeur.publication import verifier_contenu

PRIVES = [re.compile("client-confidentiel", re.IGNORECASE)]


def _raisons(nom, contenu, motifs=()):
    return [a.raison for a in verifier_contenu(nom, contenu, list(motifs))]


def test_fichier_propre():
    assert _raisons("src/auditeur/x.py", b"print('bonjour')\n", PRIVES) == []


def test_extensions_de_donnees_bloquees():
    for nom in ("base/audit.sqlite", "resultats/x.csv", "export.xlsx", "collectes/a/b.html.gz", "sauvegarde.zip"):
        assert _raisons(nom, b"x"), nom


def test_csv_de_test_autorise_mais_pas_ailleurs():
    assert _raisons("tests/fixtures/site_fictif/a/manifeste.csv", b"url;fichier\n") == []
    assert _raisons("docs/manifeste.csv", b"url;fichier\n")


def test_env_bloque_sauf_exemple():
    assert _raisons(".env", b"A=1")
    assert _raisons(".env.exemple", b"AUDIT_ESPACE=/chemin\n") == []


def test_html_hors_fixtures_bloque():
    assert _raisons("docs/page.html", b"<html></html>")
    assert _raisons("tests/fixtures/site_fictif/p.html", b"<html></html>") == []


def test_secrets_detectes_sans_les_afficher():
    cle = "sk_" + "live_" + "A1b2C3d4E5f6G7h8"
    alertes = verifier_contenu("src/config.py", f"CLE = '{cle}'\n".encode(), [])
    assert alertes and "Stripe" in alertes[0].raison
    assert cle not in str(alertes[0])


def test_email_bloque_sauf_domaines_fictifs():
    reel = "quelqu.un" + "@" + "fournisseur-mail.fr"
    assert _raisons("docs/a.md", f"contact : {reel}\n".encode()) == ["adresse e-mail"]
    assert _raisons("docs/a.md", b"contact : test@boutique-fictive.test\n") == []


def test_motifs_prives():
    assert _raisons("docs/a.md", b"ligne 1\nmention de Client-Confidentiel\n", PRIVES) == [
        "motif confidentiel n°1 de la liste privée"
    ]


def test_taille_maximale():
    assert any("volumineux" in r for r in _raisons("docs/gros.md", b"a" * (600 * 1024)))

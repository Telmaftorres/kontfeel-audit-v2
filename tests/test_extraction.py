from auditeur.extraction import decoder, extraire

from conftest import FIXTURES

URL_PRODUIT = "https://www.boutique-fictive.test/presentoirs/presentoir-fictif"


def _produit(profil):
    return extraire((FIXTURES / "collecte_a" / "produit.html").read_bytes(), URL_PRODUIT, profil)


def test_metadonnees(profil):
    pe = _produit(profil)
    assert pe.type_page == "produit"
    assert pe.langue == "fr"
    assert pe.titre == "Présentoir fictif en carton | Boutique fictive"
    assert pe.meta_description.startswith("Présentoir de comptoir fictif")
    assert pe.meta_robots == "index, follow"
    assert pe.canonical == URL_PRODUIT
    assert pe.og_titre == "Présentoir fictif"
    assert pe.og_image.endswith("/img/partage.jpg")


def test_titres_hors_zones_exclues(profil):
    pe = _produit(profil)
    assert pe.h1 == "Présentoir fictif en carton"
    assert pe.nb_h1 == 1  # le <h1> écrit dans le script n'est pas un titre
    editoriaux = [(t.niveau, t.texte) for t in pe.titres if t.zone_exclue is None]
    assert editoriaux == [(1, "Présentoir fictif en carton"), (2, "Caractéristiques"), (2, "Autres modèles")]
    exclus = {t.texte: t.zone_exclue for t in pe.titres if t.zone_exclue}
    assert exclus == {"Avis clients": "Avis clients", "Demander un devis": "Fenêtre de demande de devis"}


def test_texte_editorial_sans_parasites(profil):
    pe = _produit(profil)
    texte = pe.texte_editorial
    assert "Ce présentoir fictif sert aux tests automatiques." in texte
    assert "Très bon produit fictif" not in texte  # avis clients
    assert "Formulaire de devis" not in texte      # fenêtre de devis
    assert "color" not in texte and "pas un titre" not in texte  # style et script
    assert pe.nb_mots > 10
    assert pe.zones_exclues == {"Fenêtre de demande de devis": 1, "Avis clients": 1}


def test_images_et_alt(profil):
    pe = _produit(profil)
    imgs = {im.url_absolue.rsplit("/", 1)[-1]: im for im in pe.images}
    assert imgs["presentoir-1.jpg"].alt == "Présentoir fictif vu de face"
    assert imgs["presentoir-2.jpg"].alt_present and imgs["presentoir-2.jpg"].alt == ""  # chargement différé
    assert not imgs["presentoir-3.jpg"].alt_present and imgs["presentoir-3.jpg"].alt is None
    assert imgs["avatar.jpg"].zone_exclue == "Avis clients"
    assert imgs["presentoir-1.jpg"].largeur == "800"


def test_liens(profil):
    pe = _produit(profil)
    types = [l.type_lien for l in pe.liens]
    assert types.count("mailto") == 1
    externes = [l for l in pe.liens if l.interne is False]
    assert [l.url_absolue for l in externes] == ["https://autre-site.test/page"]
    devis = [l for l in pe.liens if l.zone_exclue]
    assert [l.url_absolue for l in devis] == ["https://www.boutique-fictive.test/devis"]
    internes_editoriaux = [l for l in pe.liens if l.interne and not l.zone_exclue]
    assert len(internes_editoriaux) == 4


def test_videos_caracteristiques_fil_ariane(profil):
    pe = _produit(profil)
    assert [(v.balise, v.url_absolue) for v in pe.videos] == [
        ("iframe", "https://www.youtube-nocookie.com/embed/fictif123")
    ]  # l'iframe de carte n'est pas une vidéo
    assert [(c.libelle, c.valeur) for c in pe.caracteristiques] == [("Matière", "Carton ondulé"), ("Poids", "15 kg")]
    assert pe.fil_ariane == ["Accueil", "Présentoirs", "Présentoir fictif"]


def test_donnees_structurees(profil):
    pe = _produit(profil)
    assert len(pe.donnees_structurees) == 1
    ds = pe.donnees_structurees[0]
    assert ds.valide and ds.types == ["Product", "BreadcrumbList"]


def test_fil_ariane_depuis_jsonld_si_pas_de_selecteur(profil):
    from dataclasses import replace

    pe = extraire((FIXTURES / "collecte_a" / "produit.html").read_bytes(), URL_PRODUIT, replace(profil, fil_ariane=""))
    assert pe.fil_ariane == ["Accueil", "Présentoirs"]  # trié selon « position »


def test_article_deux_h1_et_video(profil):
    url = "https://www.boutique-fictive.test/blog/article-fictif"
    pe = extraire((FIXTURES / "collecte_a" / "article.html").read_bytes(), url, profil)
    assert pe.type_page == "article"
    assert pe.nb_h1 == 2
    assert pe.meta_description is None
    assert pe.videos[0].url_absolue == "https://www.boutique-fictive.test/videos/demo-fictive.mp4"


def test_json_ld_invalide_conserve(profil):
    html = b'<html><head><script type="application/ld+json">{invalide</script></head><body></body></html>'
    pe = extraire(html, "https://www.boutique-fictive.test/x", profil)
    assert len(pe.donnees_structurees) == 1 and not pe.donnees_structurees[0].valide


def test_caracteristiques_en_puces(profil):
    from dataclasses import replace

    from auditeur.profil import RegleCaracteristiques

    html = (
        "<html><body><div class='fiche'><ul>"
        "<li>Matière : carton ondulé</li><li>Dimensions : 430 x 375 mm</li><li>Découpe à la forme</li>"
        "</ul></div><div id='modale-devis'><ul><li>Délai : rapide</li></ul></div></body></html>"
    ).encode()
    regle = RegleCaracteristiques(mode="puces", lignes=".fiche li, #modale-devis li")
    pe = extraire(html, "https://www.boutique-fictive.test/x", replace(profil, caracteristiques=regle))
    assert [(c.libelle, c.valeur) for c in pe.caracteristiques] == [
        ("Matière", "carton ondulé"), ("Dimensions", "430 x 375 mm"), ("", "Découpe à la forme"),
    ]  # la puce située dans la fenêtre de devis est écartée


def test_decodage():
    assert decoder("é".encode("utf-8")) == "é"
    assert decoder(b'<meta charset="iso-8859-1">\xe9') .endswith("é")
    assert decoder(b"\xe9t\xe9") == "été"  # repli Windows-1252

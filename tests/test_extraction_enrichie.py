"""Extraction enrichie : contexte, images, blocs, dates, Open Graph, types de page. Données fictives."""

from auditeur.extraction import extraire
from auditeur.profil import profil_depuis_dict

PROFIL = profil_depuis_dict({
    "nom": "fictif",
    "domaines": ["www.boutique-fictive.test"],
    "selecteurs": {"contenu_principal": "main", "fil_ariane": "nav.fil a, nav.fil span"},
    "exclusions": [{"libelle": "Fenêtre de demande de devis", "selecteur": "#devis"}],
    "fonctions_images": [
        {"nom": "galerie", "selecteur": ".galerie .principale"},
        {"nom": "miniature", "selecteur": ".galerie .vignettes"},
        {"nom": "carte_produit", "selecteur": ".carte"},
    ],
    "blocs": [{"type": "carte_produit", "selecteur": "article.carte",
               "champs": {"titre": "h3", "description": "p.desc", "lien": "a@href"}}],
    "types_page": [
        {"nom": "accueil", "motif": "^/$"},
        {"nom": "produit", "selecteur": "article.fiche"},
        {"nom": "categorie", "selecteur": "section.gamme", "profondeur_fil": 2},
        {"nom": "sous_categorie", "selecteur": "section.gamme", "profondeur_fil": 3},
    ],
})

HTML = """<!DOCTYPE html><!-- DONNÉES FICTIVES -->
<html lang="fr"><head><title>Fictif</title>
<meta property="og:title" content="Titre OG"><meta property="og:url" content="https://www.boutique-fictive.test/a">
<meta property="og:type" content="article">
<script type="application/ld+json">{"@type":"BlogPosting","datePublished":"2024-06-07","dateModified":"2024-07-01"}</script>
</head><body>
<header><a class="logo" href="/"><img src="/logo.svg" alt="Boutique fictive"></a>
  <nav><a href="/menu">Menu</a><img data-src="/menu.webp" alt="Menu" loading="lazy"></nav></header>
<main>
  <nav class="fil"><a href="/">Accueil</a><span>›</span><a href="/gamme">Gamme</a><span>›</span><span>Sous-gamme</span></nav>
  <h1>Titre</h1>
  <section class="gamme">
    <article class="carte"><a href="/p1"><img src="/p1.jpg" alt="Produit 1"></a><h3>Produit 1</h3><p class="desc">Description 1</p></article>
    <article class="carte"><a href="/p2"><img src="/p2.jpg" alt=""></a><h3>Produit 2</h3></article>
  </section>
  <div class="galerie"><img class="principale" src="/g1.jpg" alt="Photo" srcset="/g1-400.jpg 400w, /g1-800.jpg 800w">
    <button class="vignettes"><img src="/g1.jpg" alt="" loading="lazy"></button></div>
  <time datetime="2020-01-01">1er janvier 2020</time>
  <div id="devis"><a href="/devis">Devis</a></div>
</main>
<footer><a href="/mentions">Mentions</a><img src="/certif.webp" alt="Certification"></footer>
</body></html>""".encode()

URL = "https://www.boutique-fictive.test/gamme/sous-gamme"


def _pe():
    return extraire(HTML, URL, PROFIL)


def test_contexte_des_liens():
    ctx = {l.texte: l.contexte for l in _pe().liens}
    assert ctx["Menu"] == "navigation"
    assert ctx["Accueil"] == "navigation"  # fil d'Ariane : <nav> dans <main>
    assert ctx["Produit 1"] == "principal"  # ancre reprise de l'ALT de l'image
    assert ctx["Mentions"] == "pied"
    assert ctx["Boutique fictive"] == "entete"


def test_images_categories_chargement_srcset():
    imgs = {i.url_absolue.rsplit("/", 1)[1]: i for i in _pe().images}
    assert imgs["logo.svg"].fonction == "logo"
    assert imgs["menu.webp"].fonction == "navigation" and imgs["menu.webp"].chargement == "differe-script"
    assert imgs["p1.jpg"].fonction == "carte_produit"
    assert imgs["certif.webp"].fonction == "non_classee"
    principale = next(i for i in _pe().images if i.fonction == "galerie")
    assert principale.srcset.startswith("/g1-400.jpg") and principale.chargement == "normal"
    vignette = next(i for i in _pe().images if i.fonction == "miniature")
    assert vignette.chargement == "differe-attribut" and vignette.alt == ""


def test_blocs_cartes_produits():
    blocs = _pe().blocs
    assert [b.champs for b in blocs] == [
        {"titre": "Produit 1", "description": "Description 1", "lien": "https://www.boutique-fictive.test/p1"},
        {"titre": "Produit 2", "lien": "https://www.boutique-fictive.test/p2"},  # description absente : non inventée
    ]


def test_dates_open_graph_fil_et_type():
    pe = _pe()
    assert (pe.date_publication, pe.date_modification, pe.source_dates) == ("2024-06-07", "2024-07-01", "json-ld")
    assert pe.open_graph == {"og:title": "Titre OG", "og:url": "https://www.boutique-fictive.test/a", "og:type": "article"}
    assert pe.fil_ariane == ["Accueil", "Gamme", "Sous-gamme"]  # séparateurs « › » écartés
    assert pe.type_page == "sous_categorie"  # sélecteur + profondeur du fil = 3


def test_date_depuis_time_si_rien_d_autre():
    html = HTML.replace(b'"datePublished":"2024-06-07","dateModified":"2024-07-01"', b'"name":"x"')
    pe = extraire(html, URL, PROFIL)
    assert (pe.date_publication, pe.source_dates) == ("2020-01-01", "time")


ZONES = profil_depuis_dict({
    "nom": "fictif", "domaines": ["www.boutique-fictive.test"],
    "selecteurs": {"contenu_principal": "main"},
    "exclusions": [{"libelle": "Formulaire", "selecteur": "form"}],
    "zones": [
        {"categorie": "fonctionnalite", "libelle": "Partage", "selecteur": ".partage"},
        {"categorie": "conversion", "libelle": "Appel à l'action", "selecteur": ".cta"},
        {"categorie": "faq", "libelle": "FAQ", "selecteur": "#faq", "analyse_editoriale": True},
        {"categorie": "maillage", "libelle": "Associés", "selecteur": ".associes"},
    ],
})

HTML_ZONES = """<html><body><main><!-- DONNÉES FICTIVES -->
<h1>Produit fictif</h1><p>Texte éditorial du produit.</p>
<div class="partage">Résumer avec un outil</div>
<p>Suite <span class="cta">Demander un devis</span> du texte.</p>
<section id="faq"><h2>Question ?</h2><p>Réponse complète.</p></section>
<aside class="associes"><a href="/autre">Autre produit</a></aside>
<form><p class="cta">Envoyer</p></form>
<a data-page="6a6b">Mentions</a>
</main></body></html>""".encode()


def test_zones_de_contenu_et_segments():
    pe = extraire(HTML_ZONES, URL, ZONES)
    assert pe.texte_editorial.splitlines() == ["Produit fictif", "Texte éditorial du produit.", "Suite", "du texte.",
                                               "Mentions"]
    seg = {(s.categorie, s.texte) for s in pe.segments}
    assert ("fonctionnalite", "Résumer avec un outil") in seg
    assert ("conversion", "Demander un devis") in seg
    assert ("faq", "Question ?\nRéponse complète.") in seg
    assert ("maillage", "Autre produit") in seg
    assert ("exclusion", "Envoyer") in seg  # une zone imbriquée dans une exclusion reste exclue
    assert next(s for s in pe.segments if s.categorie == "faq").analyse_editoriale
    # rien n'est perdu : texte éditorial + segments = tout le texte de <main>
    assert pe.nb_mots + pe.nb_mots_zones == 23
    assert next(l for l in pe.liens if l.texte == "Autre produit").zone == "maillage"


def test_lien_sans_href_et_nature_jamais_deduite():
    pe = extraire(HTML_ZONES, URL, ZONES)
    lien = next(l for l in pe.liens if l.texte == "Mentions")
    assert lien.type_lien == "sans_href" and lien.href == "" and lien.interne is None
    assert all(i.nature == "non_determinee" for i in _pe().images)

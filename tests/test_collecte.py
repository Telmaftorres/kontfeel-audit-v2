"""La collecte est testée contre un faux serveur en mémoire : aucune requête réelle."""

from dataclasses import replace

import httpx
import pytest

from auditeur.collecte import CollecteRefusee, collecter
from auditeur.sitemap import analyser_sitemap
from auditeur.stockage import lire_brut

from conftest import FIXTURES

BASE = "https://www.boutique-fictive.test"
PRODUIT = (FIXTURES / "collecte_a" / "produit.html").read_bytes()
INDEX = f"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>{BASE}/sitemap-pages.xml</loc></sitemap>
</sitemapindex>""".encode()
PAGES = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
  <url><loc>{BASE}/presentoirs/presentoir-fictif</loc>
       <image:image><image:loc>{BASE}/img/a.jpg</image:loc></image:image></url>
  <url><loc>{BASE}/prive/interdit</loc></url>
  <url><loc>https://autre-site.test/ailleurs</loc></url>
  <url><loc>{BASE}/blog/absent</loc></url>
  <url><loc>{BASE}/presentoirs/presentoir-fictif#doublon</loc></url>
</urlset>""".encode()


class FauxServeur:
    def __init__(self):
        self.requetes: list[tuple[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requetes.append((request.method, str(request.url)))
        routes = {
            "/robots.txt": (b"User-agent: *\nDisallow: /prive/\n", "text/plain"),
            "/sitemap.xml": (INDEX, "application/xml"),
            "/sitemap-pages.xml": (PAGES, "application/xml"),
            "/presentoirs/presentoir-fictif": (PRODUIT, "text/html; charset=utf-8"),
        }
        if request.url.path in routes:
            corps, type_ = routes[request.url.path]
            return httpx.Response(200, content=corps, headers={"content-type": type_})
        return httpx.Response(404, content=b"introuvable", headers={"content-type": "text/html"})


def _client(serveur):
    return httpx.Client(transport=httpx.MockTransport(serveur))


def test_sitemap_ignore_les_loc_d_images():
    assert analyser_sitemap(PAGES).urls[0].endswith("/presentoirs/presentoir-fictif")
    assert len(analyser_sitemap(PAGES).urls) == 5
    assert analyser_sitemap(INDEX).sous_sitemaps == [f"{BASE}/sitemap-pages.xml"]


def test_collecte_complete(cx, espace, profil):
    serveur, pauses = FauxServeur(), []
    bilan = collecter(cx, espace, profil, "fictive-1", autorisation_explicite=True,
                      client=_client(serveur), attendre=pauses.append)
    assert {m for m, _ in serveur.requetes} == {"GET"}  # lecture seule
    assert bilan.urls_trouvees == 3       # doublon (fragment) et domaine externe écartés
    assert bilan.hors_domaine == 1
    assert bilan.ignorees_robots == 1     # /prive/ interdit par robots.txt
    assert bilan.pages_enregistrees == 2  # dont une 404, conservée avec son statut
    assert not any("/prive/" in u for _, u in serveur.requetes)
    assert pauses and all(p == profil.delai_secondes for p in pauses)
    assert len(pauses) == len(serveur.requetes) - 1

    ligne = cx.execute("SELECT * FROM page WHERE url_normalisee LIKE '%presentoir-fictif'").fetchone()
    assert lire_brut(espace, ligne["fichier_brut"]) == PRODUIT  # HTML brut conservé à l'identique
    assert ligne["statut_http"] == 200
    absent = cx.execute("SELECT statut_http FROM page WHERE url LIKE '%/blog/absent'").fetchone()
    assert absent["statut_http"] == 404


def test_refus_si_profil_verrouille(cx, espace, profil):
    serveur = FauxServeur()
    with pytest.raises(CollecteRefusee, match="verrouillé"):
        collecter(cx, espace, replace(profil, collecte_autorisee=False), "x",
                  autorisation_explicite=True, client=_client(serveur))
    assert serveur.requetes == []


def test_refus_sans_autorisation_explicite(cx, espace, profil):
    serveur = FauxServeur()
    with pytest.raises(CollecteRefusee, match="autorisation"):
        collecter(cx, espace, profil, "x", autorisation_explicite=False, client=_client(serveur))
    assert serveur.requetes == []


def test_refus_si_collecte_existe(cx, espace, profil):
    collecter(cx, espace, profil, "fictive-1", autorisation_explicite=True,
              client=_client(FauxServeur()), attendre=lambda s: None)
    serveur = FauxServeur()
    with pytest.raises(CollecteRefusee, match="existe déjà"):
        collecter(cx, espace, profil, "fictive-1", autorisation_explicite=True, client=_client(serveur))
    assert serveur.requetes == []


def test_collecte_echantillon_sans_sitemap(cx, espace, profil):
    serveur = FauxServeur()
    urls = [f"{BASE}/presentoirs/presentoir-fictif", f"{BASE}/prive/interdit", "https://autre-site.test/x"]
    bilan = collecter(cx, espace, replace(profil, sitemaps=()), "essai-fictif", autorisation_explicite=True,
                      client=_client(serveur), attendre=lambda s: None, nature="essai", urls_imposees=urls)
    chemins = [u.split(".test", 1)[1] for _, u in serveur.requetes]
    assert chemins == ["/robots.txt", "/presentoirs/presentoir-fictif"]  # aucun sitemap lu
    assert bilan.pages_enregistrees == 1 and bilan.ignorees_robots == 1 and bilan.hors_domaine == 1
    assert cx.execute("SELECT nature FROM collecte WHERE id = 'essai-fictif'").fetchone()[0] == "essai"


def test_liste_urls_vide_refusee(cx, espace, profil):
    with pytest.raises(CollecteRefusee, match="vide"):
        collecter(cx, espace, profil, "x", autorisation_explicite=True,
                  client=_client(FauxServeur()), urls_imposees=[])


def test_lecture_liste_urls(tmp_path):
    from auditeur.cli import lire_liste_urls

    f = tmp_path / "urls.txt"
    f.write_text("# commentaire\n\nhttps://a.test/1   # accueil\nhttps://a.test/2\n", encoding="utf-8")
    assert lire_liste_urls(f) == ["https://a.test/1", "https://a.test/2"]


def test_delai_minimum_impose():
    from auditeur.profil import profil_depuis_dict

    with pytest.raises(ValueError, match="delai"):
        profil_depuis_dict({"nom": "x", "domaines": ["a.test"], "delai_secondes": 0.1})

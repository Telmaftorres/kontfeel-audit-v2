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
    annexes = espace / "collectes" / "fictive-1" / "annexes"
    assert (annexes / "robots.txt").is_file()            # robots.txt et sitemaps lus conservés tels quels
    assert sorted(p.name for p in annexes.iterdir() if p.name.startswith("sitemap_"))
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


class ServeurRedirections(FauxServeur):
    def __call__(self, request):
        chemin = request.url.path
        if chemin == "/ancienne":
            self.requetes.append((request.method, str(request.url)))
            return httpx.Response(301, headers={"location": "/presentoirs/presentoir-fictif"})
        if chemin == "/vers-ailleurs":
            self.requetes.append((request.method, str(request.url)))
            return httpx.Response(302, headers={"location": "https://autre-site.test/x"})
        return super().__call__(request)


def _collecte_redir(cx, espace, profil, serveur, max_redir, urls):
    return collecter(cx, espace, replace(profil, sitemaps=()), "redir", autorisation_explicite=True,
                     client=_client(serveur), attendre=lambda s: None, urls_imposees=urls,
                     max_redirections=max_redir)


def test_redirection_non_suivie_si_zero(cx, espace, profil):
    serveur = ServeurRedirections()
    bilan = _collecte_redir(cx, espace, profil, serveur, 0, [f"{BASE}/ancienne"])
    assert [u.split(".test", 1)[1] for _, u in serveur.requetes] == ["/robots.txt", "/ancienne"]
    assert bilan.redirections_non_suivies == [(f"{BASE}/ancienne", f"{BASE}/presentoirs/presentoir-fictif")]
    page = cx.execute("SELECT statut_http, redirection_vers, redirections FROM page").fetchone()
    assert page["statut_http"] == 301 and page["redirections"] is None
    assert page["redirection_vers"].endswith("/presentoirs/presentoir-fictif")


def test_redirection_interne_suivie_externe_jamais(cx, espace, profil):
    serveur = ServeurRedirections()
    _collecte_redir(cx, espace, profil, serveur, 5, [f"{BASE}/ancienne", f"{BASE}/vers-ailleurs"])
    assert not any("autre-site" in u for _, u in serveur.requetes)
    pages = {r["url"].rsplit("/", 1)[1]: r for r in cx.execute("SELECT * FROM page")}
    assert pages["ancienne"]["statut_http"] == 200 and "presentoir-fictif" in pages["ancienne"]["redirections"]
    assert pages["vers-ailleurs"]["statut_http"] == 302


def test_journal_des_requetes(cx, espace, profil):
    import json as j

    bilan = _collecte_redir(cx, espace, profil, ServeurRedirections(), 0,
                            [f"{BASE}/presentoirs/presentoir-fictif", f"{BASE}/blog/absent", f"{BASE}/ancienne"])
    lignes = [j.loads(l) for l in bilan.fichier_journal.read_text(encoding="utf-8").splitlines()]
    assert [(l["role"], l["statut"]) for l in lignes] == [("robots", 200), ("page", 200), ("page", 404), ("page", 301)]
    assert lignes[3]["redirection_vers"].endswith("/presentoirs/presentoir-fictif")
    assert all(l["methode"] == "GET" and "duree_ms" in l and "horodatage" in l for l in lignes)


def test_robots_en_erreur_aucune_page_demandee(cx, espace, profil):
    class Robots500(FauxServeur):
        def __call__(self, request):
            if request.url.path == "/robots.txt":
                self.requetes.append((request.method, str(request.url)))
                return httpx.Response(503)
            return super().__call__(request)

    serveur = Robots500()
    with pytest.raises(CollecteRefusee, match="robots"):
        _collecte_redir(cx, espace, profil, serveur, 0, [f"{BASE}/presentoirs/presentoir-fictif"])
    assert len(serveur.requetes) == 1  # seul robots.txt a été demandé
    assert (espace / "collectes" / "redir" / "journal_requetes.jsonl").exists()  # journal écrit malgré l'erreur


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

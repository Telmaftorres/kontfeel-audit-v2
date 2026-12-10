"""Collecte des pages d'un site à partir de ses sitemaps.

Garanties :
- lecture seule : uniquement des requêtes GET, jamais d'envoi de formulaire ;
- double verrou : le profil doit autoriser la collecte (collecte_autorisee = true)
  ET l'appel doit porter une autorisation explicite ;
- politesse : délai minimal entre deux requêtes, respect de robots.txt ;
- le HTML brut est conservé tel quel ; l'extraction est une étape séparée.
"""

from __future__ import annotations

import sqlite3
import time
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .base import maintenant
from .espace import valider_identifiant
from .profil import Profil
from .sitemap import analyser_sitemap
from .stockage import chemin_brut_relatif, ecrire_brut
from .urls import hote, normaliser

MAX_SITEMAPS = 200


class CollecteRefusee(Exception):
    """La collecte n'est pas autorisée ou impossible."""


@dataclass
class BilanCollecte:
    collecte_id: str
    urls_trouvees: int = 0
    pages_enregistrees: int = 0
    erreurs: int = 0
    ignorees_robots: int = 0
    hors_domaine: int = 0
    requetes: int = 0
    avertissements: list[str] = field(default_factory=list)


NATURES = ("standard", "essai", "reference")


def creer_collecte(
    cx: sqlite3.Connection, collecte_id: str, profil: str, origine: str, description: str = "",
    nature: str = "standard",
) -> None:
    valider_identifiant(collecte_id, "Identifiant de collecte")
    if nature not in NATURES:
        raise ValueError(f"Nature de collecte invalide : {nature} (attendu : {', '.join(NATURES)})")
    if cx.execute("SELECT 1 FROM collecte WHERE id = ?", (collecte_id,)).fetchone():
        raise CollecteRefusee(f"La collecte « {collecte_id} » existe déjà : choisissez un autre identifiant.")
    with cx:
        cx.execute(
            "INSERT INTO collecte (id, profil, origine, nature, debut, description, cree_le) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (collecte_id, profil, origine, nature, maintenant(), description, maintenant()),
        )


def enregistrer_page(
    cx: sqlite3.Connection,
    espace: Path,
    collecte_id: str,
    url: str,
    *,
    contenu: bytes | None,
    statut_http: int | None = None,
    type_contenu: str | None = None,
    url_finale: str | None = None,
    recupere_le: str | None = None,
    erreur: str | None = None,
) -> int:
    url_n = normaliser(url)
    fichier = sha = taille = None
    if contenu is not None:
        fichier = chemin_brut_relatif(collecte_id, url_n)
        sha = ecrire_brut(espace, fichier, contenu)
        taille = len(contenu)
    with cx:
        cur = cx.execute(
            "INSERT INTO page (collecte_id, url, url_normalisee, url_finale, statut_http, type_contenu, "
            "recupere_le, fichier_brut, sha256_brut, taille_brut, erreur) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (collecte_id, url, url_n, url_finale, statut_http, type_contenu,
             recupere_le or maintenant(), fichier, sha, taille, erreur),
        )
    return cur.lastrowid


class _Client:
    """Enveloppe GET uniquement, avec délai entre requêtes."""

    def __init__(self, client: httpx.Client, delai: float, attendre: Callable[[float], None]):
        self._client = client
        self._delai = delai
        self._attendre = attendre
        self.requetes = 0

    def get(self, url: str) -> httpx.Response:
        if self.requetes:
            self._attendre(self._delai)
        self.requetes += 1
        return self._client.get(url)


def _robots(client: _Client, profil: Profil) -> urllib.robotparser.RobotFileParser | None:
    if not profil.respecter_robots:
        return None
    base = profil.url_depart or profil.sitemaps[0]
    url = normaliser(str(httpx.URL(base).join("/robots.txt")))
    rp = urllib.robotparser.RobotFileParser(url)
    try:
        r = client.get(url)
    except httpx.HTTPError:
        rp.allow_all = True
        return rp
    if r.status_code in (401, 403):
        rp.disallow_all = True
    elif r.status_code >= 400:
        rp.allow_all = True
    else:
        rp.parse(r.text.splitlines())
    rp.modified()
    return rp


def decouvrir_urls(client: _Client, profil: Profil) -> list[str]:
    a_lire = list(profil.sitemaps)
    vus: set[str] = set()
    urls: list[str] = []
    while a_lire and len(vus) < MAX_SITEMAPS:
        sm = a_lire.pop(0)
        if sm in vus:
            continue
        vus.add(sm)
        r = client.get(sm)
        r.raise_for_status()
        contenu = analyser_sitemap(r.content)
        a_lire.extend(contenu.sous_sitemaps)
        urls.extend(contenu.urls)
    return urls


def collecter(
    cx: sqlite3.Connection,
    espace: Path,
    profil: Profil,
    collecte_id: str,
    *,
    autorisation_explicite: bool,
    client: httpx.Client | None = None,
    limite: int | None = None,
    description: str = "",
    nature: str = "standard",
    urls_imposees: list[str] | None = None,
    attendre: Callable[[float], None] = time.sleep,
) -> BilanCollecte:
    """Collecte les pages des sitemaps du profil, ou seulement `urls_imposees` si fournie
    (échantillon : aucun sitemap n'est alors lu)."""
    if not profil.collecte_autorisee:
        raise CollecteRefusee(
            f"Le profil « {profil.nom} » est verrouillé (collecte_autorisee = false). "
            "Modifiez-le seulement après accord explicite."
        )
    if not autorisation_explicite:
        raise CollecteRefusee("Collecte refusée : l'autorisation explicite n'a pas été donnée.")
    if urls_imposees is None and not profil.sitemaps:
        raise CollecteRefusee("Aucun sitemap n'est défini dans le profil.")
    if urls_imposees is not None and not urls_imposees:
        raise CollecteRefusee("La liste d'URL est vide.")
    if nature not in NATURES:
        raise ValueError(f"Nature de collecte invalide : {nature}")
    valider_identifiant(collecte_id, "Identifiant de collecte")
    if cx.execute("SELECT 1 FROM collecte WHERE id = ?", (collecte_id,)).fetchone():
        raise CollecteRefusee(f"La collecte « {collecte_id} » existe déjà.")

    propre = client is None
    http = client or httpx.Client(
        headers={"User-Agent": profil.agent}, timeout=30.0, follow_redirects=True
    )
    bilan = BilanCollecte(collecte_id)
    try:
        c = _Client(http, profil.delai_secondes, attendre)
        robots = _robots(c, profil)
        brutes = list(urls_imposees) if urls_imposees is not None else decouvrir_urls(c, profil)
        urls, vues = [], set()
        for u in brutes:
            n = normaliser(u)
            if n in vues:
                continue
            vues.add(n)
            if not profil.est_interne(hote(n)):
                bilan.hors_domaine += 1
                continue
            urls.append(u)
        if limite is not None:
            urls = urls[:limite]
        bilan.urls_trouvees = len(urls)

        creer_collecte(cx, collecte_id, profil.nom, "collecte", description, nature)
        for url in urls:
            if robots is not None and not robots.can_fetch(profil.agent, url):
                bilan.ignorees_robots += 1
                continue
            try:
                r = c.get(url)
            except httpx.HTTPError as e:
                enregistrer_page(cx, espace, collecte_id, url, contenu=None, erreur=f"{type(e).__name__}: {e}")
                bilan.erreurs += 1
                continue
            enregistrer_page(
                cx, espace, collecte_id, url,
                contenu=r.content,
                statut_http=r.status_code,
                type_contenu=r.headers.get("content-type"),
                url_finale=str(r.url),
            )
            bilan.pages_enregistrees += 1
            if r.status_code >= 400:
                bilan.erreurs += 1
        with cx:
            cx.execute("UPDATE collecte SET fin = ? WHERE id = ?", (maintenant(), collecte_id))
        bilan.requetes = c.requetes
    finally:
        if propre:
            http.close()
    return bilan

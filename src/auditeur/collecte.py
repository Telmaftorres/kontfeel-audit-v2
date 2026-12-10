"""Collecte des pages d'un site à partir de ses sitemaps.

Garanties :
- lecture seule : uniquement des requêtes GET, jamais d'envoi de formulaire ;
- double verrou : le profil doit autoriser la collecte (collecte_autorisee = true)
  ET l'appel doit porter une autorisation explicite ;
- politesse : délai minimal entre deux requêtes, respect de robots.txt ;
- le HTML brut est conservé tel quel ; l'extraction est une étape séparée.
"""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .base import maintenant
from .espace import ecrire_nouveau_fichier, valider_identifiant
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
    redirections_non_suivies: list[tuple[str, str]] = field(default_factory=list)
    journal: list[dict] = field(default_factory=list)
    fichier_journal: Path | None = None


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
    redirections: list[str] | None = None,
    redirection_vers: str | None = None,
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
            "recupere_le, fichier_brut, sha256_brut, taille_brut, erreur, redirections, redirection_vers) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (collecte_id, url, url_n, url_finale, statut_http, type_contenu,
             recupere_le or maintenant(), fichier, sha, taille, erreur,
             json.dumps(redirections) if redirections else None, redirection_vers),
        )
    return cur.lastrowid


class _Client:
    """Enveloppe GET uniquement : délai entre requêtes, aucune redirection suivie
    implicitement, journal de chaque requête."""

    def __init__(self, client: httpx.Client, delai: float, attendre: Callable[[float], None]):
        self._client = client
        self._delai = delai
        self._attendre = attendre
        self.requetes = 0
        self.journal: list[dict] = []

    def get(self, url: str, role: str) -> httpx.Response:
        if self.requetes:
            self._attendre(self._delai)
        self.requetes += 1
        entree = {"n": self.requetes, "horodatage": maintenant(), "methode": "GET", "role": role, "url": url}
        debut = time.perf_counter()
        try:
            r = self._client.get(url, follow_redirects=False)
        except httpx.HTTPError as e:
            entree.update(duree_ms=round((time.perf_counter() - debut) * 1000), erreur=f"{type(e).__name__}: {e}")
            self.journal.append(entree)
            raise
        entree.update(
            duree_ms=round((time.perf_counter() - debut) * 1000),
            statut=r.status_code,
            type_contenu=r.headers.get("content-type"),
            taille=len(r.content),
        )
        if r.has_redirect_location:
            entree["redirection_vers"] = str(r.url.join(r.headers["location"]))
        self.journal.append(entree)
        return r

    def get_avec_redirections(
        self, url: str, role: str, profil: Profil, max_redirections: int
    ) -> tuple[httpx.Response, list[str]]:
        """Suit au plus `max_redirections` redirections, uniquement vers les domaines du profil."""
        r = self.get(url, role)
        chaine: list[str] = []
        while r.has_redirect_location and len(chaine) < max_redirections:
            cible = str(r.url.join(r.headers["location"]))
            if not profil.est_interne(hote(cible)) or cible in chaine:
                break
            chaine.append(cible)
            r = self.get(cible, "redirection")
        return r, chaine


Conserver = Callable[[str, bytes], None]


def _rien(nom: str, contenu: bytes) -> None:
    return None


def _robots(client: _Client, profil: Profil, max_redirections: int,
            conserver: Conserver = _rien) -> urllib.robotparser.RobotFileParser | None:
    """robots.txt : 4xx → tout autorisé ; 401/403, 5xx, erreur réseau ou redirection
    non suivie → rien autorisé (prudence : aucune page ne sera demandée)."""
    if not profil.respecter_robots:
        return None
    base = profil.url_depart or profil.sitemaps[0]
    url = normaliser(str(httpx.URL(base).join("/robots.txt")))
    rp = urllib.robotparser.RobotFileParser(url)
    try:
        r, _ = client.get_avec_redirections(url, "robots", profil, max_redirections)
    except httpx.HTTPError:
        rp.disallow_all = True
        rp.modified()
        return rp
    if r.status_code in (401, 403) or r.status_code >= 500 or r.has_redirect_location:
        rp.disallow_all = True
    elif r.status_code >= 400:
        rp.allow_all = True
    else:
        conserver("robots.txt", r.content)
        rp.parse(r.text.splitlines())
    rp.modified()
    return rp


def decouvrir_urls(client: _Client, profil: Profil, max_redirections: int,
                   conserver: Conserver = _rien) -> list[str]:
    """URL des sitemaps du profil ; chaque sitemap lu est conservé tel quel (traçabilité de la liste)."""
    a_lire = list(profil.sitemaps)
    vus: set[str] = set()
    urls: list[str] = []
    while a_lire and len(vus) < MAX_SITEMAPS:
        sm = a_lire.pop(0)
        if sm in vus:
            continue
        vus.add(sm)
        r, _ = client.get_avec_redirections(sm, "sitemap", profil, max_redirections)
        r.raise_for_status()
        conserver(f"sitemap_{len(vus):03d}" + (".xml.gz" if r.content[:2] == b"\x1f\x8b" else ".xml"), r.content)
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
    max_redirections: int = 5,
    attendre: Callable[[float], None] = time.sleep,
) -> BilanCollecte:
    """Collecte les pages des sitemaps du profil, ou seulement `urls_imposees` si fournie
    (échantillon : aucun sitemap n'est alors lu).

    Avec max_redirections = 0, aucune redirection n'est suivie : la réponse 3xx et sa
    destination sont enregistrées, sans requête supplémentaire."""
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

    if max_redirections < 0:
        raise ValueError("max_redirections doit être positif ou nul.")

    propre = client is None
    http = client or httpx.Client(headers={"User-Agent": profil.agent}, timeout=30.0)
    bilan = BilanCollecte(collecte_id)
    c = _Client(http, profil.delai_secondes, attendre)
    annexes = espace / "collectes" / collecte_id / "annexes"

    def conserver(nom: str, contenu: bytes) -> None:
        annexes.mkdir(parents=True, exist_ok=True)
        with open(annexes / nom, "xb") as fichier:   # jamais d'écrasement
            fichier.write(contenu)

    try:
        robots = _robots(c, profil, max_redirections, conserver)
        if robots is not None and robots.disallow_all:
            raise CollecteRefusee(
                "robots.txt illisible, redirigé ou interdisant tout : aucune page n'est demandée. "
                "Voir le journal des requêtes."
            )
        brutes = list(urls_imposees) if urls_imposees is not None else decouvrir_urls(c, profil, max_redirections, conserver)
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
                r, chaine = c.get_avec_redirections(url, "page", profil, max_redirections)
            except httpx.HTTPError as e:
                enregistrer_page(cx, espace, collecte_id, url, contenu=None, erreur=f"{type(e).__name__}: {e}")
                bilan.erreurs += 1
                continue
            vers = str(r.url.join(r.headers["location"])) if r.has_redirect_location else None
            enregistrer_page(
                cx, espace, collecte_id, url,
                contenu=r.content,
                statut_http=r.status_code,
                type_contenu=r.headers.get("content-type"),
                url_finale=str(r.url),
                redirections=chaine,
                redirection_vers=vers,
            )
            bilan.pages_enregistrees += 1
            if vers:
                bilan.redirections_non_suivies.append((url, vers))
            if r.status_code >= 400:
                bilan.erreurs += 1
        with cx:
            cx.execute("UPDATE collecte SET fin = ? WHERE id = ?", (maintenant(), collecte_id))
    finally:
        bilan.requetes = c.requetes
        bilan.journal = c.journal
        if c.journal:
            bilan.fichier_journal = ecrire_journal(espace, collecte_id, c.journal)
        if propre:
            http.close()
    return bilan


def ecrire_journal(espace: Path, collecte_id: str, journal: list[dict]) -> Path:
    """Journal des requêtes (une ligne JSON par requête), écrit même en cas d'erreur.
    Un journal existant n'est jamais remplacé : un suffixe numéroté est ajouté."""
    dossier = espace / "collectes" / collecte_id
    cible, n = dossier / "journal_requetes.jsonl", 2
    while cible.exists():
        cible = dossier / f"journal_requetes_{n}.jsonl"
        n += 1
    contenu = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in journal)
    return ecrire_nouveau_fichier(cible, contenu)

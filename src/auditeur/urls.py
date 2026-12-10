"""Normalisation et classement des URL."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit, urlunsplit

PORTS_PAR_DEFAUT = {"http": 80, "https": 443}


def normaliser(url: str) -> str:
    """Clé stable d'une URL : schéma et hôte en minuscules, port par défaut et fragment retirés.

    Le chemin et la requête sont conservés tels quels (une barre finale peut
    désigner une autre ressource côté serveur).
    """
    parties = urlsplit(url.strip())
    schema = parties.scheme.lower()
    hote = (parties.hostname or "").lower()
    port = parties.port
    netloc = hote if port is None or PORTS_PAR_DEFAUT.get(schema) == port else f"{hote}:{port}"
    chemin = parties.path or "/"
    return urlunsplit((schema, netloc, chemin, parties.query, ""))


def hote(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def chemin(url: str) -> str:
    return urlsplit(url).path or "/"


def absolue(base: str, href: str) -> str:
    return normaliser(urljoin(base, href.strip()))


def type_lien(href: str) -> str:
    """web, ancre, mailto, tel, javascript, vide ou autre."""
    h = href.strip().lower()
    if not h:
        return "vide"
    if h.startswith("#"):
        return "ancre"
    for prefixe in ("mailto:", "tel:", "javascript:"):
        if h.startswith(prefixe):
            return prefixe[:-1]
    schema = urlsplit(h).scheme
    return "web" if schema in ("", "http", "https") else "autre"

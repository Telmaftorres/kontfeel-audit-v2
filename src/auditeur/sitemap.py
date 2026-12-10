"""Lecture des sitemaps XML (index et listes d'URL, compressés ou non)."""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


@dataclass
class ContenuSitemap:
    urls: list[str] = field(default_factory=list)
    sous_sitemaps: list[str] = field(default_factory=list)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def analyser_sitemap(contenu: bytes) -> ContenuSitemap:
    """Analyse un <urlset> ou un <sitemapindex>.

    Seuls les <loc> enfants directs de <url> / <sitemap> sont retenus
    (les <image:loc> des extensions d'images sont ignorés).
    """
    if contenu[:2] == b"\x1f\x8b":
        contenu = gzip.decompress(contenu)
    racine = ET.fromstring(contenu)
    resultat = ContenuSitemap()
    cible = resultat.sous_sitemaps if _local(racine.tag) == "sitemapindex" else resultat.urls
    for entree in racine:
        if _local(entree.tag) not in ("url", "sitemap"):
            continue
        for enfant in entree:
            if _local(enfant.tag) == "loc" and enfant.text and enfant.text.strip():
                cible.append(enfant.text.strip())
    return resultat

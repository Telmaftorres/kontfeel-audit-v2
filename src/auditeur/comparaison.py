"""Comparaison de deux collectes, page par page (clé : URL normalisée).

Les compteurs ne portent que sur le contenu éditorial (zones exclues écartées).
"""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .espace import ecrire_nouveau_fichier

CHAMPS = (
    "statut_http", "type_page", "titre", "meta_description", "meta_robots", "canonical", "h1", "nb_h1",
    "nb_mots", "nb_images", "nb_images_sans_alt", "nb_liens_internes", "nb_videos", "sha256_brut",
)

_REQUETE = """
SELECT p.url_normalisee, p.statut_http, p.sha256_brut,
       e.type_page, e.titre, e.meta_description, e.meta_robots, e.canonical, e.h1, e.nb_h1, e.nb_mots,
       (SELECT COUNT(*) FROM image i WHERE i.page_id = p.id AND i.zone_exclue IS NULL) AS nb_images,
       (SELECT COUNT(*) FROM image i WHERE i.page_id = p.id AND i.zone_exclue IS NULL
                                       AND (i.alt_present = 0 OR TRIM(COALESCE(i.alt, '')) = '')) AS nb_images_sans_alt,
       (SELECT COUNT(*) FROM lien l WHERE l.page_id = p.id AND l.zone_exclue IS NULL AND l.interne = 1) AS nb_liens_internes,
       (SELECT COUNT(*) FROM video v WHERE v.page_id = p.id AND v.zone_exclue IS NULL) AS nb_videos
FROM page p LEFT JOIN page_extraite e ON e.page_id = p.id
WHERE p.collecte_id = ?
"""


@dataclass
class Comparaison:
    avant: str
    apres: str
    ajoutees: list[str] = field(default_factory=list)
    supprimees: list[str] = field(default_factory=list)
    modifications: list[tuple[str, str, object, object]] = field(default_factory=list)

    @property
    def pages_modifiees(self) -> int:
        return len({m[0] for m in self.modifications})


def resume_collecte(cx: sqlite3.Connection, collecte_id: str) -> dict[str, dict]:
    if not cx.execute("SELECT 1 FROM collecte WHERE id = ?", (collecte_id,)).fetchone():
        raise ValueError(f"Collecte inconnue : {collecte_id}")
    return {r["url_normalisee"]: dict(r) for r in cx.execute(_REQUETE, (collecte_id,))}


def comparer(cx: sqlite3.Connection, avant: str, apres: str) -> Comparaison:
    a, b = resume_collecte(cx, avant), resume_collecte(cx, apres)
    comp = Comparaison(avant, apres)
    comp.ajoutees = sorted(set(b) - set(a))
    comp.supprimees = sorted(set(a) - set(b))
    for url in sorted(set(a) & set(b)):
        for champ in CHAMPS:
            if a[url][champ] != b[url][champ]:
                comp.modifications.append((url, champ, a[url][champ], b[url][champ]))
    return comp


def _csv(entetes: list[str], lignes: list[tuple]) -> str:
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    w.writerow(entetes)
    w.writerows(lignes)
    return tampon.getvalue()


def exporter(comp: Comparaison, dossier: Path) -> list[Path]:
    """CSV au format Excel français (point-virgule, UTF-8 avec BOM). Ne remplace aucun fichier."""
    fichiers = [
        ecrire_nouveau_fichier(dossier / "pages_ajoutees.csv", _csv(["url"], [(u,) for u in comp.ajoutees]), "utf-8-sig"),
        ecrire_nouveau_fichier(dossier / "pages_supprimees.csv", _csv(["url"], [(u,) for u in comp.supprimees]), "utf-8-sig"),
        ecrire_nouveau_fichier(
            dossier / "modifications.csv",
            _csv(["url", "champ", f"avant ({comp.avant})", f"apres ({comp.apres})"], comp.modifications),
            "utf-8-sig",
        ),
    ]
    return fichiers

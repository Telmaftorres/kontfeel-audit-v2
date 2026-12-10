"""Validation humaine d'une collecte : regroupement des contrôles, enregistrement des avis.

Les contrôles qui suivent une même règle (type de page, fonction des images,
catégorie de zone…) sont regroupés : la règle se valide en une fois pour tous
les éléments ordinaires, tandis que les exceptions restent affichées en tête et
se tranchent une par une.

Chaque avis est inscrit dans la table `validation` (ajout seul ; le plus récent
fait foi). Rien n'est jamais modifié dans les données collectées ou extraites.
"""

from __future__ import annotations

import csv
import hashlib
import io
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .base import maintenant
from .profil import NATURES_IMAGE
from .verification import textes_repetes, verifier_collecte

CHOIX_CONTROLE = ("valide", "rejete", "a_revoir")
CHOIX_OBSERVATION = ("volontaire_ou_sans_objet", "a_examiner", "anomalie_probable")
CHOIX_REPETITION = ("isoler_du_texte_editorial", "garder_dans_le_texte_editorial")
LIBELLES = {
    "valide": "Valider", "rejete": "Rejeter", "a_revoir": "À revoir",
    "volontaire_ou_sans_objet": "Volontaire / sans objet", "a_examiner": "À examiner plus tard",
    "anomalie_probable": "Anomalie probable",
    "isoler_du_texte_editorial": "Isoler (encadré générique)", "garder_dans_le_texte_editorial": "Garder éditorial",
    "photographie": "Photographie réelle", "illustration": "Illustration", "rendu_3d": "Rendu 3D",
    "montage": "Montage", "pictogramme": "Pictogramme", "non_determinee": "Non déterminée",
}
TYPES_CIBLE = ("controle", "zone", "fonction_image", "nature_image", "observation", "repetition", "regle")


@dataclass
class Element:
    type_cible: str
    cible: str            # clé stable
    page: str
    libelle: str
    valeur: str
    detail: str = ""      # texte brut (échappé à l'affichage)
    exception: bool = False
    lien: str = ""        # URL à ouvrir seulement sur clic


@dataclass
class Groupe:
    cle: str
    famille: str
    titre: str
    regle: str
    choix: tuple[str, ...]
    elements: list[Element] = field(default_factory=list)
    choix_groupe: str = "valide"   # valeur appliquée par « valider la règle »


def _cle(*parties: str) -> str:
    return "|".join(parties)


def _empreinte(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]


def construire_groupes(cx: sqlite3.Connection, espace: Path, collecte_id: str) -> list[Groupe]:
    resultats = verifier_collecte(cx, espace, collecte_id)
    groupes: dict[str, Groupe] = {}

    def groupe(cle, famille, titre, regle, choix=CHOIX_CONTROLE, choix_groupe="valide") -> Groupe:
        if cle not in groupes:
            groupes[cle] = Groupe(cle, famille, titre, regle, choix, choix_groupe=choix_groupe)
        return groupes[cle]

    # 1. Contrôles « à vérifier manuellement » et « non vérifiables », regroupés par champ.
    for r in resultats:
        for v in r.verifications:
            if v.champ in ("images_fonctions", "images_nature"):
                continue  # traités élément par élément plus bas
            if v.statut == "a_verifier":
                g = groupe(f"controle:{v.champ}", "Vérifications manuelles", v.libelle,
                           "Même règle pour toutes les pages : la valider confirme les éléments ordinaires ; "
                           "les exceptions (en tête) se tranchent une par une.")
                exception = v.champ != "type_page" or not r.type_page
                g.elements.append(Element("controle", _cle(r.url, v.champ), r.url, v.libelle,
                                          v.extrait, f"{v.source} — {v.commentaire}".strip(" —"), exception, r.url))
            elif v.statut == "non_verifiable":
                g = groupe(f"nonverif:{v.champ}", "Non vérifiables", v.libelle,
                           ("Nécessite un navigateur avec JavaScript. " if v.navigateur else
                            "Ne nécessite pas de navigateur. ")
                           + ("BLOQUE la collecte complète." if v.bloquant else
                              "Ne bloque pas la collecte complète : peut rester non vérifié."))
                g.elements.append(Element("controle", _cle(r.url, v.champ), r.url, v.libelle, v.extrait,
                                          v.commentaire, bool(v.bloquant), r.url))

    # 2. Répartition du texte : une règle par catégorie de zone.
    for s in cx.execute(
            "SELECT p.url, s.ordre, s.categorie, s.libelle, s.analyse_editoriale, s.exclu, s.texte, s.nb_mots "
            "FROM segment s JOIN page p ON p.id = s.page_id WHERE p.collecte_id = ? ORDER BY s.categorie, p.id, s.ordre",
            (collecte_id,)):
        cat = s["categorie"]
        g = groupe(f"zone:{cat}:{s['libelle']}", "Répartition du texte",
                   f"{s['libelle']} ({cat}{', exclue' if s['exclu'] else ''}"
                   f"{', exploitable par l analyse éditoriale' if s['analyse_editoriale'] else ''})",
                   "Ce texte est tenu à part du texte éditorial principal (il reste dans les données). "
                   "Valider confirme que le classement est juste pour toutes les occurrences.")
        g.elements.append(Element("zone", _cle(s["url"], cat, str(s["ordre"])), s["url"],
                                  f"{s['nb_mots']} mots", s["texte"][:160], s["texte"], False, s["url"]))

    # 3. Texte répété sur plusieurs pages (encadré générique resté dans le texte éditorial ?).
    for x in textes_repetes(cx, collecte_id):
        g = groupe("repetition", "Répartition du texte", "Texte identique sur plusieurs pages",
                   "Lignes du texte éditorial présentes à l'identique sur au moins trois pages.",
                   CHOIX_REPETITION, "isoler_du_texte_editorial")
        g.elements.append(Element("repetition", _empreinte(x["ligne"]), f"{len(x['pages'])} pages",
                                  "Ligne répétée", x["ligne"], "\n".join(x["pages"]), True))

    # 4. Images : fonction (règle par fonction) et nature visuelle (élément par élément).
    images = cx.execute(
        "SELECT i.url_absolue, i.fonction, i.alt, i.alt_present, i.zone_exclue, COUNT(*) AS n, MIN(p.url) AS page, "
        "GROUP_CONCAT(DISTINCT p.url) AS pages FROM image i JOIN page p ON p.id = i.page_id "
        "WHERE p.collecte_id = ? AND i.url_absolue IS NOT NULL GROUP BY i.url_absolue, i.fonction "
        "ORDER BY i.fonction, page", (collecte_id,)).fetchall()
    for im in images:
        nom = im["url_absolue"].rsplit("/", 1)[-1]
        alt = (im["alt"] or "").strip() if im["alt_present"] else None
        g = groupe(f"fonction:{im['fonction']}", "Images : fonction", f"Fonction « {im['fonction']} »",
                   "Fonction (emplacement) attribuée par les sélecteurs du profil. Valider confirme la règle ; "
                   "les images non classées sont des exceptions.")
        g.elements.append(Element("fonction_image", _cle(im["url_absolue"], im["fonction"]), im["page"], nom,
                                  im["fonction"], f"ALT : {alt if alt else ('vide' if alt == '' else 'absent')} · "
                                  f"{im['n']} occurrence(s)", im["fonction"] == "non_classee", im["url_absolue"]))
        if im["zone_exclue"]:
            continue
        g = groupe(f"nature:{im['fonction']}", "Images : nature visuelle",
                   f"Nature des images « {im['fonction']} »",
                   "La nature n'est jamais déduite du nom ni de l'emplacement : ouvrez l'image (clic) et qualifiez-la. "
                   "Tant qu'elle n'est pas qualifiée, elle reste « non déterminée ».",
                   NATURES_IMAGE, "")
        g.elements.append(Element("nature_image", im["url_absolue"], im["page"], nom, "non_determinee",
                                  f"ALT : {alt or '—'} · pages : {im['pages']}", True, im["url_absolue"]))

    # 5. Observations provisoires : à qualifier, jamais des anomalies confirmées.
    for r in resultats:
        for o in r.observations:
            g = groupe("observations", "Observations provisoires", "Observations provisoires",
                       "Relevés factuels à qualifier. Aucun constat n'est créé à partir de cette qualification.",
                       CHOIX_OBSERVATION, "")
            g.elements.append(Element("observation", _cle(r.url, _empreinte(o)), r.url, "Observation", o,
                                      "", True, r.url))

    ordre = ("Vérifications manuelles", "Non vérifiables", "Répartition du texte", "Images : fonction",
             "Images : nature visuelle", "Observations provisoires")
    liste = sorted(groupes.values(), key=lambda g: (ordre.index(g.famille), g.titre))
    for g in liste:
        g.elements.sort(key=lambda e: not e.exception)
    return liste


# ───────────── avis ─────────────

def avis_courants(cx: sqlite3.Connection, collecte_id: str) -> dict[tuple[str, str], sqlite3.Row]:
    lignes = cx.execute("SELECT * FROM validation WHERE collecte_id = ? ORDER BY id", (collecte_id,)).fetchall()
    return {(l["type_cible"], l["cible"]): l for l in lignes}


def enregistrer_avis(cx: sqlite3.Connection, collecte_id: str, type_cible: str, cible: str, valeur: str,
                     commentaire: str = "", auteur: str = "") -> None:
    if type_cible not in TYPES_CIBLE:
        raise ValueError(f"Type de cible inconnu : {type_cible}")
    permis = {"nature_image": NATURES_IMAGE, "observation": CHOIX_OBSERVATION,
              "repetition": CHOIX_REPETITION}.get(type_cible, CHOIX_CONTROLE)
    if valeur not in permis:
        raise ValueError(f"Valeur « {valeur} » non permise pour {type_cible}.")
    with cx:
        cx.execute("INSERT INTO validation (collecte_id, type_cible, cible, valeur, commentaire, auteur, cree_le) "
                   "VALUES (?,?,?,?,?,?,?)", (collecte_id, type_cible, cible, valeur, commentaire, auteur, maintenant()))


def valider_regle(cx: sqlite3.Connection, collecte_id: str, g: Groupe, auteur: str = "") -> int:
    """Applique la valeur de la règle aux éléments ordinaires encore sans avis ; les exceptions ne sont pas touchées."""
    if not g.choix_groupe:
        raise ValueError("Ce groupe se tranche élément par élément.")
    deja = avis_courants(cx, collecte_id)
    n = 0
    for e in g.elements:
        if not e.exception and (e.type_cible, e.cible) not in deja:
            enregistrer_avis(cx, collecte_id, e.type_cible, e.cible, g.choix_groupe,
                             f"validé avec la règle « {g.titre} »", auteur)
            n += 1
    enregistrer_avis(cx, collecte_id, "regle", g.cle, "valide", f"{n} élément(s) validé(s) ensemble", auteur)
    return n


def avancement(g: Groupe, avis: dict) -> tuple[int, int]:
    faits = sum(1 for e in g.elements if (e.type_cible, e.cible) in avis
                and not (e.type_cible == "nature_image" and avis[(e.type_cible, e.cible)]["valeur"] == "non_determinee"))
    return faits, len(g.elements)


def exporter_avis(cx: sqlite3.Connection, collecte_id: str) -> str:
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    w.writerow(["type", "cible", "valeur", "commentaire", "auteur", "date"])
    for l in avis_courants(cx, collecte_id).values():
        w.writerow([l["type_cible"], l["cible"], LIBELLES.get(l["valeur"], l["valeur"]), l["commentaire"],
                    l["auteur"], l["cree_le"]])
    return tampon.getvalue()


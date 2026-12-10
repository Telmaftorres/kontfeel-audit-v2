"""Profil d'un site audité : domaines, sitemaps, sélecteurs, exclusions.

Les profils réels vivent dans l'espace de travail privé (profils/<nom>.toml),
jamais dans le dépôt. Un sélecteur vide signifie « non configuré ».
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DELAI_MINIMUM = 0.5  # secondes entre deux requêtes, quel que soit le profil
ZONES_TECHNIQUES = ("script", "style", "noscript", "template", "svg", "iframe", "head")


@dataclass(frozen=True)
class Exclusion:
    libelle: str
    selecteur: str


@dataclass(frozen=True)
class TypePage:
    """Toutes les conditions renseignées doivent être vraies ; la première règle satisfaite l'emporte."""
    nom: str
    motif: re.Pattern[str] | None = None   # sur le chemin de l'URL
    selecteur: str = ""                     # élément présent dans la page
    profondeur_fil: int | None = None       # nombre d'éléments du fil d'Ariane


@dataclass(frozen=True)
class CategorieImage:
    nom: str
    selecteur: str


@dataclass(frozen=True)
class RegleBloc:
    """Bloc répété (ex. carte produit). champs : {nom: "sélecteur" ou "sélecteur@attribut"}."""
    type: str
    selecteur: str
    champs: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class RegleCaracteristiques:
    mode: str            # "lignes", "dl" ou "puces"
    conteneur: str = ""  # mode dl : bloc <dl>
    lignes: str = ""     # modes lignes et puces : un élément par caractéristique
    libelle: str = ""    # mode lignes : sélecteur du libellé dans la ligne
    valeur: str = ""     # mode lignes : sélecteur de la valeur dans la ligne
    separateur: str = ":"  # mode puces : « Libellé : valeur » ; sans séparateur, libellé vide


@dataclass(frozen=True)
class Profil:
    nom: str
    domaines: tuple[str, ...]
    url_depart: str = ""
    description: str = ""
    sitemaps: tuple[str, ...] = ()
    collecte_autorisee: bool = False
    delai_secondes: float = 2.0
    agent: str = "AuditeurSite/0.1"
    respecter_robots: bool = True
    contenu_principal: str = ""
    fil_ariane: str = ""
    caracteristiques: RegleCaracteristiques | None = None
    exclusions: tuple[Exclusion, ...] = ()
    types_page: tuple[TypePage, ...] = ()
    categories_images: tuple[CategorieImage, ...] = ()
    blocs: tuple[RegleBloc, ...] = ()
    motif_probleme: re.Pattern[str] | None = None
    motif_constat: re.Pattern[str] | None = None
    zones_techniques: tuple[str, ...] = field(default=ZONES_TECHNIQUES)

    def est_interne(self, hote: str) -> bool:
        return hote.lower() in self.domaines

    def type_de_page(self, chemin: str, present=lambda selecteur: False, profondeur_fil: int = 0) -> str | None:
        for t in self.types_page:
            if t.motif is not None and not t.motif.search(chemin):
                continue
            if t.selecteur and not present(t.selecteur):
                continue
            if t.profondeur_fil is not None and t.profondeur_fil != profondeur_fil:
                continue
            return t.nom
        return None

    def avertissements(self) -> list[str]:
        """Réglages manquants qui faussent l'analyse sans l'empêcher."""
        alertes = []
        for ex in self.exclusions:
            if not ex.selecteur:
                alertes.append(f"Exclusion « {ex.libelle} » sans sélecteur : son contenu sera compté comme éditorial.")
        if not self.contenu_principal:
            alertes.append("Contenu principal non défini : tout le <body> est analysé.")
        if not self.fil_ariane:
            alertes.append("Fil d'Ariane non défini : seules les données structurées seront utilisées.")
        if self.caracteristiques is None:
            alertes.append("Caractéristiques techniques non configurées : elles ne seront pas extraites.")
        if not self.types_page:
            alertes.append("Aucun type de page défini : les pages ne seront pas classées.")
        if not self.sitemaps:
            alertes.append("Aucun sitemap défini : la collecte est impossible.")
        return alertes


def _motif(valeur: str | None) -> re.Pattern[str] | None:
    return re.compile(valeur) if valeur else None


def profil_depuis_dict(d: dict) -> Profil:
    nom = d.get("nom") or ""
    if not nom:
        raise ValueError("Le profil doit avoir un nom.")
    domaines = tuple(x.strip().lower() for x in d.get("domaines", []) if x.strip())
    if not domaines:
        raise ValueError("Le profil doit lister au moins un domaine.")
    delai = float(d.get("delai_secondes", 2.0))
    if delai < DELAI_MINIMUM:
        raise ValueError(f"delai_secondes doit être d'au moins {DELAI_MINIMUM} s.")
    sel = d.get("selecteurs", {})
    carac = d.get("caracteristiques")
    regle = None
    if carac and carac.get("mode"):
        if carac["mode"] not in ("lignes", "dl", "puces"):
            raise ValueError("caracteristiques.mode doit valoir « lignes », « dl » ou « puces ».")
        regle = RegleCaracteristiques(
            mode=carac["mode"],
            conteneur=carac.get("conteneur", ""),
            lignes=carac.get("lignes", ""),
            libelle=carac.get("libelle", ""),
            valeur=carac.get("valeur", ""),
            separateur=carac.get("separateur", ":") or ":",
        )
    ident = d.get("identifiants", {})
    return Profil(
        nom=nom,
        domaines=domaines,
        url_depart=d.get("url_depart", ""),
        description=d.get("description", ""),
        sitemaps=tuple(d.get("sitemaps", [])),
        collecte_autorisee=bool(d.get("collecte_autorisee", False)),
        delai_secondes=delai,
        agent=d.get("agent", "AuditeurSite/0.1"),
        respecter_robots=bool(d.get("respecter_robots", True)),
        contenu_principal=sel.get("contenu_principal", ""),
        fil_ariane=sel.get("fil_ariane", ""),
        caracteristiques=regle,
        exclusions=tuple(
            Exclusion(libelle=e["libelle"], selecteur=e.get("selecteur", "")) for e in d.get("exclusions", [])
        ),
        types_page=tuple(
            TypePage(
                nom=t["nom"],
                motif=re.compile(t["motif"]) if t.get("motif") else None,
                selecteur=t.get("selecteur", ""),
                profondeur_fil=t.get("profondeur_fil"),
            )
            for t in d.get("types_page", [])
        ),
        categories_images=tuple(
            CategorieImage(nom=c["nom"], selecteur=c["selecteur"]) for c in d.get("categories_images", [])
        ),
        blocs=tuple(
            RegleBloc(type=b["type"], selecteur=b["selecteur"], champs=tuple(b.get("champs", {}).items()))
            for b in d.get("blocs", [])
        ),
        motif_probleme=_motif(ident.get("probleme")),
        motif_constat=_motif(ident.get("constat")),
    )


def charger_profil(chemin: Path) -> Profil:
    with open(chemin, "rb") as f:
        return profil_depuis_dict(tomllib.load(f))


def chemin_profil(espace: Path, nom: str) -> Path:
    return espace / "profils" / f"{nom}.toml"

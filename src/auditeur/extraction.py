"""Extraction des données d'une page à partir de son HTML brut.

L'extraction ne fait aucune requête réseau : elle peut être relancée à tout
moment sur une collecte existante (nouvelles règles, nouveau profil) sans
recollecter le site.

Les éléments situés dans une zone d'exclusion du profil (fenêtre de devis,
avis clients…) sont tout de même relevés, mais marqués (zone_exclue) et tenus
à l'écart du texte éditorial et des compteurs.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from selectolax.lexbor import LexborHTMLParser, LexborNode

from .base import maintenant
from .profil import Profil
from .stockage import lire_brut
from .urls import absolue, chemin, hote, type_lien

VERSION_EXTRACTION = "3"

TITRES = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
HOTES_VIDEO = ("youtube.com", "youtube-nocookie.com", "youtu.be", "vimeo.com", "dailymotion.com")
BLOCS = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "fieldset",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul",
}
MOT = re.compile(r"\w+(?:['’-]\w+)*")


@dataclass
class Titre:
    niveau: int
    texte: str
    zone_exclue: str | None
    contexte: str = "autre"
    zone: str | None = None


@dataclass
class Lien:
    href: str
    url_absolue: str | None
    texte: str
    type_lien: str
    interne: bool | None
    rel: str | None
    zone_exclue: str | None
    contexte: str = "autre"
    zone: str | None = None


@dataclass
class Image:
    src: str | None
    url_absolue: str | None
    alt: str | None
    alt_present: bool
    titre: str | None
    largeur: str | None
    hauteur: str | None
    zone_exclue: str | None
    srcset: str | None = None
    chargement: str = "normal"
    fonction: str = "non_classee"
    contexte: str = "autre"
    zone: str | None = None
    nature: str = "non_determinee"  # jamais déduite : qualifiée par un humain


@dataclass
class Segment:
    """Texte d'une zone de contenu ou d'une exclusion, tenu à part du texte éditorial."""
    categorie: str
    libelle: str
    analyse_editoriale: bool
    exclu: bool
    texte: str
    nb_mots: int = 0


@dataclass
class Bloc:
    type: str
    champs: dict[str, str]
    zone_exclue: str | None


@dataclass
class Video:
    balise: str
    src: str
    url_absolue: str | None
    titre: str | None
    zone_exclue: str | None


@dataclass
class Caracteristique:
    libelle: str
    valeur: str


@dataclass
class DonneeStructuree:
    format: str
    types: list[str]
    contenu: str
    valide: bool


@dataclass
class PageExtraite:
    type_page: str | None = None
    langue: str | None = None
    titre: str | None = None
    meta_description: str | None = None
    meta_robots: str | None = None
    canonical: str | None = None
    og_titre: str | None = None
    og_description: str | None = None
    og_image: str | None = None
    h1: str | None = None
    nb_h1: int = 0
    fil_ariane: list[str] = field(default_factory=list)
    texte_editorial: str = ""
    nb_mots: int = 0
    zones_exclues: dict[str, int] = field(default_factory=dict)
    titres: list[Titre] = field(default_factory=list)
    liens: list[Lien] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)
    videos: list[Video] = field(default_factory=list)
    caracteristiques: list[Caracteristique] = field(default_factory=list)
    donnees_structurees: list[DonneeStructuree] = field(default_factory=list)
    open_graph: dict[str, str] = field(default_factory=dict)
    date_publication: str | None = None
    date_modification: str | None = None
    source_dates: str | None = None
    blocs: list[Bloc] = field(default_factory=list)
    segments: list[Segment] = field(default_factory=list)
    nb_mots_zones: int = 0


# ───────────── outils ─────────────

REPERES = {"nav": "navigation", "aside": "aside", "dialog": "dialogue"}


def contexte_de(n: LexborNode) -> str:
    """Zone de la page : navigation, aside, dialogue (repère le plus proche), sinon
    principal (dans <main>), entete / pied (<header>/<footer> hors <main>), autre."""
    courant = n.parent
    vus: set[str] = set()
    while courant is not None:
        tag = courant.tag
        if tag in REPERES:
            return REPERES[tag]
        vus.add(tag)
        courant = courant.parent
    if "main" in vus:
        return "principal"
    if "header" in vus:
        return "entete"
    if "footer" in vus:
        return "pied"
    return "autre"


def _categorie_heuristique(src: str | None, alt: str | None, classes: str, ctx: str) -> str:
    texte = f"{src or ''} {alt or ''} {classes}".lower()
    if "logo" in texte:
        return "logo"
    if (src or "").lower().endswith(".svg") or (src or "").startswith("data:"):
        return "decoration"
    if ctx in ("navigation", "entete"):
        return "navigation"
    return "non_classee"


SEPARATEURS_FIL = re.compile(r"^[\s›»>/|·•-]*$")

def decoder(contenu: bytes) -> str:
    """Décode le HTML : UTF-8 (avec ou sans BOM), sinon charset déclaré, sinon Windows-1252."""
    try:
        return contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    m = re.search(rb"charset\s*=\s*[\"']?([A-Za-z0-9_-]+)", contenu[:4096])
    if m:
        try:
            return contenu.decode(m.group(1).decode("ascii"), errors="replace")
        except LookupError:
            pass
    return contenu.decode("cp1252", errors="replace")


def _espaces(texte: str | None) -> str:
    return " ".join((texte or "").split())


def _texte(noeud: LexborNode) -> str:
    return _espaces(noeud.text(deep=True, separator=" "))


def _attr(noeud: LexborNode, nom: str) -> str | None:
    v = noeud.attributes.get(nom)
    return v.strip() if isinstance(v, str) else v


def _vide_a_none(v: str | None) -> str | None:
    return v if v else None


def _types_jsonld(donnee) -> list[str]:
    elements = donnee if isinstance(donnee, list) else [donnee]
    a_plat = []
    for e in elements:
        if isinstance(e, dict):
            a_plat.append(e)
            graphe = e.get("@graph")
            if isinstance(graphe, list):
                a_plat.extend(x for x in graphe if isinstance(x, dict))
    types = []
    for e in a_plat:
        t = e.get("@type")
        for x in t if isinstance(t, list) else [t]:
            if isinstance(x, str) and x not in types:
                types.append(x)
    return types


def _chercher_cle(donnee, cle: str) -> str | None:
    """Première valeur textuelle de `cle` dans un JSON-LD (objets, listes, @graph)."""
    pile = [donnee]
    while pile:
        x = pile.pop(0)
        if isinstance(x, dict):
            if isinstance(x.get(cle), str):
                return x[cle]
            pile.extend(x.values())
        elif isinstance(x, list):
            pile.extend(x)
    return None


def _position(valeur) -> float:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return 0.0


def _fil_depuis_jsonld(donnee) -> list[str]:
    elements = list(donnee) if isinstance(donnee, list) else [donnee]
    for e in list(elements):
        if isinstance(e, dict) and isinstance(e.get("@graph"), list):
            elements.extend(e["@graph"])
    for e in elements:
        if isinstance(e, dict) and e.get("@type") == "BreadcrumbList":
            items = sorted(
                (i for i in e.get("itemListElement", []) if isinstance(i, dict)),
                key=lambda i: _position(i.get("position")),
            )
            noms = []
            for i in items:
                nom = i.get("name")
                if not nom and isinstance(i.get("item"), dict):
                    nom = i["item"].get("name")
                if nom:
                    noms.append(_espaces(str(nom)))
            return noms
    return []


# ───────────── extraction ─────────────

def extraire(contenu: bytes, url: str, profil: Profil) -> PageExtraite:
    arbre = LexborHTMLParser(decoder(contenu))
    pe = PageExtraite()

    base_el = arbre.css_first("base[href]")
    base = absolue(url, _attr(base_el, "href") or "") if base_el else url

    # Zones d'exclusion : identifiant mémoire du nœud → libellé de l'exclusion.
    exclus: dict[int, str] = {}
    for ex in profil.exclusions:
        if not ex.selecteur:
            continue
        noeuds = arbre.css(ex.selecteur)
        pe.zones_exclues[ex.libelle] = len(noeuds)
        for n in noeuds:
            exclus.setdefault(n.mem_id, ex.libelle)

    def zone(n: LexborNode) -> str | None:
        courant = n
        while courant is not None:
            libelle = exclus.get(courant.mem_id)
            if libelle:
                return libelle
            courant = courant.parent
        return None

    # Zones de contenu (isolées du texte éditorial, conservées à part) et exclusions.
    marqueurs: dict[int, tuple[str, str, bool, bool]] = {}
    for z in profil.zones:
        for n in arbre.css(z.selecteur):
            marqueurs.setdefault(n.mem_id, (z.categorie, z.libelle, z.analyse_editoriale, False))
    for ex in profil.exclusions:
        if ex.selecteur:
            for n in arbre.css(ex.selecteur):
                marqueurs[n.mem_id] = ("exclusion", ex.libelle, False, True)

    def le_plus_proche(n: LexborNode, table: dict):
        courant = n
        while courant is not None:
            v = table.get(courant.mem_id)
            if v is not None:
                return v
            courant = courant.parent
        return None

    zones_contenu = {k: v[0] for k, v in marqueurs.items() if not v[3]}

    def zone_de(n: LexborNode) -> str | None:
        return le_plus_proche(n, zones_contenu)

    # Fonctions d'images du profil : l'image elle-même ou un ancêtre doit correspondre.
    fonctions: dict[int, str] = {}
    for regle_img in profil.fonctions_images:
        for n in arbre.css(regle_img.selecteur):
            fonctions.setdefault(n.mem_id, regle_img.nom)

    def fonction(n: LexborNode) -> str | None:
        return le_plus_proche(n, fonctions)

    # En-tête
    if arbre.root is not None:
        pe.langue = _vide_a_none(_attr(arbre.root, "lang"))
    t = arbre.css_first("title")
    pe.titre = _texte(t) if t else None
    metas: dict[str, str] = {}
    for m in arbre.css("meta"):
        cle = (_attr(m, "name") or _attr(m, "property") or "").lower()
        if cle and cle not in metas:
            metas[cle] = _espaces(_attr(m, "content"))
    pe.meta_description = metas.get("description")
    pe.meta_robots = metas.get("robots")
    pe.og_titre = metas.get("og:title")
    pe.og_description = metas.get("og:description")
    pe.og_image = metas.get("og:image")
    pe.open_graph = {k: v for k, v in metas.items() if k.startswith("og:")}
    for l in arbre.css("link[rel]"):
        if "canonical" in (_attr(l, "rel") or "").lower().split() and _attr(l, "href"):
            pe.canonical = absolue(base, _attr(l, "href"))
            break

    # Parcours unique, dans l'ordre du document
    for n in arbre.root.traverse() if arbre.root is not None else []:
        tag = n.tag
        if tag in TITRES:
            pe.titres.append(Titre(TITRES[tag], _texte(n), zone(n), contexte_de(n), zone_de(n)))
        elif tag == "a" and "href" in n.attributes:
            href = _attr(n, "href") or ""
            tl = type_lien(href)
            abs_ = absolue(base, href) if tl == "web" else None
            texte = _texte(n) or _attr(n, "aria-label") or _attr(n, "title") or ""
            if not texte:
                img = n.css_first("img[alt]")
                texte = _attr(img, "alt") or "" if img else ""
            pe.liens.append(Lien(
                href=href, url_absolue=abs_, texte=texte, type_lien=tl,
                interne=profil.est_interne(hote(abs_)) if abs_ else None,
                rel=_vide_a_none(_attr(n, "rel")), zone_exclue=zone(n), contexte=contexte_de(n), zone=zone_de(n),
            ))
        elif tag == "a" and any(k.startswith("data-") and "astro-cid" not in k for k in n.attributes):
            # Lien sans href (URL encodée, ouverte par script) : relevé, sans décodage.
            pe.liens.append(Lien(
                href="", url_absolue=None, texte=_texte(n) or _attr(n, "aria-label") or "", type_lien="sans_href",
                interne=None, rel=None, zone_exclue=zone(n), contexte=contexte_de(n), zone=zone_de(n),
            ))
        elif tag == "img":
            src = _attr(n, "src")
            chargement = "differe-attribut" if (_attr(n, "loading") or "").lower() == "lazy" else "normal"
            if not src or src.startswith("data:"):
                differe = next(
                    (_attr(n, a) for a in ("data-src", "data-lazy-src", "data-original") if _attr(n, a)),
                    None,
                )
                if differe:
                    src, chargement = differe, "differe-script"
            srcset = _attr(n, "srcset") or _attr(n, "data-srcset")
            if not src and srcset:
                src = srcset.split(",")[0].strip().split(" ")[0]
            present = "alt" in n.attributes
            alt = (_attr(n, "alt") or "") if present else None
            ctx = contexte_de(n)
            pe.images.append(Image(
                src=src or None,
                url_absolue=absolue(base, src) if src and not src.startswith("data:") else None,
                alt=alt,
                alt_present=present,
                titre=_vide_a_none(_attr(n, "title")),
                largeur=_vide_a_none(_attr(n, "width")),
                hauteur=_vide_a_none(_attr(n, "height")),
                zone_exclue=zone(n),
                srcset=_vide_a_none(srcset),
                chargement=chargement,
                fonction=fonction(n) or _categorie_heuristique(src, alt, _attr(n, "class") or "", ctx),
                contexte=ctx,
                zone=zone_de(n),
            ))
        elif tag == "video":
            src = _attr(n, "src")
            if not src:
                source = n.css_first("source[src]")
                src = _attr(source, "src") if source else None
            if src:
                pe.videos.append(Video("video", src, absolue(base, src), _vide_a_none(_attr(n, "title")), zone(n)))
        elif tag == "iframe":
            src = _attr(n, "src") or _attr(n, "data-src")
            if src:
                abs_ = absolue(base, src)
                h = hote(abs_)
                if any(h == v or h.endswith("." + v) for v in HOTES_VIDEO):
                    pe.videos.append(Video("iframe", src, abs_, _vide_a_none(_attr(n, "title")), zone(n)))

    editoriaux = [t for t in pe.titres if t.niveau == 1 and t.zone_exclue is None]
    pe.nb_h1 = len(editoriaux)
    pe.h1 = editoriaux[0].texte if editoriaux else None

    # Données structurées
    dates_jsonld: dict[str, str] = {}
    for s in arbre.css('script[type="application/ld+json"]'):
        brut = (s.text(deep=True) or "").strip()
        try:
            donnee = json.loads(brut)
            pe.donnees_structurees.append(DonneeStructuree("json-ld", _types_jsonld(donnee), brut, True))
            if not pe.fil_ariane:
                pe.fil_ariane = _fil_depuis_jsonld(donnee)
            for cle in ("datePublished", "dateModified"):
                valeur = _chercher_cle(donnee, cle)
                if valeur and cle not in dates_jsonld:
                    dates_jsonld[cle] = valeur
        except json.JSONDecodeError:
            pe.donnees_structurees.append(DonneeStructuree("json-ld", [], brut, False))

    # Dates : données structurées, puis balises meta article:*, puis <time datetime>
    if dates_jsonld:
        pe.date_publication = dates_jsonld.get("datePublished")
        pe.date_modification = dates_jsonld.get("dateModified")
        pe.source_dates = "json-ld"
    elif metas.get("article:published_time") or metas.get("article:modified_time"):
        pe.date_publication = metas.get("article:published_time")
        pe.date_modification = metas.get("article:modified_time")
        pe.source_dates = "meta"
    else:
        temps = arbre.css_first("main time[datetime]") or arbre.css_first("time[datetime]")
        if temps is not None:
            pe.date_publication = _attr(temps, "datetime")
            pe.source_dates = "time"

    # Fil d'Ariane : le sélecteur du profil prime sur les données structurées
    if profil.fil_ariane:
        fil = [_texte(n) for n in arbre.css(profil.fil_ariane)]
        fil = [x for x in fil if x and not SEPARATEURS_FIL.match(x)]
        if fil:
            pe.fil_ariane = fil

    # Type de page (après le fil d'Ariane, dont la profondeur peut servir de critère)
    pe.type_page = profil.type_de_page(
        chemin(url), lambda s: arbre.css_first(s) is not None, len(pe.fil_ariane)
    )

    # Blocs répétés (ex. cartes produits)
    for regle in profil.blocs:
        for noeud in arbre.css(regle.selecteur):
            champs: dict[str, str] = {}
            for nom_champ, spec in regle.champs:
                sel, _, attribut = spec.partition("@")
                cible = noeud.css_first(sel) if sel else noeud
                if cible is None:
                    continue
                valeur = _attr(cible, attribut) if attribut else _texte(cible)
                if valeur:
                    champs[nom_champ] = absolue(base, valeur) if attribut in ("href", "src", "data-src") else valeur
            pe.blocs.append(Bloc(regle.type, champs, zone(noeud)))

    # Caractéristiques techniques
    regle = profil.caracteristiques
    if regle and regle.mode == "lignes" and regle.lignes:
        for ligne in arbre.css(regle.lignes):
            lib = ligne.css_first(regle.libelle) if regle.libelle else None
            val = ligne.css_first(regle.valeur) if regle.valeur else None
            if lib is not None and val is not None:
                pe.caracteristiques.append(Caracteristique(_texte(lib), _texte(val)))
    elif regle and regle.mode == "puces" and regle.lignes:
        for puce in arbre.css(regle.lignes):
            if zone(puce):
                continue
            texte = _texte(puce)
            if not texte:
                continue
            libelle, sep, valeur = texte.partition(regle.separateur)
            if sep and libelle.strip() and valeur.strip():
                pe.caracteristiques.append(Caracteristique(libelle.strip(), valeur.strip()))
            else:
                pe.caracteristiques.append(Caracteristique("", texte))
    elif regle and regle.mode == "dl" and regle.conteneur:
        for bloc in arbre.css(regle.conteneur):
            libelle = None
            for enfant in bloc.iter():
                if enfant.tag == "dt":
                    libelle = _texte(enfant)
                elif enfant.tag == "dd" and libelle is not None:
                    pe.caracteristiques.append(Caracteristique(libelle, _texte(enfant)))

    # Texte éditorial
    if profil.contenu_principal:
        racines = arbre.css(profil.contenu_principal)
    else:
        racines = [arbre.body] if arbre.body is not None else []
    morceaux = []
    for r in racines:
        texte, segments = _decouper_texte(r, marqueurs, set(profil.zones_techniques))
        morceaux.append(texte)
        pe.segments.extend(segments)
    pe.texte_editorial = "\n".join(m for m in morceaux if m)
    pe.nb_mots = len(MOT.findall(pe.texte_editorial))
    pe.nb_mots_zones = sum(s.nb_mots for s in pe.segments)
    return pe


def _lignes(morceaux: list[str]) -> str:
    lignes = (_espaces(l) for l in "".join(morceaux).split("\n"))
    return "\n".join(l for l in lignes if l)


def _decouper_texte(racine: LexborNode, marqueurs: dict[int, tuple[str, str, bool, bool]],
                    techniques: set[str]) -> tuple[str, list[Segment]]:
    """Répartit le texte de la racine entre le texte éditorial et les segments
    (zones de contenu, exclusions), un bloc par ligne. Rien n'est perdu :
    texte éditorial + segments = tout le texte hors zones techniques.
    Une zone imbriquée dans une exclusion reste exclue."""
    tampons: list[list[str]] = [[]]           # 0 : texte éditorial
    infos: list[tuple[str, str, bool, bool] | None] = [None]
    pile: list[tuple[LexborNode | str, int]] = [(racine, 0)]
    while pile:
        n, idx = pile.pop()
        if isinstance(n, str):
            tampons[idx].append(n)
            continue
        m = marqueurs.get(n.mem_id)
        courant = infos[idx]
        if m is not None and not (courant is not None and courant[3] and not m[3]):
            tampons[idx].append("\n")
            infos.append(m)
            tampons.append([])
            idx = len(tampons) - 1
        tag = n.tag
        if tag == "-text":
            tampons[idx].append(n.text_content or "")
            continue
        if tag.startswith("-") or tag in techniques:
            continue
        enfants = []
        enfant = n.child
        while enfant is not None:
            enfants.append(enfant)
            enfant = enfant.next
        if tag in BLOCS:
            pile.append(("\n", idx))
        pile.extend((e, idx) for e in reversed(enfants))
        if tag in BLOCS:
            pile.append(("\n", idx))
    segments = []
    for info, tampon in zip(infos[1:], tampons[1:]):
        texte = _lignes(tampon)
        if texte:
            segments.append(Segment(info[0], info[1], info[2], info[3], texte, len(MOT.findall(texte))))
    return _lignes(tampons[0]), segments


# ───────────── enregistrement ─────────────

TABLES_EXTRACTION = ("titre", "lien", "image", "video", "caracteristique", "donnee_structuree", "bloc",
                     "segment", "page_extraite")


def enregistrer_extraction(cx: sqlite3.Connection, page_id: int, pe: PageExtraite) -> None:
    """Remplace l'extraction d'une page (le HTML brut, lui, n'est jamais touché)."""
    with cx:
        for table in TABLES_EXTRACTION:
            cx.execute(f"DELETE FROM {table} WHERE page_id = ?", (page_id,))
        cx.execute(
            "INSERT INTO page_extraite (page_id, version_extraction, extrait_le, type_page, langue, titre, "
            "meta_description, meta_robots, canonical, og_titre, og_description, og_image, h1, nb_h1, "
            "fil_ariane, texte_editorial, nb_mots, zones_exclues, date_publication, date_modification, "
            "source_dates, open_graph, nb_mots_zones) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (page_id, VERSION_EXTRACTION, maintenant(), pe.type_page, pe.langue, pe.titre,
             pe.meta_description, pe.meta_robots, pe.canonical, pe.og_titre, pe.og_description,
             pe.og_image, pe.h1, pe.nb_h1, json.dumps(pe.fil_ariane, ensure_ascii=False),
             pe.texte_editorial, pe.nb_mots, json.dumps(pe.zones_exclues, ensure_ascii=False),
             pe.date_publication, pe.date_modification, pe.source_dates,
             json.dumps(pe.open_graph, ensure_ascii=False), pe.nb_mots_zones),
        )
        cx.executemany(
            "INSERT INTO segment (page_id, ordre, categorie, libelle, analyse_editoriale, exclu, texte, nb_mots) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(page_id, i, s.categorie, s.libelle, int(s.analyse_editoriale), int(s.exclu), s.texte, s.nb_mots)
             for i, s in enumerate(pe.segments)],
        )
        cx.executemany(
            "INSERT INTO titre (page_id, ordre, niveau, texte, zone_exclue, contexte, zone) VALUES (?,?,?,?,?,?,?)",
            [(page_id, i, t.niveau, t.texte, t.zone_exclue, t.contexte, t.zone) for i, t in enumerate(pe.titres)],
        )
        cx.executemany(
            "INSERT INTO lien (page_id, ordre, href, url_absolue, texte, type_lien, interne, rel, zone_exclue, "
            "contexte, zone) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(page_id, i, l.href, l.url_absolue, l.texte, l.type_lien,
              None if l.interne is None else int(l.interne), l.rel, l.zone_exclue, l.contexte, l.zone)
             for i, l in enumerate(pe.liens)],
        )
        cx.executemany(
            "INSERT INTO image (page_id, ordre, src, url_absolue, alt, alt_present, titre, largeur, hauteur, "
            "zone_exclue, srcset, chargement, fonction, contexte, zone, nature) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(page_id, i, im.src, im.url_absolue, im.alt, int(im.alt_present), im.titre, im.largeur,
              im.hauteur, im.zone_exclue, im.srcset, im.chargement, im.fonction, im.contexte, im.zone, im.nature)
             for i, im in enumerate(pe.images)],
        )
        cx.executemany(
            "INSERT INTO bloc (page_id, ordre, type, champs, zone_exclue) VALUES (?,?,?,?,?)",
            [(page_id, i, b.type, json.dumps(b.champs, ensure_ascii=False), b.zone_exclue)
             for i, b in enumerate(pe.blocs)],
        )
        cx.executemany(
            "INSERT INTO video (page_id, ordre, balise, src, url_absolue, titre, zone_exclue) VALUES (?,?,?,?,?,?,?)",
            [(page_id, i, v.balise, v.src, v.url_absolue, v.titre, v.zone_exclue) for i, v in enumerate(pe.videos)],
        )
        cx.executemany(
            "INSERT INTO caracteristique (page_id, ordre, libelle, valeur) VALUES (?,?,?,?)",
            [(page_id, i, c.libelle, c.valeur) for i, c in enumerate(pe.caracteristiques)],
        )
        cx.executemany(
            "INSERT INTO donnee_structuree (page_id, ordre, format, types, contenu, valide) VALUES (?,?,?,?,?,?)",
            [(page_id, i, d.format, json.dumps(d.types, ensure_ascii=False), d.contenu, int(d.valide))
             for i, d in enumerate(pe.donnees_structurees)],
        )


@dataclass
class BilanExtraction:
    pages_extraites: int = 0
    pages_ignorees: int = 0
    erreurs: list[str] = field(default_factory=list)


def extraire_collecte(cx: sqlite3.Connection, espace: Path, collecte_id: str, profil: Profil) -> BilanExtraction:
    bilan = BilanExtraction()
    pages = cx.execute(
        "SELECT id, url, url_finale, statut_http, type_contenu, fichier_brut FROM page WHERE collecte_id = ? ORDER BY id",
        (collecte_id,),
    ).fetchall()
    for p in pages:
        html = (p["type_contenu"] or "text/html").lower().startswith(("text/html", "application/xhtml"))
        ok = p["statut_http"] is None or 200 <= p["statut_http"] < 300
        if not p["fichier_brut"] or not html or not ok:
            bilan.pages_ignorees += 1
            continue
        try:
            pe = extraire(lire_brut(espace, p["fichier_brut"]), p["url_finale"] or p["url"], profil)
            enregistrer_extraction(cx, p["id"], pe)
            bilan.pages_extraites += 1
        except Exception as e:  # une page défectueuse ne doit pas bloquer la collecte entière
            bilan.erreurs.append(f"{p['url']} : {type(e).__name__}: {e}")
    return bilan

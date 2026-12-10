"""Vérification croisée de l'extraction contre le HTML brut.

Chaque page extraite est relue avec un second analyseur, indépendant du
moteur d'extraction (html.parser de la bibliothèque standard Python, au lieu
de Lexbor). Pour chaque champ, la valeur extraite est confrontée à ce que
contient réellement le HTML source, et reçoit un statut :

- conforme        : conforme au HTML source ;
- incorrect       : incorrectement extrait (erreur du moteur ou du profil) ;
- absent_source   : l'élément n'existe pas dans le HTML source ;
- non_verifiable  : impossible à confirmer à partir du seul HTML brut
                    (rendu JavaScript, emplacement visuel…) ;
- a_verifier      : la machine ne peut pas trancher, un humain doit regarder.

Aucune requête réseau : seul le HTML brut déjà stocké est relu. Le rapport
HTML produit ne charge aucune ressource du site (images indiquées par lien).
"""

from __future__ import annotations

import csv
import html
import io
import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from .espace import ecrire_nouveau_fichier
from .stockage import lire_brut
from .urls import absolue, hote

STATUTS = {
    "conforme": "Conforme au HTML source",
    "incorrect": "Incorrectement extrait",
    "absent_source": "Absent dans la source",
    "non_verifiable": "Non vérifiable",
    "a_verifier": "À vérifier manuellement",
}
ORDRE_STATUTS = tuple(STATUTS)

HOTES_VIDEO = ("youtube.com", "youtube-nocookie.com", "youtu.be", "vimeo.com", "dailymotion.com")
# Découpage en lignes du texte source (défini ici, indépendamment du moteur d'extraction).
BLOCS_SOURCE = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "fieldset",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul",
}
MASQUES = {"script", "style", "noscript", "template", "svg", "iframe"}
VIDES = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
MOT = re.compile(r"\w+(?:['’-]\w+)*")


def _esp(t: str | None) -> str:
    return " ".join((t or "").split())


def _compact(t: str | None) -> str:
    """Forme de comparaison insensible aux espaces (les deux analyseurs ne placent
    pas les espaces de la même façon entre éléments en ligne)."""
    return re.sub(r"\s+", "", t or "")


# ───────────── relevé indépendant ─────────────

@dataclass
class ReleveSource:
    titre: str | None = None
    metas: dict[str, str] = field(default_factory=dict)
    canonical: str | None = None
    titres: list[tuple[int, str]] = field(default_factory=list)
    images: list[dict] = field(default_factory=list)
    liens: list[str] = field(default_factory=list)
    iframes: list[dict] = field(default_factory=list)
    videos: list[str] = field(default_factory=list)
    temps: list[str] = field(default_factory=list)
    jsonld: list[str] = field(default_factory=list)
    scripts_externes: int = 0
    gabarits: int = 0
    elements_personnalises: int = 0
    lignes_main: list[str] = field(default_factory=list)
    texte_page: str = ""
    liens_sans_href: int = 0          # <a> sans href portant des attributs data-*
    perso_main: int = 0               # éléments personnalisés (balise-avec-tiret) dans <main>
    gabarits_main: int = 0            # <template> dans <main>
    lignes_hors_main: list[str] = field(default_factory=list)  # texte du <body> hors main, header, footer, nav, dialog


class _Releveur(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.r = ReleveSource()
        self._ouverts: dict[str, int] = {}
        self._titre_doc: list[str] | None = None
        self._titre: tuple[int, list[str]] | None = None
        self._script: tuple[str, list[str]] | None = None
        self._main: list[str] = []
        self._page: list[str] = []
        self._hors: list[str] = []
        self._libelles: list[str] = []   # aria-label / title des <a> et <button> ouverts

    def _dans(self, tag: str) -> bool:
        return self._ouverts.get(tag, 0) > 0

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag not in VIDES:
            self._ouverts[tag] = self._ouverts.get(tag, 0) + 1
        if "-" in tag:
            self.r.elements_personnalises += 1
            if self._dans("main"):
                self.r.perso_main += 1
        if tag in ("a", "button"):
            self._libelles.append(a.get("aria-label") or a.get("title") or "")
        noscript = self._dans("noscript")
        if tag == "title" and self.r.titre is None and not self._dans("svg"):
            self._titre_doc = []
        elif tag == "meta":
            cle = (a.get("name") or a.get("property") or "").lower()
            if cle and cle not in self.r.metas:
                self.r.metas[cle] = _esp(a.get("content"))
        elif tag == "link":
            if "canonical" in (a.get("rel") or "").lower().split() and self.r.canonical is None and a.get("href"):
                self.r.canonical = a["href"].strip()
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._titre = (int(tag[1]), [])
        elif tag == "img":
            self.r.images.append({**a, "_noscript": noscript,
                                  "_libelle_parent": next((x for x in reversed(self._libelles) if x), "")})
        elif tag == "a" and "href" in a:
            self.r.liens.append(a["href"].strip())
        elif tag == "a" and any(k.startswith("data-") and "astro-cid" not in k for k in a):
            self.r.liens_sans_href += 1
        elif tag == "iframe":
            self.r.iframes.append({**a, "_noscript": noscript})
        elif tag == "video":
            self.r.videos.append(a.get("src", ""))
        elif tag == "source" and self._dans("video") and a.get("src") and self.r.videos and not self.r.videos[-1]:
            self.r.videos[-1] = a["src"]
        elif tag == "time" and a.get("datetime"):
            self.r.temps.append(a["datetime"].strip())
        elif tag == "template":
            self.r.gabarits += 1
            if self._dans("main"):
                self.r.gabarits_main += 1
        elif tag == "script":
            if a.get("src"):
                self.r.scripts_externes += 1
            self._script = ((a.get("type") or "").lower(), [])
        if tag in BLOCS_SOURCE:
            self._saut()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VIDES:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self._ouverts.get(tag, 0) > 0:
            self._ouverts[tag] -= 1
        if tag in ("a", "button") and self._libelles:
            self._libelles.pop()
        if tag == "title" and self._titre_doc is not None:
            self.r.titre = _esp("".join(self._titre_doc))
            self._titre_doc = None
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._titre and self._titre[0] == int(tag[1]):
            self.r.titres.append((self._titre[0], _esp(" ".join(self._titre[1]))))
            self._titre = None
        elif tag == "script" and self._script is not None:
            if self._script[0] == "application/ld+json":
                self.r.jsonld.append("".join(self._script[1]).strip())
            self._script = None
        if tag in BLOCS_SOURCE:
            self._saut()

    def _hors_principal(self) -> bool:
        return self._dans("body") and not any(self._dans(t) for t in ("main", "header", "footer", "nav", "dialog"))

    def _saut(self) -> None:
        if self._dans("main"):
            self._main.append("\n")
        elif self._hors_principal():
            self._hors.append("\n")

    def handle_data(self, data):
        if self._script is not None:
            self._script[1].append(data)
            return
        if self._titre_doc is not None:
            self._titre_doc.append(data)
            return
        if any(self._dans(t) for t in MASQUES) or self._dans("head"):
            return
        if self._titre is not None:
            self._titre[1].append(data)
        self._page.append(data)
        if self._dans("main"):
            self._main.append(data)
        elif self._hors_principal():
            self._hors.append(data)

    def terminer(self) -> ReleveSource:
        self.close()
        lignes = (_esp(l) for l in "".join(self._main).split("\n"))
        self.r.lignes_main = [l for l in lignes if l]
        self.r.lignes_hors_main = [l for l in (_esp(x) for x in "".join(self._hors).split("\n")) if l]
        self.r.texte_page = _esp(" ".join(self._page))
        return self.r


def relever(contenu: bytes) -> ReleveSource:
    from .extraction import decoder  # seul le décodage des octets est partagé

    p = _Releveur()
    p.feed(decoder(contenu))
    return p.terminer()


# ───────────── vérifications ─────────────

@dataclass
class Verification:
    champ: str
    libelle: str
    statut: str
    extrait: str
    source: str
    commentaire: str = ""
    navigateur: bool | None = None   # non vérifiable : un navigateur avec JavaScript serait-il nécessaire ?
    bloquant: bool | None = None     # non vérifiable : empêche-t-il une collecte complète ?


@dataclass
class ResultatPage:
    url: str
    type_page: str | None
    verifications: list[Verification] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)  # provisoires, jamais des anomalies confirmées
    details: dict[str, str] = field(default_factory=dict)  # fragments HTML déjà échappés


def _court(t: str | None, n: int = 160) -> str:
    t = _esp(t)
    return t if len(t) <= n else t[: n - 1] + "…"


def _comparer_texte(champ, libelle, extrait, source, absent_ok_comment="") -> Verification:
    if source is None or source == "":
        if not extrait:
            return Verification(champ, libelle, "absent_source", "(rien)", "(absent)", absent_ok_comment)
        return Verification(champ, libelle, "incorrect", _court(extrait), "(absent)",
                            "Valeur extraite alors que la source n'en contient pas.")
    if _compact(extrait) == _compact(source):
        return Verification(champ, libelle, "conforme", _court(extrait), _court(source))
    return Verification(champ, libelle, "incorrect", _court(extrait) or "(rien)", _court(source))


def _alt_etat(present: bool, alt: str | None) -> str:
    if not present:
        return "absent"
    return "renseigné" if (alt or "").strip() else "vide"


def _jsonld_valides(blocs: list[str]) -> list:
    sortie = []
    for b in blocs:
        try:
            sortie.append(json.loads(b))
        except json.JSONDecodeError:
            sortie.append(None)
    return sortie


def _cles(donnee, cle: str) -> list[str]:
    trouves, pile = [], [donnee]
    while pile:
        x = pile.pop()
        if isinstance(x, dict):
            if isinstance(x.get(cle), str):
                trouves.append(x[cle])
            pile.extend(x.values())
        elif isinstance(x, list):
            pile.extend(x)
    return trouves


def _fil_jsonld(donnees) -> list[str]:
    pile = list(donnees)
    while pile:
        x = pile.pop(0)
        if isinstance(x, dict):
            if x.get("@type") == "BreadcrumbList":
                items = [i for i in x.get("itemListElement", []) if isinstance(i, dict)]
                items.sort(key=lambda i: float(i.get("position") or 0))
                return [_esp(str(i.get("name") or (i.get("item") or {}).get("name") or ""))
                        for i in items if isinstance(i.get("item", {}), (dict, str))]
            pile.extend(x.values())
        elif isinstance(x, list):
            pile.extend(x)
    return []


def verifier_page(cx: sqlite3.Connection, espace: Path, page: sqlite3.Row,
                  types_avec_caracteristiques: tuple[str, ...] = ("produit",)) -> ResultatPage:
    pid, url = page["id"], page["url_finale"] or page["url"]
    e = cx.execute("SELECT * FROM page_extraite WHERE page_id = ?", (pid,)).fetchone()
    res = ResultatPage(page["url"], e["type_page"] if e else None)
    if e is None:
        res.verifications.append(Verification("extraction", "Extraction", "incorrect", "(page non extraite)", ""))
        return res
    src = relever(lire_brut(espace, page["fichier_brut"]))

    def lignes(table, colonnes):
        return cx.execute(f"SELECT {colonnes} FROM {table} WHERE page_id = ? ORDER BY ordre", (pid,)).fetchall()

    titres = lignes("titre", "niveau, texte, zone_exclue, contexte, zone")
    liens = lignes("lien", "href, url_absolue, texte, type_lien, interne, zone_exclue, contexte, zone")
    images = lignes("image", "src, url_absolue, alt, alt_present, srcset, chargement, fonction, nature, contexte, "
                             "zone_exclue, zone")
    segments = lignes("segment", "categorie, libelle, analyse_editoriale, exclu, texte, nb_mots")
    videos = lignes("video", "balise, src, url_absolue, zone_exclue")
    carac = lignes("caracteristique", "libelle, valeur")
    ds = lignes("donnee_structuree", "types, valide")
    blocs = lignes("bloc", "type, champs, zone_exclue")
    V = res.verifications.append

    # En-tête
    V(_comparer_texte("titre", "Balise title", e["titre"], src.titre))
    V(_comparer_texte("meta_description", "Méta-description", e["meta_description"], src.metas.get("description")))
    canon_src = absolue(url, src.canonical) if src.canonical else None
    V(_comparer_texte("canonical", "URL canonique", e["canonical"], canon_src))
    V(_comparer_texte("meta_robots", "Méta robots", e["meta_robots"], src.metas.get("robots"),
                      "Aucune balise meta robots : la page est indexable par défaut."))
    og_src = {k: v for k, v in src.metas.items() if k.startswith("og:")}
    og_ext = json.loads(e["open_graph"] or "{}")
    if not og_src:
        V(Verification("open_graph", "Open Graph", "absent_source" if not og_ext else "incorrect",
                       ", ".join(og_ext) or "(rien)", "(aucune balise og:)"))
    else:
        diff = sorted(k for k in set(og_src) | set(og_ext) if _compact(og_src.get(k)) != _compact(og_ext.get(k)))
        V(Verification("open_graph", "Open Graph", "incorrect" if diff else "conforme",
                       f"{len(og_ext)} balises", f"{len(og_src)} balises : {', '.join(sorted(og_src))}",
                       f"Différences : {', '.join(diff)}" if diff else ""))

    # Titres H1–H6 (ordre du document)
    seq_ext = [(t["niveau"], _compact(t["texte"])) for t in titres]
    seq_src = [(n, _compact(t)) for n, t in src.titres]
    resume_titres = " · ".join(f"H{n}" for n, _ in src.titres[:25]) + (" …" if len(src.titres) > 25 else "")
    if not seq_src:
        V(Verification("titres", "Titres H1 à H6 (ordre)", "absent_source" if not seq_ext else "incorrect",
                       f"{len(seq_ext)} titres", "(aucun titre)"))
    elif seq_ext == seq_src:
        V(Verification("titres", "Titres H1 à H6 (ordre)", "conforme", f"{len(seq_ext)} titres, même ordre",
                       resume_titres))
    else:
        i = next((k for k, (a, b) in enumerate(zip(seq_ext, seq_src)) if a != b), min(len(seq_ext), len(seq_src)))
        V(Verification("titres", "Titres H1 à H6 (ordre)", "incorrect", f"{len(seq_ext)} titres",
                       f"{len(seq_src)} titres", f"Première différence au titre n° {i + 1}."))
    h1_src = [t for n, t in src.titres if n == 1]
    V(Verification("emplacement", "Emplacement visuel (titres, images)", "non_verifiable",
                   "contexte HTML relevé (principal, navigation, aside…)", "",
                   "Position dans le document connue ; l'emplacement à l'écran demande un rendu (CSS). Utile à la "
                   "vérification visuelle, sans effet sur la collecte.", navigateur=True, bloquant=False))

    # Texte : fidélité (rien d'inventé) et complétude (tout le texte de <main> est réparti
    # entre le texte éditorial et les segments : zones de contenu et exclusions).
    lignes_ext = [l for l in (e["texte_editorial"] or "").split("\n") if l]
    lignes_seg = [l for s in segments for l in s["texte"].split("\n") if l]
    corpus_src = _compact(src.texte_page)
    inventees = [l for l in lignes_ext + lignes_seg if _compact(l) not in corpus_src]
    if not lignes_ext:
        V(Verification("texte_fidelite", "Texte extrait : fidélité", "absent_source" if not src.lignes_main
                       else "incorrect", "(vide)", f"{len(src.lignes_main)} lignes dans <main>"))
    else:
        V(Verification("texte_fidelite", "Texte extrait : fidélité", "incorrect" if inventees else "conforme",
                       f"{len(lignes_ext)} lignes éditoriales, {len(lignes_seg)} lignes de zones",
                       f"{len(src.lignes_main)} lignes dans <main>",
                       f"{len(inventees)} ligne(s) introuvable(s) dans la source." if inventees
                       else "Chaque ligne extraite figure telle quelle dans le HTML source."))
    mots_src = Counter(m.lower() for m in MOT.findall(" ".join(src.lignes_main)))
    mots_ext = Counter(m.lower() for m in MOT.findall(" ".join(lignes_ext + lignes_seg)))
    perdus, ajoutes = mots_src - mots_ext, mots_ext - mots_src
    tous_ext = {_compact(l) for l in lignes_ext + lignes_seg}
    corpus_ext = _compact(" ".join(lignes_ext + lignes_seg))
    manquantes = [l for l in src.lignes_main if _compact(l) not in tous_ext and _compact(l) not in corpus_ext]
    repartition = ", ".join(f"{k} {v}" for k, v in _sommer((s["categorie"], s["nb_mots"]) for s in segments))
    if not src.lignes_main:
        V(Verification("texte_completude", "Texte : complétude", "a_verifier",
                       f"{e['nb_mots']} mots éditoriaux", "(pas de <main>)",
                       "La source n'a pas de balise <main> : complétude non mesurable automatiquement."))
    else:
        # Comparaison par mots, puis caractère par caractère (hors espaces) : deux éléments en ligne
        # accolés (<a>A</a><a>B</a>) peuvent former un ou deux mots selon l'analyseur.
        car_ext = Counter(_compact(" ".join(lignes_ext + lignes_seg)))
        ok = (not perdus and not ajoutes) or Counter(_compact(" ".join(src.lignes_main))) == car_ext
        if not ok and Counter(_compact(src.texte_page)) == car_ext:
            ok = True  # profil sans contenu principal : l'extraction porte sur tout le <body>
        V(Verification("texte_completude", "Texte : complétude (aucun mot perdu)",
                       "conforme" if ok else "incorrect",
                       f"{e['nb_mots']} mots éditoriaux + {e['nb_mots_zones'] or 0} mots en zones ({repartition or 'aucune'})",
                       f"{sum(mots_src.values())} mots dans <main>",
                       "Chaque mot de <main> est attribué au texte éditorial ou à une zone." if ok else
                       f"{sum(perdus.values())} mot(s) de la source non retrouvé(s), {sum(ajoutes.values())} en trop "
                       f"(ex. : {', '.join(list(perdus)[:8] or list(ajoutes)[:8])})."))
    if src.lignes_hors_main:
        V(Verification("texte_hors_main", "Texte hors du contenu principal", "a_verifier",
                       "non extrait", f"{len(src.lignes_hors_main)} ligne(s)",
                       "Texte du <body> hors <main>, en-tête, pied, navigation et fenêtres : vérifier qu'il "
                       "ne contient pas de contenu éditorial."))

    # Images : nombre, ALT, chargement, srcset
    img_src = src.images
    hors_ns = [i for i in img_src if not i["_noscript"]]
    ref = img_src if len(images) == len(img_src) else hors_ns
    note_ns = "" if ref is img_src else f" ({len(img_src) - len(hors_ns)} image(s) de <noscript> non comptée(s))"
    if not img_src:
        V(Verification("images", "Images : nombre", "absent_source" if not images else "incorrect",
                       str(len(images)), "0"))
    else:
        V(Verification("images", "Images : nombre", "conforme" if len(images) == len(ref) else "incorrect",
                       str(len(images)), f"{len(ref)}{note_ns}"))
    etats_ext = [_alt_etat(bool(i["alt_present"]), i["alt"]) for i in images]
    etats_src = [_alt_etat("alt" in i, i.get("alt")) for i in ref]

    def compte(etats):
        return ", ".join(f"{k} {etats.count(k)}" for k in ("renseigné", "vide", "absent"))

    if img_src:
        V(Verification("images_alt", "Images : ALT absents, vides, renseignés",
                       "conforme" if etats_ext == etats_src else "incorrect", compte(etats_ext), compte(etats_src)))
        diff_src = [i for i in ref if (i.get("loading") or "").lower() == "lazy"
                    or (not i.get("src") or i.get("src", "").startswith("data:"))
                    and any(i.get(k) for k in ("data-src", "data-lazy-src", "data-original"))]
        diff_ext = [i for i in images if i["chargement"] != "normal"]
        V(Verification("images_differees", "Images à chargement différé",
                       "conforme" if len(diff_src) == len(diff_ext) else "incorrect",
                       str(len(diff_ext)), str(len(diff_src)),
                       "Le chargement effectif par script n'est pas vérifiable sans navigateur." if diff_src else ""))
        ss_src = sum(1 for i in ref if i.get("srcset") or i.get("data-srcset"))
        ss_ext = sum(1 for i in images if i["srcset"])
        V(Verification("srcset", "Images : srcset", "conforme" if ss_src == ss_ext else "incorrect",
                       str(ss_ext), str(ss_src)) if ss_src or ss_ext else
          Verification("srcset", "Images : srcset", "absent_source", "0", "0", "Aucun srcset dans la page."))
        V(Verification("images_fonctions", "Images : fonction (emplacement)", "a_verifier",
                       ", ".join(f"{k} {v}" for k, v in _compter(i["fonction"] for i in images)), "",
                       "Selon les sélecteurs du profil : règle commune à valider."))
        a_qualifier = sum(1 for i in images if i["nature"] == "non_determinee" and not i["zone_exclue"])
        V(Verification("images_nature", "Images : nature visuelle", "a_verifier" if a_qualifier else "conforme",
                       f"{a_qualifier} non déterminée(s)", "",
                       "La nature (photographie, illustration, rendu 3D, montage, pictogramme) n'est jamais déduite "
                       "du nom ou de l'emplacement : elle se qualifie à l'œil."))

    # Liens
    hrefs_ext = [l["href"] for l in liens if l["type_lien"] != "sans_href"]
    sans_href = [l for l in liens if l["type_lien"] == "sans_href"]
    if sans_href or src.liens_sans_href:
        V(Verification("liens_sans_href", "Liens sans href (ouverts par script)",
                       "conforme" if len(sans_href) == src.liens_sans_href else "incorrect",
                       f"{len(sans_href)} : " + ", ".join(_court(l["texte"], 30) for l in sans_href[:6]),
                       str(src.liens_sans_href),
                       "URL encodée dans un attribut data-*, ouverte par script : relevés sans être décodés. "
                       "Invisibles pour un robot qui ne lit que les href."))
    if not src.liens:
        V(Verification("liens", "Liens (href, ordre)", "absent_source" if not hrefs_ext else "incorrect",
                       str(len(hrefs_ext)), "0"))
    else:
        ok = hrefs_ext == src.liens
        V(Verification("liens", "Liens (href, ordre)", "conforme" if ok else "incorrect",
                       f"{len(hrefs_ext)} liens : {sum(1 for l in liens if l['interne'] == 1)} internes, "
                       f"{sum(1 for l in liens if l['interne'] == 0)} externes, "
                       f"{sum(1 for l in liens if l['type_lien'] not in ('web', 'sans_href'))} autres",
                       f"{len(src.liens)} liens"))
        sans_texte = [l for l in liens if not _esp(l["texte"]) and l["type_lien"] == "web"]
        V(Verification("liens_ancres", "Liens : textes d'ancre", "a_verifier" if sans_texte else "conforme",
                       f"{len(liens) - len(sans_texte)} avec texte, {len(sans_texte)} sans texte", "",
                       "Ancre reprise du texte, sinon aria-label, title ou ALT de l'image du lien."
                       + (" Les liens sans aucun texte sont listés dans le détail." if sans_texte else "")))

    # Vidéos
    vid_src = [i.get("src") or i.get("data-src") for i in src.iframes if not i["_noscript"]]
    vid_src = [s for s in vid_src if s and any(hote(absolue(url, s)) == h or hote(absolue(url, s)).endswith("." + h)
                                                for h in HOTES_VIDEO)] + [v for v in src.videos if v]
    vid_ext = [v["src"] for v in videos]
    if not vid_src and not vid_ext:
        V(Verification("videos", "Vidéos", "absent_source", "0", "0",
                       "Aucune vidéo dans le HTML brut ; une vidéo injectée par script ne serait pas visible ici."))
    else:
        V(Verification("videos", "Vidéos", "conforme" if sorted(vid_ext) == sorted(vid_src) else "incorrect",
                       " | ".join(vid_ext) or "0", " | ".join(vid_src) or "0"))

    # Contenu dynamique
    indices = []
    if src.gabarits_main:
        indices.append(f"{src.gabarits_main} <template> dans <main>")
    if src.perso_main:
        indices.append(f"{src.perso_main} composant(s) personnalisé(s) dans <main>")
    if sum(mots_src.values()) < 50:
        indices.append("moins de 50 mots dans <main>")
    V(Verification("dynamique", "Contenus dynamiques (JavaScript)", "non_verifiable",
                   "HTML brut uniquement",
                   f"{src.scripts_externes} scripts externes, {src.gabarits} <template>, "
                   f"{src.elements_personnalises} éléments personnalisés",
                   ("Indices de contenu injecté par script : " + " ; ".join(indices) + ". Un rendu par navigateur "
                    "est nécessaire avant de conclure.") if indices else
                   "Aucun indice de contenu injecté : le texte, les titres, les liens et les images sont dans le "
                   "HTML serveur ; les scripts ne gèrent que l'interactivité (menus, formulaires, visionneuses, "
                   "mesure d'audience). Peut rester non vérifié.",
                   navigateur=bool(indices), bloquant=bool(indices)))

    # Fil d'Ariane
    fil = json.loads(e["fil_ariane"] or "[]")
    donnees = [d for d in _jsonld_valides(src.jsonld) if d is not None]
    fil_ld = _fil_jsonld(donnees)
    if not fil and not fil_ld:
        V(Verification("fil_ariane", "Fil d'Ariane", "absent_source", "(vide)", "(aucun BreadcrumbList)",
                       "Aucun fil dans les données structurées ; vérifier l'absence de fil visible."))
    elif [_compact(x) for x in fil] == [_compact(x) for x in fil_ld]:
        V(Verification("fil_ariane", "Fil d'Ariane", "conforme", " › ".join(fil), " › ".join(fil_ld),
                       "Identique au BreadcrumbList des données structurées."))
    elif fil and all(_compact(x) in _compact(src.texte_page) for x in fil):
        V(Verification("fil_ariane", "Fil d'Ariane", "a_verifier", " › ".join(fil), " › ".join(fil_ld) or "(aucun)",
                       "Fil visible différent des données structurées : comparer avec la page."))
    else:
        V(Verification("fil_ariane", "Fil d'Ariane", "incorrect", " › ".join(fil) or "(vide)", " › ".join(fil_ld)))

    # Données structurées
    valides = sum(1 for d in _jsonld_valides(src.jsonld) if d is not None)
    if not src.jsonld:
        V(Verification("donnees_structurees", "Données structurées (JSON-LD)",
                       "absent_source" if not ds else "incorrect", str(len(ds)), "0"))
    else:
        ok = len(ds) == len(src.jsonld) and sum(d["valide"] for d in ds) == valides
        V(Verification("donnees_structurees", "Données structurées (JSON-LD)", "conforme" if ok else "incorrect",
                       " | ".join(", ".join(json.loads(d["types"] or "[]")) for d in ds),
                       f"{len(src.jsonld)} blocs, {valides} valides"))

    # Dates
    candidats = set(src.temps)
    for d in donnees:
        candidats.update(_cles(d, "datePublished") + _cles(d, "dateModified"))
    for k in ("article:published_time", "article:modified_time"):
        if src.metas.get(k):
            candidats.add(src.metas[k])
    dates = [x for x in (e["date_publication"], e["date_modification"]) if x]
    if not candidats:
        V(Verification("dates", "Dates de publication et de modification", "absent_source" if not dates else "incorrect",
                       " / ".join(dates) or "(aucune)", "(aucune)"))
    else:
        V(Verification("dates", "Dates de publication et de modification",
                       "conforme" if dates and all(x in candidats for x in dates) else "incorrect",
                       f"publication {e['date_publication'] or '—'} ; modification {e['date_modification'] or '—'} "
                       f"(source : {e['source_dates'] or '—'})", " · ".join(sorted(candidats))))

    # Caractéristiques
    if carac:
        absentes = [c for c in carac if _compact(c["valeur"]) not in _compact(src.texte_page)]
        V(Verification("caracteristiques", "Caractéristiques techniques",
                       "incorrect" if absentes else "conforme",
                       " | ".join(f"{c['libelle']} : {c['valeur']}" if c["libelle"] else c["valeur"] for c in carac),
                       "", "Toutes les valeurs figurent dans la source ; exhaustivité à confirmer à l'œil."
                       if not absentes else f"{len(absentes)} valeur(s) introuvable(s) dans la source."))
    elif res.type_page in types_avec_caracteristiques:
        V(Verification("caracteristiques", "Caractéristiques techniques", "a_verifier", "(aucune)", "",
                       "Aucune caractéristique reconnue sur cette fiche : vérifier si la page en présente."))

    # Blocs répétés (cartes produits…)
    if blocs:
        absents = 0
        for b in blocs:
            for cle, val in json.loads(b["champs"] or "{}").items():
                cible = val if cle.startswith(("lien", "image")) else _compact(val)
                if cle.startswith(("lien", "image")):
                    ok = any(absolue(url, h) == cible for h in src.liens) or any(
                        absolue(url, i.get(k, "")) == cible for i in src.images for k in ("src", "data-src") if i.get(k))
                else:
                    ok = cible in _compact(src.texte_page)
                absents += not ok
        V(Verification("blocs", "Blocs répétés (cartes produits…)", "incorrect" if absents else "conforme",
                       ", ".join(f"{k} {v}" for k, v in _compter(b["type"] for b in blocs)), "",
                       f"{absents} champ(s) introuvable(s) dans la source." if absents
                       else "Titres, descriptions, liens et images des cartes retrouvés dans la source."))

    V(Verification("type_page", "Type de page", "a_verifier", res.type_page or "(non classé)", "",
                   "Déduit des règles du profil : à confirmer."))

    # Observations provisoires (factuelles, à qualifier : jamais des anomalies confirmées)
    O = res.observations.append
    if len(h1_src) != 1:
        O(f"{len(h1_src)} titre(s) H1 dans la source.")
    precedent = 0
    for n, t in src.titres:
        if precedent and n > precedent + 1:
            O(f"Saut de niveau de titre H{precedent} → H{n} (« {_court(t, 60)} ») : à qualifier, "
              "pas forcément une anomalie.")
        precedent = n
    edito = [i for i in images if not i["zone_exclue"]]
    sans_alt = [i for i in edito if not i["alt_present"]]
    if sans_alt:
        O(f"{len(sans_alt)} image(s) sans attribut ALT.")
    alt_vide = [(k, i) for k, i in enumerate(images) if not i["zone_exclue"] and i["alt_present"]
                and not (i["alt"] or "").strip() and i["fonction"] not in ("decoration", "navigation")]
    if alt_vide:
        meme_ordre = len(images) == len(ref)
        avec_libelle = sum(1 for k, _ in alt_vide if meme_ordre and ref[k].get("_libelle_parent"))
        sans_src = sum(1 for _, i in alt_vide if not i["src"])
        fonctions = ", ".join(f"{k} {v}" for k, v in _compter(i["fonction"] for _, i in alt_vide))
        details = []
        if avec_libelle:
            details.append(f"{avec_libelle} dans un lien ou bouton déjà libellé (ALT vide possiblement volontaire)")
        if sans_src:
            details.append(f"{sans_src} sans source (remplie par script, ex. visionneuse)")
        O(f"{len(alt_vide)} image(s) avec ALT vide ({fonctions})" + (" : " + " ; ".join(details) if details else "")
          + ". À qualifier : un ALT vide n'est pas automatiquement une anomalie.")
    if not src.metas.get("description"):
        O("Méta-description absente.")
    if not src.canonical:
        O("URL canonique absente.")
    if len(src.jsonld) != valides:
        O(f"{len(src.jsonld) - valides} bloc(s) JSON-LD invalide(s).")
    if e["canonical"] and e["canonical"] != (page["url_finale"] or page["url"]):
        O(f"Canonique différente de l'URL de la page : {e['canonical']}.")
    if fil and fil_ld and [_compact(x) for x in fil] != [_compact(x) for x in fil_ld]:
        O(f"Fil d'Ariane visible (« {' › '.join(fil)} ») différent des données structurées "
          f"(« {' › '.join(fil_ld)} »).")
    elif fil and not fil_ld:
        O("Fil d'Ariane visible sans équivalent dans les données structurées.")

    # Détails à déplier dans le rapport
    h = html.escape
    res.details["Titres"] = "<ol>" + "".join(
        f"<li>H{t['niveau']} <span class=ctx>{h(t['contexte'])}</span> {h(t['texte'])}"
        f"{' <span class=exclu>(zone exclue)</span>' if t['zone_exclue'] else ''}</li>" for t in titres) + "</ol>"
    res.details["Images"] = "<table class=fine><tr><th>Fichier</th><th>ALT</th><th>Fonction</th><th>Chargement</th>"\
        "<th>Contexte</th></tr>" + "".join(
        f"<tr{' class=exclu' if i['zone_exclue'] else ''}><td><a href='{h(i['url_absolue'] or '')}' target=_blank "
        f"rel=noopener>{h((i['src'] or '').rsplit('/', 1)[-1][:60])}</a></td>"
        f"<td>{h(i['alt']) if i['alt_present'] and (i['alt'] or '').strip() else '<em>' + _alt_etat(bool(i['alt_present']), i['alt']) + '</em>'}</td>"
        f"<td>{h(i['fonction'])}</td><td>{h(i['chargement'])}{' + srcset' if i['srcset'] else ''}</td>"
        f"<td>{h(i['contexte'])}{' · ' + h(i['zone'] or '') if i['zone'] else ''}"
        f"{' · ' + h(i['zone_exclue']) if i['zone_exclue'] else ''}</td></tr>" for i in images) + "</table>"
    res.details["Liens"] = "<table class=fine><tr><th>Ancre</th><th>Destination</th><th>Type</th><th>Contexte</th></tr>" + "".join(
        f"<tr{' class=exclu' if l['zone_exclue'] else ''}><td>{h(_court(l['texte'], 80)) or '<em>sans texte</em>'}</td>"
        f"<td>{h(l['href'])}</td><td>{'interne' if l['interne'] == 1 else 'externe' if l['interne'] == 0 else h(l['type_lien'])}</td>"
        f"<td>{h(l['contexte'])}{' · ' + h(l['zone']) if l['zone'] else ''}</td></tr>" for l in liens) + "</table>"
    if blocs:
        res.details["Cartes et blocs"] = "<ul>" + "".join(
            f"<li><b>{h(b['type'])}</b> — " + " · ".join(f"{h(k)} : {h(_court(v, 120))}" for k, v in json.loads(b['champs']).items())
            + "</li>" for b in blocs) + "</ul>"
    res.details["Texte éditorial retenu"] = f"<pre>{h(e['texte_editorial'] or '')}</pre>"
    for s in segments:
        cle = f"Zone « {s['libelle']} » ({s['categorie']}{', exclue' if s['exclu'] else ''}" \
              f"{', analysable' if s['analyse_editoriale'] else ''})"
        res.details[cle] = res.details.get(cle, "") + f"<pre>{h(s['texte'])}</pre>"
    if src.lignes_hors_main:
        res.details["Texte hors du contenu principal"] = "<pre>" + h("\n".join(src.lignes_hors_main)) + "</pre>"
    if manquantes:
        res.details["Lignes de <main> non retrouvées telles quelles"] = "<pre>" + h("\n".join(manquantes)) + "</pre>"
    if inventees:
        res.details["Lignes extraites introuvables dans la source"] = "<pre>" + h("\n".join(inventees)) + "</pre>"
    return res


def _sommer(paires) -> list[tuple[str, int]]:
    c: dict[str, int] = {}
    for k, n in paires:
        c[k] = c.get(k, 0) + n
    return sorted(c.items(), key=lambda kv: -kv[1])


def textes_repetes(cx: sqlite3.Connection, collecte_id: str, min_pages: int = 3, min_mots: int = 8) -> list[dict]:
    """Lignes du texte éditorial présentes à l'identique sur plusieurs pages :
    indice d'encadré générique (commercial, réassurance…) resté dans le corpus."""
    pages: dict[str, set[str]] = {}
    for r in cx.execute("SELECT p.url, e.texte_editorial FROM page p JOIN page_extraite e ON e.page_id = p.id "
                        "WHERE p.collecte_id = ?", (collecte_id,)):
        pages[r["url"]] = {l for l in (r["texte_editorial"] or "").split("\n") if len(MOT.findall(l)) >= min_mots}
    vues: dict[str, list[str]] = {}
    for url, lignes in pages.items():
        for l in lignes:
            vues.setdefault(l, []).append(url)
    return sorted(({"ligne": l, "pages": u} for l, u in vues.items() if len(u) >= min_pages),
                  key=lambda x: -len(x["pages"]))


def _compter(valeurs) -> list[tuple[str, int]]:
    c: dict[str, int] = {}
    for v in valeurs:
        c[v or "—"] = c.get(v or "—", 0) + 1
    return sorted(c.items(), key=lambda kv: -kv[1])


def verifier_collecte(cx: sqlite3.Connection, espace: Path, collecte_id: str, **options) -> list[ResultatPage]:
    if not cx.execute("SELECT 1 FROM collecte WHERE id = ?", (collecte_id,)).fetchone():
        raise ValueError(f"Collecte inconnue : {collecte_id}")
    pages = cx.execute(
        "SELECT id, url, url_finale, fichier_brut FROM page WHERE collecte_id = ? AND fichier_brut IS NOT NULL "
        "ORDER BY id", (collecte_id,)).fetchall()
    return [verifier_page(cx, espace, p, **options) for p in pages]


# ───────────── rapport ─────────────

STYLE = """
:root{--fond:#f4f5f7;--carte:#fff;--texte:#1c2230;--doux:#5b6475;--ligne:#e5e7eb}
*{box-sizing:border-box}body{font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:var(--fond);color:var(--texte)}
header{background:#1c2230;color:#fff;padding:24px 32px}header h1{margin:0;font-size:22px}header p{margin:6px 0 0;opacity:.8;max-width:900px}
main{max-width:1200px;margin:24px auto;padding:0 24px}
section{background:var(--carte);border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.07);margin-bottom:20px;padding:18px 22px}
h2{font-size:17px;margin:0 0 10px}h3{font-size:15px;margin:16px 0 6px}a{color:#2456c7}
table{border-collapse:collapse;width:100%;margin-top:8px}th,td{text-align:left;vertical-align:top;padding:6px 8px;border-top:1px solid var(--ligne)}
th{color:var(--doux);font-weight:600;font-size:13px}table.fine td,table.fine th{font-size:12px;padding:3px 6px}
.st{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;white-space:nowrap}
.conforme{background:#e3f4e8;color:#17663a}.incorrect{background:#fde5e3;color:#b42318}.absent_source{background:#eef0f3;color:#4a5263}
.non_verifiable{background:#efe9fb;color:#5b3aa6}.a_verifier{background:#fff3d6;color:#8a5a00}
.tuiles{display:flex;gap:12px;flex-wrap:wrap}.tuile{flex:1;min-width:150px;border:1px solid var(--ligne);border-radius:8px;padding:10px 12px}
.tuile b{display:block;font-size:22px}.ctx{color:var(--doux);font-size:11px}.exclu{color:#9a6b00}
details{margin-top:8px}summary{cursor:pointer;color:#2456c7}pre{white-space:pre-wrap;background:var(--fond);padding:10px;border-radius:6px;font-size:12px}
.note{color:var(--doux);font-size:13px}ul.serre li{margin:2px 0}
"""


def _pastille(statut: str) -> str:
    return f"<span class='st {statut}'>{html.escape(STATUTS[statut])}</span>"


def rendre_rapport(titre: str, introduction: str, resultats: list[ResultatPage],
                   sections: list[tuple[str, str]] = (), repetitions: list[dict] | None = None) -> str:
    """Rapport HTML autonome. `sections` : (titre, fragment HTML déjà échappé) ajoutées
    après la synthèse, par exemple une comparaison propre au site audité."""
    h = html.escape
    tous = [v for r in resultats for v in r.verifications]
    tuiles = "".join(
        f"<div class=tuile>{_pastille(s)}<b>{sum(1 for v in tous if v.statut == s)}</b></div>" for s in ORDRE_STATUTS)

    def liste(filtre, vide):
        items = [f"<li><a href='#p{i}'>{h(r.url)}</a> — {h(v.libelle)} : {h(v.commentaire or v.extrait)}</li>"
                 for i, r in enumerate(resultats) for v in r.verifications if filtre(v)]
        return f"<ul class=serre>{''.join(items)}</ul>" if items else f"<p class=note>{vide}</p>"

    moteur = liste(lambda v: v.statut == "incorrect", "Aucune erreur détectée par la vérification croisée.")
    observations = "".join(
        f"<li><a href='#p{i}'>{h(r.url)}</a><ul>{''.join(f'<li>{h(a)}</li>' for a in r.observations)}</ul></li>"
        for i, r in enumerate(resultats) if r.observations)
    humain = liste(lambda v: v.statut == "a_verifier" and v.champ not in ("type_page", "images_fonctions",
                                                                         "images_nature"), "Rien de particulier.")
    nv = [(r, v) for r in resultats for v in r.verifications if v.statut == "non_verifiable"]
    groupes_nv: dict[tuple, list] = {}
    for r, v in nv:
        groupes_nv.setdefault((v.libelle, v.navigateur, v.bloquant, v.commentaire), []).append(r.url)
    non_verif = "<table class=fine><tr><th>Contrôle</th><th>Pages</th><th>Navigateur JavaScript nécessaire</th>" \
                "<th>Bloque la collecte complète</th><th>Explication</th></tr>" + "".join(
        f"<tr><td>{h(lib)}</td><td>{len(urls)}</td><td>{'oui' if nav else 'non'}</td>"
        f"<td>{'<b>oui</b>' if bloq else 'non'}</td><td class=note>{h(com)}</td></tr>"
        for (lib, nav, bloq, com), urls in groupes_nv.items()) + "</table>"
    repetes = "".join(f"<li>{len(x['pages'])} pages : « {h(_court(x['ligne'], 200))} »</li>" for x in (repetitions or []))
    pages = []
    for i, r in enumerate(resultats):
        lignes = "".join(
            f"<tr><td>{h(v.libelle)}</td><td>{_pastille(v.statut)}</td><td>{h(v.extrait)}</td>"
            f"<td>{h(v.source)}</td><td class=note>{h(v.commentaire)}</td></tr>" for v in r.verifications)
        det = "".join(f"<details><summary>{h(k)}</summary>{frag}</details>" for k, frag in r.details.items())
        pages.append(
            f"<section id='p{i}'><h2><a href='{h(r.url)}' target=_blank rel=noopener>{h(r.url)}</a> "
            f"<span class=ctx>{h(r.type_page or '')}</span></h2>"
            f"<table><tr><th>Champ</th><th>Statut</th><th>Valeur extraite</th><th>HTML source</th><th>Remarque</th></tr>"
            f"{lignes}</table>{det}</section>")
    extra = "".join(f"<section><h2>{h(t)}</h2>{frag}</section>" for t, frag in sections)
    return (
        "<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>{h(titre)}</title>"
        f"<style>{STYLE}</style></head><body><header><h1>{h(titre)}</h1><p>{introduction}</p></header><main>"
        f"<section><h2>Synthèse : {len(resultats)} pages, {len(tous)} contrôles</h2><div class=tuiles>{tuiles}</div>"
        "<p class=note>Chaque valeur extraite est relue dans le HTML brut avec un second analyseur, indépendant du "
        "moteur d'extraction. Aucune requête n'est envoyée au site ; les liens de ce rapport ne s'ouvrent que si "
        "vous cliquez dessus.</p></section>"
        f"<section><h2>Erreurs du moteur d'extraction</h2>{moteur}</section>"
        f"<section><h2>Contrôles non vérifiables : ce qui demande un navigateur</h2>{non_verif}</section>"
        f"<section><h2>Observations provisoires</h2><p class=note>Relevés factuels du HTML source, à qualifier : "
        f"ni anomalies confirmées, ni constats d'audit. Un ALT vide ou un saut de niveau de titre peut être "
        f"volontaire.</p>"
        f"{'<ul class=serre>' + observations + '</ul>' if observations else '<p class=note>Aucune.</p>'}</section>"
        f"<section><h2>Texte répété sur plusieurs pages</h2><p class=note>Lignes identiques dans le texte "
        f"éditorial d'au moins trois pages : encadré générique à isoler ?</p>"
        f"{'<ul class=serre>' + repetes + '</ul>' if repetes else '<p class=note>Aucune.</p>'}</section>"
        f"{extra}"
        f"<section><h2>Éléments à vérifier par un humain</h2><p class=note>En plus, pour chaque page : type de page, "
        f"fonction et nature des images (règles communes, à valider dans l'interface de validation).</p>"
        f"{humain}</section>"
        f"<h2 style='margin:28px 0 12px'>Détail par page</h2>{''.join(pages)}</main></body></html>"
    )


def exporter_csv(resultats: list[ResultatPage]) -> str:
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    w.writerow(["url", "champ", "statut", "valeur_extraite", "html_source", "remarque",
                "navigateur_necessaire", "bloquant", "avis_humain"])
    oui_non = {True: "oui", False: "non", None: ""}
    for r in resultats:
        for v in r.verifications:
            w.writerow([r.url, v.libelle, STATUTS[v.statut], v.extrait, v.source, v.commentaire,
                        oui_non[v.navigateur], oui_non[v.bloquant], ""])
    return tampon.getvalue()


def generer_verification(cx: sqlite3.Connection, espace: Path, collecte_id: str, dossier: Path,
                         sections: list[tuple[str, str]] = (), **options) -> list[Path]:
    resultats = verifier_collecte(cx, espace, collecte_id, **options)
    intro = (f"Collecte « {html.escape(collecte_id)} » : vérification croisée de l'extraction "
             "contre le HTML source, champ par champ.")
    return [
        ecrire_nouveau_fichier(dossier / "rapport_verification.html",
                               rendre_rapport("Vérification de l'extraction", intro, resultats, sections,
                                              textes_repetes(cx, collecte_id))),
        ecrire_nouveau_fichier(dossier / "verification.csv", exporter_csv(resultats), "utf-8-sig"),
        ecrire_nouveau_fichier(dossier / "observations_provisoires.csv", exporter_observations(resultats), "utf-8-sig"),
    ]


def exporter_observations(resultats: list[ResultatPage]) -> str:
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    w.writerow(["url", "observation_provisoire", "qualification_humaine", "commentaire"])
    for r in resultats:
        for o in r.observations:
            w.writerow([r.url, o, "", ""])
    return tampon.getvalue()

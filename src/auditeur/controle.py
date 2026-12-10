"""Contrôle humain de l'extraction : extraction automatique ↔ page réelle.

Produit, dans un nouveau dossier de résultats :
- rapport_extraction.html : pour chaque page, tout ce qui a été extrait,
  à lire à côté de la page ouverte dans le navigateur ;
- grille_validation.csv : une ligne par page et par critère, avec la valeur
  extraite et deux colonnes à remplir (conforme : oui/non, commentaire).

Le rapport ne charge aucune image ni ressource du site : les images sont
indiquées par lien, pour ne déclencher aucune requête automatique.
"""

from __future__ import annotations

import csv
import html
import io
import json
import sqlite3
from pathlib import Path

from .espace import ecrire_nouveau_fichier

CRITERES = (
    ("statut", "Statut HTTP et URL finale"),
    ("titre", "Balise title"),
    ("meta_description", "Méta-description"),
    ("h1", "Titre principal (H1) et nombre de H1"),
    ("titres", "Hiérarchie des titres H2–H6"),
    ("fil_ariane", "Fil d'Ariane"),
    ("texte", "Texte éditorial (complet, sans devis ni avis)"),
    ("exclusions", "Zones exclues détectées (devis, avis)"),
    ("images", "Images éditoriales et textes ALT"),
    ("liens", "Liens internes et externes"),
    ("videos", "Vidéos"),
    ("caracteristiques", "Caractéristiques techniques"),
    ("type_page", "Type de page"),
    ("donnees_structurees", "Données structurées"),
)


def _pages(cx: sqlite3.Connection, collecte_id: str) -> list[sqlite3.Row]:
    return cx.execute(
        "SELECT p.id, p.url, p.url_finale, p.statut_http, e.* FROM page p "
        "LEFT JOIN page_extraite e ON e.page_id = p.id WHERE p.collecte_id = ? ORDER BY p.id",
        (collecte_id,),
    ).fetchall()


def _lignes(cx, table: str, page_id: int, colonnes: str) -> list[sqlite3.Row]:
    return cx.execute(f"SELECT {colonnes} FROM {table} WHERE page_id = ? ORDER BY ordre", (page_id,)).fetchall()


def _resume(cx: sqlite3.Connection, p: sqlite3.Row) -> dict[str, str]:
    pid = p["id"]
    titres = _lignes(cx, "titre", pid, "niveau, texte, zone_exclue")
    images = _lignes(cx, "image", pid, "url_absolue, alt, alt_present, zone_exclue")
    liens = _lignes(cx, "lien", pid, "interne, type_lien, zone_exclue")
    videos = _lignes(cx, "video", pid, "url_absolue, zone_exclue")
    carac = _lignes(cx, "caracteristique", pid, "libelle, valeur")
    ds = _lignes(cx, "donnee_structuree", pid, "types, valide")
    edito_img = [i for i in images if not i["zone_exclue"]]
    sans_alt = sum(1 for i in edito_img if not i["alt_present"] or not (i["alt"] or "").strip())
    edito_liens = [l for l in liens if not l["zone_exclue"]]
    texte = p["texte_editorial"] or ""
    return {
        "statut": f"{p['statut_http']} — {p['url_finale'] or p['url']}",
        "titre": p["titre"] or "(absent)",
        "meta_description": p["meta_description"] or "(absente)",
        "h1": f"{p['h1'] or '(absent)'} — {p['nb_h1'] or 0} H1",
        "titres": " | ".join(f"H{t['niveau']} {t['texte']}" for t in titres if not t["zone_exclue"] and t["niveau"] > 1),
        "fil_ariane": " > ".join(json.loads(p["fil_ariane"] or "[]")) or "(vide)",
        "texte": f"{p['nb_mots'] or 0} mots — début : {' / '.join(texte[:200].splitlines())}",
        "exclusions": p["zones_exclues"] or "{}",
        "images": f"{len(edito_img)} images éditoriales, {sans_alt} sans ALT ou ALT vide",
        "liens": f"{sum(1 for l in edito_liens if l['interne'] == 1)} internes, "
                 f"{sum(1 for l in edito_liens if l['interne'] == 0)} externes, "
                 f"{sum(1 for l in edito_liens if l['type_lien'] not in ('web',))} autres",
        "videos": " | ".join(v["url_absolue"] or "" for v in videos if not v["zone_exclue"]) or "(aucune)",
        "caracteristiques": " | ".join(f"{c['libelle']} : {c['valeur']}" if c["libelle"] else c["valeur"] for c in carac) or "(aucune)",
        "type_page": p["type_page"] or "(non classé)",
        "donnees_structurees": " | ".join(
            f"{', '.join(json.loads(d['types'] or '[]'))}{'' if d['valide'] else ' (INVALIDE)'}" for d in ds
        ) or "(aucune)",
    }


def _grille(cx, pages) -> str:
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    w.writerow(["url", "critere", "valeur_extraite", "conforme (oui/non)", "commentaire"])
    for p in pages:
        if p["page_id"] is None:
            w.writerow([p["url"], "Extraction", "page non extraite", "", ""])
            continue
        r = _resume(cx, p)
        for cle, libelle in CRITERES:
            w.writerow([p["url"], libelle, r[cle], "", ""])
    return tampon.getvalue()


STYLE = """
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:#f5f6f8;color:#1d2330}
header{background:#1d2330;color:#fff;padding:20px 32px}header p{margin:4px 0 0;opacity:.75}
main{max-width:1100px;margin:24px auto;padding:0 24px}
section{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.08);margin-bottom:24px;padding:20px 24px}
h2{font-size:17px;margin:0 0 4px}a{color:#2456c7}
table{border-collapse:collapse;width:100%;font-size:14px;margin-top:12px}
th,td{text-align:left;vertical-align:top;padding:6px 8px;border-top:1px solid #e6e8ec}th{width:230px;color:#5a6272;font-weight:600}
details{margin-top:10px;font-size:13px}pre{white-space:pre-wrap;background:#f5f6f8;padding:10px;border-radius:6px}
.exclu{color:#9a6b00}.alerte{color:#b42318;font-weight:600}
"""


def _rapport(cx, collecte_id: str, pages) -> str:
    e = html.escape
    blocs = []
    for p in pages:
        if p["page_id"] is None:
            blocs.append(f"<section><h2>{e(p['url'])}</h2><p class='alerte'>Page non extraite.</p></section>")
            continue
        r = _resume(cx, p)
        lignes = "".join(f"<tr><th>{e(lib)}</th><td>{e(r[cle])}</td></tr>" for cle, lib in CRITERES)
        imgs = _lignes(cx, "image", p["id"], "url_absolue, alt, alt_present, zone_exclue")
        liste_img = "".join(
            f"<li class='{'exclu' if i['zone_exclue'] else ''}'><a href='{e(i['url_absolue'] or '')}' target='_blank' rel='noopener'>"
            f"{e((i['url_absolue'] or '').rsplit('/', 1)[-1])}</a> — ALT : "
            f"{e(i['alt']) if i['alt_present'] and (i['alt'] or '').strip() else '<span class=alerte>absent ou vide</span>'}"
            f"{' — zone exclue : ' + e(i['zone_exclue']) if i['zone_exclue'] else ''}</li>"
            for i in imgs
        )
        blocs.append(
            f"<section><h2><a href='{e(p['url'])}' target='_blank' rel='noopener'>{e(p['url'])}</a></h2>"
            f"<table>{lignes}</table>"
            f"<details><summary>Images ({len(imgs)})</summary><ul>{liste_img}</ul></details>"
            f"<details><summary>Texte éditorial complet</summary><pre>{e(p['texte_editorial'] or '')}</pre></details>"
            f"</section>"
        )
    return (
        "<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>Contrôle de l'extraction — {e(collecte_id)}</title><style>{STYLE}</style></head><body>"
        f"<header><h1>Contrôle de l'extraction</h1><p>Collecte « {e(collecte_id)} » — {len(pages)} pages. "
        "Ouvrir chaque page réelle (lien du titre) et comparer avec les valeurs extraites ; "
        "reporter le verdict dans grille_validation.csv.</p></header>"
        f"<main>{''.join(blocs)}</main></body></html>"
    )


def generer_controle(cx: sqlite3.Connection, collecte_id: str, dossier: Path) -> list[Path]:
    if not cx.execute("SELECT 1 FROM collecte WHERE id = ?", (collecte_id,)).fetchone():
        raise ValueError(f"Collecte inconnue : {collecte_id}")
    pages = _pages(cx, collecte_id)
    return [
        ecrire_nouveau_fichier(dossier / "grille_validation.csv", _grille(cx, pages), "utf-8-sig"),
        ecrire_nouveau_fichier(dossier / "rapport_extraction.html", _rapport(cx, collecte_id, pages)),
    ]

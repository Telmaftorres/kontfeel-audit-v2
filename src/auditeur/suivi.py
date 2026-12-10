"""Suivi de l'audit : référentiel (problématiques, constats, transmissions),
anomalies et journal des décisions.

Règles appliquées :
- les identifiants viennent de la référence externe, ils ne sont ni générés ni renumérotés ;
- une problématique close (terminée et transmise) n'est pas rouverte :
  seules des corrections explicitement complémentaires peuvent y être rattachées ;
- décisions et transmissions sont en ajout seul (verrouillées en base).
"""

from __future__ import annotations

import json
import sqlite3
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .base import maintenant
from .profil import Profil

STATUTS = ("a_venir", "en_cours", "termine_transmis", "inconnu")
CERTITUDES = ("certain", "probable", "a_verifier")


class ProblematiqueCloturee(Exception):
    """La problématique est terminée et transmise : on ne la rouvre pas."""


@dataclass
class BilanReferences:
    problemes: int = 0
    constats: int = 0
    transmissions_ajoutees: int = 0
    transmissions_existantes: int = 0
    points: int = 0
    problemes_absents_du_releve: list[str] = field(default_factory=list)


def _verifier(motif, valeur: str, quoi: str) -> None:
    if motif is not None and not motif.match(valeur):
        raise ValueError(f"{quoi} « {valeur} » ne respecte pas le format défini dans le profil.")


def charger_references(cx: sqlite3.Connection, chemin: Path, profil: Profil | None = None) -> BilanReferences:
    """Charge un relevé TOML. Recharger le même fichier ne crée pas de doublon."""
    with open(chemin, "rb") as f:
        d = tomllib.load(f)
    mp = profil.motif_probleme if profil else None
    mc = profil.motif_constat if profil else None
    bilan = BilanReferences()
    t = maintenant()
    with cx:
        for p in d.get("probleme", []):
            _verifier(mp, p["code"], "Code de problématique")
            if p.get("statut", "inconnu") not in STATUTS:
                raise ValueError(f"Statut inconnu pour {p['code']} : {p.get('statut')}")
            cx.execute(
                "INSERT INTO probleme (code, intitule, statut, notes, mis_a_jour_le) VALUES (?,?,?,?,?) "
                "ON CONFLICT(code) DO UPDATE SET intitule=excluded.intitule, statut=excluded.statut, "
                "notes=excluded.notes, mis_a_jour_le=excluded.mis_a_jour_le",
                (p["code"], p.get("intitule") or None, p.get("statut", "inconnu"), p.get("notes") or None, t),
            )
            bilan.problemes += 1
        for c in d.get("constat", []):
            _verifier(mc, c["id"], "Identifiant de constat")
            cx.execute(
                "INSERT INTO constat (id, probleme_code, intitule, url, statut, origine, notes, mis_a_jour_le) "
                "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET probleme_code=excluded.probleme_code, "
                "intitule=excluded.intitule, url=excluded.url, statut=excluded.statut, "
                "origine=excluded.origine, notes=excluded.notes, mis_a_jour_le=excluded.mis_a_jour_le",
                (c["id"], c.get("probleme"), c.get("intitule"), c.get("url"), c.get("statut"),
                 c.get("origine"), c.get("notes"), t),
            )
            bilan.constats += 1
        for tr in d.get("transmission", []):
            existe = cx.execute("SELECT 1 FROM transmission WHERE reference = ?", (tr["reference"],)).fetchone()
            if existe:
                bilan.transmissions_existantes += 1
                continue
            cx.execute(
                "INSERT INTO transmission (reference, probleme_code, fichier, destinataire, transmis_le, sha256, "
                "notes, enregistre_le) VALUES (?,?,?,?,?,?,?,?)",
                (tr["reference"], tr["probleme"], tr.get("fichier"), tr.get("destinataire"),
                 tr.get("transmis_le"), tr.get("sha256"), tr.get("notes"), t),
            )
            bilan.transmissions_ajoutees += 1
        for pt in d.get("point_suivi", []):
            cx.execute(
                "INSERT INTO point_suivi (cle, probleme_code, description, origine, mis_a_jour_le) VALUES (?,?,?,?,?) "
                "ON CONFLICT(cle) DO UPDATE SET probleme_code=excluded.probleme_code, "
                "description=excluded.description, origine=excluded.origine, mis_a_jour_le=excluded.mis_a_jour_le",
                (pt["cle"], pt.get("probleme"), pt["description"], pt.get("origine"), t),
            )
            bilan.points += 1
    # Rien n'est supprimé automatiquement : on signale seulement les écarts.
    codes_releve = {p["code"] for p in d.get("probleme", [])}
    bilan.problemes_absents_du_releve = sorted(
        r["code"] for r in cx.execute("SELECT code FROM probleme") if r["code"] not in codes_releve
    )
    return bilan


def verifier_ouverte(cx: sqlite3.Connection, code: str) -> None:
    ligne = cx.execute("SELECT statut FROM probleme WHERE code = ?", (code,)).fetchone()
    if ligne is None:
        raise ValueError(f"Problématique inconnue : {code}. Chargez d'abord les références.")
    if ligne["statut"] == "termine_transmis":
        raise ProblematiqueCloturee(
            f"{code} est terminée et transmise : elle n'est pas rouverte. "
            "Pour un manque avéré, enregistrez une correction complémentaire."
        )


def ajouter_anomalie(
    cx: sqlite3.Connection,
    *,
    probleme_code: str,
    description: str,
    certitude: str,
    collecte_id: str | None = None,
    famille: str | None = None,
    constat_id: str | None = None,
    page_id: int | None = None,
    url: str | None = None,
    donnees: dict | None = None,
    complementaire: bool = False,
) -> int:
    if certitude not in CERTITUDES:
        raise ValueError(f"Certitude invalide : {certitude} (attendu : {', '.join(CERTITUDES)})")
    if not complementaire:
        verifier_ouverte(cx, probleme_code)
    elif cx.execute("SELECT 1 FROM probleme WHERE code = ?", (probleme_code,)).fetchone() is None:
        raise ValueError(f"Problématique inconnue : {probleme_code}.")
    with cx:
        cur = cx.execute(
            "INSERT INTO anomalie (collecte_id, probleme_code, famille, constat_id, page_id, url, description, "
            "certitude, complementaire, donnees, cree_le) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (collecte_id, probleme_code, famille, constat_id, page_id, url, description, certitude,
             int(complementaire), json.dumps(donnees, ensure_ascii=False) if donnees else None, maintenant()),
        )
    return cur.lastrowid


def enregistrer_decision(
    cx: sqlite3.Connection,
    *,
    valeur: str,
    decide_par: str,
    anomalie_id: int | None = None,
    constat_id: str | None = None,
    commentaire: str | None = None,
) -> int:
    with cx:
        cur = cx.execute(
            "INSERT INTO decision (anomalie_id, constat_id, valeur, commentaire, decide_par, decide_le) "
            "VALUES (?,?,?,?,?,?)",
            (anomalie_id, constat_id, valeur, commentaire, decide_par, maintenant()),
        )
    return cur.lastrowid


def decision_courante(cx: sqlite3.Connection, anomalie_id: int) -> sqlite3.Row | None:
    return cx.execute(
        "SELECT * FROM decision WHERE anomalie_id = ? ORDER BY id DESC LIMIT 1", (anomalie_id,)
    ).fetchone()

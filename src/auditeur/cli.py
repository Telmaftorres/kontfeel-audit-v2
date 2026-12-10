"""Interface en ligne de commande : « audit <commande> ».

Toutes les commandes travaillent dans l'espace de travail privé (voir config.py).
Aucune commande ne modifie le site audité ; seule « collecter » l'interroge,
et uniquement avec un double verrou (profil + option explicite).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .base import connecter, version_schema
from .collecte import CollecteRefusee, collecter
from .comparaison import comparer, exporter
from .config import EspaceIntrouvable, resoudre_espace
from .controle import generer_controle
from .espace import chemin_base, initialiser_espace, nouveau_dossier_resultats
from .extraction import extraire_collecte
from .importation import importer_dossier
from .profil import charger_profil, chemin_profil
from .sauvegarde import restaurer, sauvegarder
from .suivi import ProblematiqueCloturee, charger_references
from .verification import generer_verification

LIBELLES_STATUT = {
    "a_venir": "à venir",
    "en_cours": "en cours",
    "termine_transmis": "terminé, transmis",
    "inconnu": "à reprendre du référentiel",
}


def _profil(espace: Path, nom: str):
    chemin = chemin_profil(espace, nom)
    if not chemin.is_file():
        raise SystemExit(f"Profil introuvable : {chemin}")
    return charger_profil(chemin)


def _alertes(profil) -> None:
    for a in profil.avertissements():
        print(f"  ⚠ {a}")


def cmd_initialiser(espace: Path, args) -> int:
    crees = initialiser_espace(espace)
    cx = connecter(chemin_base(espace))
    print(f"Espace : {espace}")
    print(f"Dossiers créés : {len(crees)} ; base prête (schéma v{version_schema(cx)}).")
    return 0


def cmd_etat(espace: Path, args) -> int:
    cx = connecter(chemin_base(espace))
    print(f"Espace : {espace}  —  schéma v{version_schema(cx)}")
    print("\nCollectes :")
    lignes = cx.execute(
        "SELECT c.id, c.origine, c.nature, c.profil, COUNT(p.id) AS n, "
        "SUM(CASE WHEN e.page_id IS NOT NULL THEN 1 ELSE 0 END) AS x "
        "FROM collecte c LEFT JOIN page p ON p.collecte_id = c.id "
        "LEFT JOIN page_extraite e ON e.page_id = p.id GROUP BY c.id ORDER BY c.id"
    ).fetchall()
    if not lignes:
        print("  (aucune)")
    for r in lignes:
        print(f"  {r['id']:<22} {r['origine']:<9} {r['nature']:<9} profil {r['profil']:<10} "
              f"{r['n']} pages, {r['x'] or 0} extraites")
    print("\nProblématiques :")
    problemes = cx.execute("SELECT code, intitule, statut FROM probleme ORDER BY code").fetchall()
    if not problemes:
        print("  (aucune : lancez « audit references »)")
    for p in problemes:
        print(f"  {p['code']:<5} {LIBELLES_STATUT[p['statut']]:<28} {p['intitule'] or '—'}")
    n = {t: cx.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
         for t in ("constat", "anomalie", "decision", "transmission", "point_suivi")}
    print(f"\nConstats : {n['constat']}  ·  anomalies : {n['anomalie']}  ·  décisions : {n['decision']}"
          f"  ·  transmissions : {n['transmission']}  ·  points en attente : {n['point_suivi']}")
    return 0


def cmd_profil(espace: Path, args) -> int:
    p = _profil(espace, args.profil)
    print(f"Profil « {p.nom} » : {', '.join(p.domaines)}")
    print(f"  Collecte autorisée : {'oui' if p.collecte_autorisee else 'non (verrouillé)'} ; délai {p.delai_secondes} s")
    print(f"  Exclusions : {', '.join(e.libelle for e in p.exclusions) or 'aucune'}")
    print(f"  Types de page : {', '.join(t.nom for t in p.types_page) or 'aucun'}")
    _alertes(p)
    return 0


def cmd_references(espace: Path, args) -> int:
    fichier = Path(args.fichier) if args.fichier else espace / "references" / "suivi.toml"
    profil = _profil(espace, args.profil) if args.profil else None
    b = charger_references(connecter(chemin_base(espace)), fichier, profil)
    print(f"Références chargées depuis {fichier.name} : {b.problemes} problématiques, {b.constats} constats, "
          f"{b.transmissions_ajoutees} transmissions ajoutées ({b.transmissions_existantes} déjà connues), "
          f"{b.points} points en attente.")
    if b.problemes_absents_du_releve:
        print(f"  ⚠ En base mais absentes du relevé : {', '.join(b.problemes_absents_du_releve)} "
              "(non supprimées automatiquement).")
    return 0


def cmd_importer(espace: Path, args) -> int:
    profil = _profil(espace, args.profil)
    n = importer_dossier(
        connecter(chemin_base(espace)), espace, args.collecte, Path(args.dossier), Path(args.manifeste),
        profil=profil.nom, origine="fictif" if args.fictif else "import", description=args.description or "",
    )
    print(f"{n} pages importées dans la collecte « {args.collecte} » (aucune requête réseau).")
    return 0


def cmd_extraire(espace: Path, args) -> int:
    profil = _profil(espace, args.profil)
    _alertes(profil)
    b = extraire_collecte(connecter(chemin_base(espace)), espace, args.collecte, profil)
    print(f"Extraction : {b.pages_extraites} pages extraites, {b.pages_ignorees} ignorées, {len(b.erreurs)} erreurs.")
    for e in b.erreurs[:20]:
        print(f"  ✗ {e}")
    return 1 if b.erreurs else 0


def lire_liste_urls(chemin: Path) -> list[str]:
    """Une URL par ligne ; lignes vides et commentaires (#) ignorés ; texte après l'URL ignoré."""
    urls = []
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        ligne = ligne.split("#", 1)[0].strip()
        if ligne:
            urls.append(ligne.split()[0])
    return urls


def cmd_collecter(espace: Path, args) -> int:
    profil = _profil(espace, args.profil)
    urls = lire_liste_urls(Path(args.urls)) if args.urls else None
    try:
        b = collecter(
            connecter(chemin_base(espace)), espace, profil, args.collecte,
            autorisation_explicite=args.autorisation_explicite, limite=args.limite,
            description=args.description or "", nature=args.nature, urls_imposees=urls,
            max_redirections=args.redirections,
        )
    except CollecteRefusee as e:
        print(f"Collecte refusée : {e}", file=sys.stderr)
        return 2
    print(f"Collecte « {b.collecte_id} » : {b.pages_enregistrees}/{b.urls_trouvees} pages, {b.erreurs} erreurs, "
          f"{b.ignorees_robots} exclues par robots.txt, {b.hors_domaine} hors domaine, {b.requetes} requêtes GET.")
    for de, vers in b.redirections_non_suivies:
        print(f"  ↪ redirection non suivie : {de} → {vers}")
    if b.fichier_journal:
        print(f"Journal des requêtes : {b.fichier_journal}")
    return 0


def cmd_comparer(espace: Path, args) -> int:
    comp = comparer(connecter(chemin_base(espace)), args.avant, args.apres)
    dossier = nouveau_dossier_resultats(espace, f"comparaison_{args.avant}_{args.apres}")
    exporter(comp, dossier)
    print(f"{len(comp.ajoutees)} pages ajoutées, {len(comp.supprimees)} supprimées, "
          f"{comp.pages_modifiees} modifiées ({len(comp.modifications)} changements).")
    print(f"Détail : {dossier}")
    return 0


def cmd_controler(espace: Path, args) -> int:
    dossier = nouveau_dossier_resultats(espace, f"controle-extraction_{args.collecte}")
    for f in generer_controle(connecter(chemin_base(espace)), args.collecte, dossier):
        print(f"Créé : {f}")
    return 0


def cmd_verifier(espace: Path, args) -> int:
    dossier = nouveau_dossier_resultats(espace, f"verification_{args.collecte}")
    for f in generer_verification(connecter(chemin_base(espace)), espace, args.collecte, dossier):
        print(f"Créé : {f}")
    return 0


def cmd_interface(espace: Path, args) -> int:
    from .interface import lancer  # dépendances web chargées seulement ici

    lancer(espace, args.collecte, args.port, args.auteur or "")
    return 0


def cmd_sauvegarder(espace: Path, args) -> int:
    print(f"Sauvegarde créée : {sauvegarder(espace)}")
    return 0


def cmd_restaurer(espace: Path, args) -> int:
    c = restaurer(Path(args.archive), Path(args.vers))
    print(f"Restauration dans {args.vers} : {c.fichiers} fichiers ({c.octets / 1e6:.1f} Mo) vérifiés.")
    for dossier, n in sorted(c.dossiers.items()):
        print(f"  {dossier:<16} {n} fichier(s)")
    if c.base:
        print(f"  Base : schéma v{c.base['schema']}, intégrité {c.base['integrite']}, "
              f"{sum(c.base['lignes'].values())} lignes au total")
    for e in c.erreurs:
        print(f"  ✗ {e}")
    print("Restauration conforme." if c.ok else "Restauration NON conforme.")
    return 0 if c.ok else 1


def construire_parseur() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="audit", description="Logiciel d'audit qualité, SEO et marketing.")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--espace", help="chemin de l'espace de travail (sinon AUDIT_ESPACE)")
    sp = ap.add_subparsers(dest="commande", required=True, metavar="commande")

    sp.add_parser("initialiser", help="crée l'espace de travail et la base").set_defaults(f=cmd_initialiser)
    sp.add_parser("etat", help="résumé des collectes et du suivi").set_defaults(f=cmd_etat)

    p = sp.add_parser("profil", help="vérifie un profil de site")
    p.add_argument("profil")
    p.set_defaults(f=cmd_profil)

    p = sp.add_parser("references", help="charge le relevé de suivi (problématiques, constats…)")
    p.add_argument("--fichier", help="par défaut : references/suivi.toml")
    p.add_argument("--profil", help="profil dont les formats d'identifiants sont vérifiés")
    p.set_defaults(f=cmd_references)

    p = sp.add_parser("importer-dossier", help="importe des pages HTML locales (sans réseau)")
    p.add_argument("--collecte", required=True)
    p.add_argument("--profil", required=True)
    p.add_argument("--dossier", required=True)
    p.add_argument("--manifeste", required=True)
    p.add_argument("--description")
    p.add_argument("--fictif", action="store_true", help="marque la collecte comme données fictives")
    p.set_defaults(f=cmd_importer)

    p = sp.add_parser("extraire", help="(re)calcule l'extraction d'une collecte, sans réseau")
    p.add_argument("--collecte", required=True)
    p.add_argument("--profil", required=True)
    p.set_defaults(f=cmd_extraire)

    p = sp.add_parser("collecter", help="collecte le site (verrouillée par défaut)")
    p.add_argument("--collecte", required=True, help="identifiant, ex. 2026-12-15")
    p.add_argument("--profil", required=True)
    p.add_argument("--autorisation-explicite", action="store_true",
                   help="confirme que la collecte a été autorisée")
    p.add_argument("--limite", type=int)
    p.add_argument("--description")
    p.add_argument("--urls", help="fichier listant les URL à collecter (échantillon) au lieu des sitemaps")
    p.add_argument("--nature", choices=("standard", "essai", "reference"), default="standard")
    p.add_argument("--redirections", type=int, default=5,
                   help="nombre maximal de redirections suivies (0 : aucune, la destination est seulement notée)")
    p.set_defaults(f=cmd_collecter)

    p = sp.add_parser("controler", help="rapport et grille de contrôle humain de l'extraction")
    p.add_argument("--collecte", required=True)
    p.set_defaults(f=cmd_controler)

    p = sp.add_parser("verifier", help="vérification croisée de l'extraction contre le HTML brut (sans réseau)")
    p.add_argument("--collecte", required=True)
    p.set_defaults(f=cmd_verifier)

    p = sp.add_parser("interface", help="interface locale de validation de l'extraction (http://127.0.0.1)")
    p.add_argument("--collecte", required=True)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--auteur", help="nom inscrit avec chaque avis")
    p.set_defaults(f=cmd_interface)

    p = sp.add_parser("comparer", help="compare deux collectes")
    p.add_argument("avant")
    p.add_argument("apres")
    p.set_defaults(f=cmd_comparer)

    sp.add_parser("sauvegarder", help="archive datée de tout l'espace de travail, avec manifeste d'empreintes"
                  ).set_defaults(f=cmd_sauvegarder)

    p = sp.add_parser("restaurer", help="restaure et vérifie une sauvegarde dans un dossier neuf")
    p.add_argument("--archive", required=True)
    p.add_argument("--vers", required=True, help="dossier neuf ou vide (rien n'est jamais écrasé)")
    p.set_defaults(f=cmd_restaurer)
    return ap


def main(argv: list[str] | None = None) -> int:
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8")
    args = construire_parseur().parse_args(argv)
    try:
        espace = resoudre_espace(args.espace)
        return args.f(espace, args)
    except (EspaceIntrouvable, ProblematiqueCloturee, ValueError, FileNotFoundError, FileExistsError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

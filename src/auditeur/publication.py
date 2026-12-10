"""Vérification avant publication sur GitHub (dépôt public).

Bloque la publication si un fichier :
- porte une extension de données (base, CSV, Excel, archives, HTML brut…) ;
- est un fichier .env (sauf .env.exemple) ;
- dépasse la taille maximale ;
- contient un secret apparent (clé d'API, jeton, clé privée) ou une adresse e-mail ;
- contient un des motifs confidentiels listés dans l'espace privé
  (confidentialite/motifs_interdits.txt, une expression régulière par ligne).

Les messages indiquent le fichier, la ligne et la raison, jamais la valeur trouvée.

Utilisation :
    python -m auditeur.publication --index          # fichiers prêts à être validés (hook pre-commit)
    python -m auditeur.publication --suivis         # tous les fichiers suivis par Git
    python -m auditeur.publication --historique     # tout l'historique, messages et auteurs (hook pre-push)
    python -m auditeur.publication --installer-hooks
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .config import RACINE_DEPOT, EspaceIntrouvable, resoudre_espace

EXTENSIONS_INTERDITES = {
    ".sqlite", ".sqlite3", ".db", ".csv", ".tsv", ".xlsx", ".xls", ".ods", ".gz", ".zip", ".7z",
    ".jsonl", ".parquet", ".pdf", ".docx", ".pptx", ".key", ".pem", ".p12",
}
HTML_AUTORISE_SOUS = ("tests/fixtures/",)
TAILLE_MAX = 512 * 1024
FICHIER_MOTIFS_PRIVES = Path("confidentialite") / "motifs_interdits.txt"

MOTIFS_SECRETS = [
    ("clé Stripe", re.compile(r"\b[sr]k_(live|test)_[A-Za-z0-9]{8,}")),
    ("jeton GitHub", re.compile(r"\b(ghp|gho|ghs|ghu)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("clé AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("clé Google", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    ("jeton Slack", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("clé OpenAI/Anthropic", re.compile(r"\bsk-(ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("clé privée", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("mot de passe en clair", re.compile(r"(?i)\b(password|mot_de_passe|passwd|secret)\s*[:=]\s*['\"][^'\"]{6,}['\"]")),
]
MOTIF_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}\b")
DOMAINES_EMAIL_AUTORISES = ("example.com", "example.org", "exemple.test", ".test", "users.noreply.github.com")

# Ce fichier contient forcément les motifs qu'il recherche.
EXEMPTES_CONTENU = {"src/auditeur/publication.py"}


@dataclass
class Alerte:
    fichier: str
    ligne: int | None
    raison: str

    def __str__(self) -> str:
        return f"{self.fichier}{f':{self.ligne}' if self.ligne else ''} — {self.raison}"


def charger_motifs_prives(espace: Path) -> list[re.Pattern[str]]:
    chemin = espace / FICHIER_MOTIFS_PRIVES
    if not chemin.is_file():
        raise FileNotFoundError(f"Liste des motifs confidentiels introuvable : {chemin}")
    motifs = []
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#"):
            motifs.append(re.compile(ligne, re.IGNORECASE))
    return motifs


def _email_autorise(adresse: str) -> bool:
    domaine = adresse.rsplit("@", 1)[-1].lower()
    for d in DOMAINES_EMAIL_AUTORISES:
        if d.startswith("."):
            if domaine.endswith(d):
                return True
        elif domaine == d or domaine.endswith("." + d):
            return True
    return False


def verifier_contenu(nom: str, contenu: bytes, motifs_prives: list[re.Pattern[str]]) -> list[Alerte]:
    alertes: list[Alerte] = []
    chemin = PurePosixPath(nom)
    suffixes = "".join(chemin.suffixes).lower()
    ext = chemin.suffix.lower()
    manifeste_de_test = ext == ".csv" and nom.startswith(HTML_AUTORISE_SOUS)
    if (ext in EXTENSIONS_INTERDITES and not manifeste_de_test) or suffixes.endswith(".html.gz"):
        alertes.append(Alerte(nom, None, f"extension interdite ({ext})"))
    if chemin.name.lower().startswith(".env") and chemin.name != ".env.exemple":
        alertes.append(Alerte(nom, None, "fichier d'environnement (.env)"))
    if ext in (".html", ".htm") and not nom.startswith(HTML_AUTORISE_SOUS):
        alertes.append(Alerte(nom, None, "HTML hors des données de test fictives"))
    if len(contenu) > TAILLE_MAX:
        alertes.append(Alerte(nom, None, f"fichier trop volumineux ({len(contenu) // 1024} Ko)"))
    if b"\0" in contenu[:8000] or nom in EXEMPTES_CONTENU:
        return alertes
    texte = contenu.decode("utf-8", errors="replace")
    for numero, ligne in enumerate(texte.splitlines(), start=1):
        for libelle, motif in MOTIFS_SECRETS:
            if motif.search(ligne):
                alertes.append(Alerte(nom, numero, f"secret apparent : {libelle}"))
        for m in MOTIF_EMAIL.finditer(ligne):
            if not _email_autorise(m.group(0)):
                alertes.append(Alerte(nom, numero, "adresse e-mail"))
        for i, motif in enumerate(motifs_prives, start=1):
            if motif.search(ligne):
                alertes.append(Alerte(nom, numero, f"motif confidentiel n°{i} de la liste privée"))
    return alertes


def _git(racine: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=racine, check=True, capture_output=True).stdout


def fichiers_index(racine: Path) -> list[tuple[str, bytes]]:
    noms = _git(racine, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode("utf-8").split("\0")
    return [(n, _git(racine, "show", f":{n}")) for n in noms if n]


def fichiers_suivis(racine: Path) -> list[tuple[str, bytes]]:
    noms = _git(racine, "ls-files", "-z").decode("utf-8").split("\0")
    return [(n, (racine / n).read_bytes()) for n in noms if n and (racine / n).is_file()]


SUFFIXE_NOREPLY = "@users.noreply.github.com"


def verifier_historique(racine: Path, motifs_prives: list[re.Pattern[str]]) -> tuple[int, int, list[Alerte]]:
    """Contrôle tout l'historique : chaque version de chaque fichier de chaque commit,
    les messages de commit, les noms et les adresses e-mail des auteurs.

    Renvoie (nombre de commits, nombre de versions de fichiers, alertes).
    """
    alertes: list[Alerte] = []
    commits = _git(racine, "rev-list", "--all").decode("ascii").split()
    vus: set[tuple[str, str]] = set()
    for c in commits:
        for entree in _git(racine, "ls-tree", "-r", "-z", c).decode("utf-8").split("\0"):
            if not entree:
                continue
            meta, chemin = entree.split("\t", 1)
            _, type_objet, sha = meta.split()
            if type_objet != "blob" or (sha, chemin) in vus:
                continue
            vus.add((sha, chemin))
            for a in verifier_contenu(chemin, _git(racine, "cat-file", "blob", sha), motifs_prives):
                alertes.append(Alerte(f"{a.fichier} (commit {c[:7]})", a.ligne, a.raison))

    journal = _git(racine, "log", "--all", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e").decode("utf-8")
    for bloc in journal.split("\x1e"):
        bloc = bloc.strip("\n")
        if not bloc:
            continue
        h, nom_a, mail_a, nom_c, mail_c, message = bloc.split("\x1f", 5)
        for role, mail in (("auteur", mail_a), ("validateur", mail_c)):
            if not mail.lower().endswith(SUFFIXE_NOREPLY):
                alertes.append(Alerte(f"commit {h[:7]}", None, f"adresse e-mail du {role} autre que « noreply » GitHub"))
        texte = f"{nom_a}\n{nom_c}\n{message}".encode("utf-8")
        for a in verifier_contenu("message.txt", texte, motifs_prives):
            alertes.append(Alerte(f"commit {h[:7]} (auteur ou message)", None, a.raison))
    return len(commits), len(vus), alertes


HOOK = """#!/bin/sh
# Installé par auditeur.publication : vérification avant {quoi}.
if [ -x ".venv/Scripts/python.exe" ]; then PY=".venv/Scripts/python.exe"; else PY=".venv/bin/python"; fi
exec "$PY" -m auditeur.publication {option}
"""


def installer_hooks(racine: Path) -> list[Path]:
    dossier = racine / ".git" / "hooks"
    if not dossier.is_dir():
        raise FileNotFoundError("Dépôt Git introuvable : lancez d'abord « git init ».")
    installes = []
    for nom, quoi, option in (("pre-commit", "chaque commit", "--index"), ("pre-push", "chaque envoi", "--historique")):
        chemin = dossier / nom
        chemin.write_text(HOOK.format(quoi=quoi, option=option), encoding="utf-8", newline="\n")
        chemin.chmod(0o755)
        installes.append(chemin)
    return installes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="verifier-publication", description="Vérification avant publication.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--index", action="store_true", help="fichiers prêts à être validés")
    g.add_argument("--suivis", action="store_true", help="tous les fichiers suivis par Git")
    g.add_argument("--historique", action="store_true",
                   help="tout l'historique : fichiers de chaque commit, messages, auteurs (hook pre-push)")
    g.add_argument("--installer-hooks", action="store_true", help="installe les hooks pre-commit et pre-push")
    ap.add_argument("--espace", help="espace de travail (motifs confidentiels)")
    args = ap.parse_args(argv)
    racine = RACINE_DEPOT
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8")

    if args.installer_hooks:
        for h in installer_hooks(racine):
            print(f"Hook installé : {h}")
        return 0

    try:
        motifs = charger_motifs_prives(resoudre_espace(args.espace))
    except (EspaceIntrouvable, FileNotFoundError) as e:
        print(f"PUBLICATION BLOQUÉE : {e}", file=sys.stderr)
        print("Sans la liste des motifs confidentiels, la vérification ne peut pas être complète.", file=sys.stderr)
        return 2

    if args.historique:
        n_commits, n_versions, alertes = verifier_historique(racine, motifs)
        perimetre = f"{n_commits} commit(s), {n_versions} version(s) de fichiers, messages et auteurs"
    else:
        fichiers = fichiers_index(racine) if args.index else fichiers_suivis(racine)
        alertes = [a for nom, contenu in fichiers for a in verifier_contenu(nom, contenu, motifs)]
        perimetre = f"{len(fichiers)} fichier(s)"
    if alertes:
        print(f"PUBLICATION BLOQUÉE : {len(alertes)} alerte(s) — {perimetre}.", file=sys.stderr)
        for a in alertes:
            print(f"  - {a}", file=sys.stderr)
        return 1
    print(f"Vérification de publication : {perimetre} contrôlé(s), aucune alerte.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

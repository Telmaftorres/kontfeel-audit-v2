"""Conservation du HTML brut, octet pour octet, compressé en gzip.

Chemin : collectes/<collecte>/html/<2 premiers caractères>/<sha256 de l'URL>.html.gz
Le chemin enregistré en base est relatif à l'espace et utilise « / », pour
rester valable sous Windows comme sous macOS.
"""

from __future__ import annotations

import gzip
import hashlib
from pathlib import Path, PurePosixPath


def empreinte(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()


def chemin_brut_relatif(collecte_id: str, url_normalisee: str) -> str:
    h = hashlib.sha256(url_normalisee.encode("utf-8")).hexdigest()
    return str(PurePosixPath("collectes", collecte_id, "html", h[:2], f"{h}.html.gz"))


def ecrire_brut(espace: Path, relatif: str, contenu: bytes) -> str:
    """Écrit le contenu brut ; refuse d'écraser un fichier existant. Renvoie le sha256 du contenu."""
    cible = espace / PurePosixPath(relatif)
    cible.parent.mkdir(parents=True, exist_ok=True)
    with open(cible, "xb") as f:
        f.write(gzip.compress(contenu, mtime=0))
    return empreinte(contenu)


def lire_brut(espace: Path, relatif: str) -> bytes:
    return gzip.decompress((espace / PurePosixPath(relatif)).read_bytes())

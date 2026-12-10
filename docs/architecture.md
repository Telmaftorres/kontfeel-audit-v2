# Architecture

## Vue d'ensemble

```
┌──────────── dépôt public (code) ────────────┐     ┌──────── espace de travail privé ────────┐
│ src/auditeur/                               │     │ profils/<site>.toml   sélecteurs, règles │
│   collecte.py    sitemaps → HTML brut (GET) │────▶│ collectes/<id>/html/  HTML brut (gzip)   │
│   importation.py dossiers locaux → HTML brut│────▶│ base/audit.sqlite     données extraites  │
│   extraction.py  HTML brut → données        │◀───▶│ references/suivi.toml relevé du suivi    │
│   comparaison.py collecte A ↔ collecte B    │────▶│ resultats/<date>_<étape>/  exports       │
│   suivi.py       problématiques, décisions  │◀───▶│ decisions/            décisions du site  │
│   publication.py contrôle avant publication │◀────│ confidentialite/      motifs interdits   │
│   cli.py         commandes « audit … »      │     │ sauvegardes/          archives datées    │
└─────────────────────────────────────────────┘     └──────────────────────────────────────────┘
```

## Chaîne de traitement

1. **Collecte** (ou import) : les URL viennent des sitemaps ; chaque page est
   enregistrée octet pour octet, compressée, avec son statut HTTP, son type de
   contenu, son URL finale et l'empreinte SHA-256 du contenu. Une collecte
   porte un identifiant choisi (en général sa date) et n'est jamais réécrite.
2. **Extraction** : relue depuis le HTML brut, sans réseau. On peut la relancer
   après avoir changé les règles du profil : la collecte reste la même, seules
   les données extraites sont recalculées (`version_extraction` trace la
   version des règles du moteur).
3. **Exclusions** : les zones parasites déclarées dans le profil (fenêtres
   modales, blocs d'avis, etc.) sont repérées par sélecteur CSS. Leurs
   éléments restent relevés mais marqués `zone_exclue`, et sont écartés du
   texte éditorial, du décompte des titres principaux et des compteurs de
   comparaison.
4. **Suivi** : problématiques, constats et transmissions sont chargés depuis un
   relevé externe (identifiants conservés tels quels). Les anomalies et le
   journal des décisions s'y rattachent.
5. **Exports** : chaque exécution écrit dans un nouveau dossier
   `resultats/<AAAA-MM-JJ>_<étape>/` ; aucun fichier existant n'est remplacé.

## Compatibilité Windows / macOS

- Python 3.12 géré par `uv`, même version sur les deux systèmes (`.python-version`).
- Chemins construits avec `pathlib` ; en base, chemins relatifs à l'espace avec « / ».
- Noms des fichiers bruts dérivés d'un hachage : aucun caractère interdit selon le système.
- Textes en UTF-8 partout ; exports CSV en UTF-8 avec BOM et point-virgule (Excel en français).
- Fins de ligne normalisées par `.gitattributes`.
- Hooks Git compatibles avec les deux systèmes (détection de `.venv/Scripts` ou `.venv/bin`).

## Dépendances

| Paquet | Usage |
|---|---|
| `httpx` | requêtes HTTP (GET uniquement), faux serveur pour les tests |
| `selectolax` (moteur Lexbor) | analyse HTML rapide, sélecteurs CSS |
| `pytest` | tests (développement) |

La bibliothèque standard couvre le reste : `sqlite3`, `tomllib`, `xml.etree`, `csv`, `zipfile`.

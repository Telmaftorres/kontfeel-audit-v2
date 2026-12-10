# 0003 — HTML brut en fichiers, données en SQLite locale

**Statut** : adoptée (2026-12-10)

## Contexte

Il faut conserver le HTML exactement tel que reçu (preuve, ré-extraction),
interroger rapidement des centaines de pages et comparer plusieurs collectes.

## Décision

- HTML brut : un fichier gzip par page, `collectes/<id>/html/<xx>/<sha256 URL>.html.gz`,
  octets d'origine sans aucune transformation, création exclusive (jamais d'écrasement).
- Données extraites et suivi : base SQLite unique, schéma versionné par migrations.
- La base reste sur le disque local. Elle ne doit pas être ouverte depuis un
  dossier synchronisé (Drive, OneDrive, iCloud) : risque de corruption.
  La sauvegarde passe par `audit sauvegarder`, qui produit une archive datée
  cohérente (API de sauvegarde SQLite), à copier ensuite vers le Drive.

## Conséquences

- Aucune installation de serveur de base de données.
- Une collecte de quelques centaines de pages occupe quelques dizaines de Mo.
- Les collectes, jamais modifiées après écriture, se copient telles quelles.

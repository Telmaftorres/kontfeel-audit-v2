# 0008 — Collecte d'échantillon, nature des collectes, contrôle humain de l'extraction

**Statut** : adoptée (2026-12-10)

## Contexte

Avant toute collecte complète, les règles d'extraction d'un site doivent être
réglées et validées sur quelques pages représentatives, puis comparées au
contenu réellement affiché.

## Décision

- `audit collecter --urls <fichier>` collecte uniquement les URL listées
  (aucun sitemap lu), avec les mêmes verrous que la collecte complète.
- Chaque collecte a une **nature** (`standard`, `essai`, `reference`,
  migration 002) : un échantillon de réglage ne peut pas être confondu avec
  une collecte de référence.
- `audit controler` produit un rapport HTML (valeurs extraites, à lire à
  côté de la page réelle) et une grille CSV (une ligne par page et par
  critère, verdict et commentaire à remplir). Le rapport ne charge aucune
  ressource du site : les images sont données par lien.
- Mode de caractéristiques « puces » : listes « Libellé : valeur », valeur
  restituée telle quelle ; une puce sans séparateur garde son texte entier.

## Conséquences

- Le réglage d'un profil se fait sur une poignée de requêtes, puis hors ligne.
- La validation de l'extraction est tracée (grille remplie, dossier de résultats daté).

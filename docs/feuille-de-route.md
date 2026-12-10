# Feuille de route

## Étape 1 — Socle technique (faite)

Projet, base de données et modèle, moteur de collecte verrouillé, extraction,
exclusions, comparaison, suivi (problématiques, constats, décisions,
transmissions), sauvegarde, contrôles de confidentialité, tests sur données fictives.

## Étape 1 bis — Échantillon de réglage (outillage fait, collecte en attente d'autorisation)

Collecte d'un échantillon d'URL, réglage du profil hors ligne, contrôle
humain de l'extraction avec grille de validation (décision 0008).

## Étape 2 — Reprise de l'existant

- Étudier le format de l'ancien logiciel et des données de la collecte de référence.
- Écrire l'adaptateur d'import correspondant (sans réinterpréter les données historiques).
- Compléter le profil du site (sélecteurs des zones exclues, contenu principal,
  caractéristiques, types de page) à partir du HTML réellement collecté.
- Vérifier la concordance : nombre de pages, constats connus retrouvés.

## Étape 3 — Interface

Application web locale (navigateur, sans hébergement) en français :
consultation des pages collectées, recherche et filtres, fiche page (textes,
images, vidéos, métadonnées), visualisation des anomalies, prise de décision,
suivi des problématiques, comparaison de collectes, exports, paramètres et
sauvegardes. FastAPI + HTMX (décision 0007), construit module par module.

## Étape 4 — Contre-audits

Modules d'analyse ajoutés au fur et à mesure des besoins réels, problématique
par problématique, en commençant par celles en cours.

## Étape 5 — Optimisation SEO

Aide à l'optimisation des pages et des articles (méta-descriptions, titres,
maillage interne, textes alternatifs), à partir des données collectées.

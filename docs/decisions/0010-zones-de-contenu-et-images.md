# 0010 — Zones de contenu, double classification des images, complétude stricte

**Statut** : adoptée (2026-12-10) · complète [0009](0009-extraction-enrichie-et-verification.md)

## Contexte

Le texte d'une page mélange le contenu éditorial et d'autres types de texte :
appels à l'action, encadrés commerciaux répétés, widgets, produits associés,
FAQ… Le simple choix « inclus ou exclu » ne suffit pas. Certaines parties
doivent être isolées du texte éditorial principal sans être perdues. D'autres
(la FAQ, les encadrés informatifs) doivent rester exploitables par l'analyse
éditoriale.

Pour les images, un seul classement mélangeait deux questions indépendantes :
l'emplacement (où et à quoi sert l'image) et la nature (ce qu'elle représente).

## Décision

- **Zones de contenu** (`[[zones]]` du profil) : catégorie, libellé, sélecteur,
  et indicateur `analyse_editoriale`. Le texte d'une zone est retiré du texte
  éditorial principal et conservé à part (table `segment`), tout comme celui
  des exclusions. Rien n'est supprimé du HTML brut. Une zone placée dans une
  exclusion reste exclue. Les titres, liens et images portent la catégorie de
  la zone qui les contient (colonne `zone`).
- **Complétude stricte** : texte éditorial + segments = tout le texte du contenu
  principal. La vérification croisée compte les mots, puis les caractères, de
  part et d'autre. Tout mot perdu ou ajouté rend le contrôle « incorrect ». Le
  texte situé hors du contenu principal, de l'en-tête, du pied, de la
  navigation et des fenêtres est signalé pour un contrôle humain.
- **Images, deux dimensions indépendantes** :
  - *fonction* (emplacement) : bandeau, galerie, miniature, carte_produit,
    carte_realisation, illustration_article, navigation, logo, decoration ;
    attribuée par les sélecteurs du profil (`[[fonctions_images]]`), sinon par
    une heuristique prudente (logo, décoration, navigation, ou « non classée ») ;
  - *nature* : photographie, illustration, rendu_3d, montage, pictogramme,
    non_determinee. **Jamais déduite** du nom de fichier ni de l'emplacement :
    elle vaut `non_determinee` à l'extraction et se qualifie à l'œil.
- **Liens sans href** : un `<a>` dont l'URL est encodée dans un attribut
  `data-*` et ouverte par script est relevé (type `sans_href`), sans être décodé.
- **Contrôles non vérifiables** : chacun précise si un navigateur avec JavaScript
  serait nécessaire et s'il bloque une collecte complète. Un contenu est jugé
  injecté par script s'il y a des `<template>` ou des composants personnalisés
  dans le contenu principal, ou si ce contenu compte très peu de mots.
- **Observations provisoires** : les ALT vides, les sauts de niveau de titre
  et les écarts de fil d'Ariane sont des relevés à qualifier, jamais des
  anomalies confirmées. Un ALT vide dans un lien ou un bouton déjà libellé, ou
  sur une image sans source (remplie par script), est signalé comme tel.
- Le texte identique d'une page à l'autre (au moins 3 pages, 8 mots ou plus)
  est signalé comme candidat « encadré générique ».

## Conséquences

- La version d'extraction passe à 3 (migration 005, renommage `image.categorie` → `fonction`).
- L'analyse éditoriale peut porter, au choix, sur le texte principal seul ou sur
  le texte principal et les zones marquées `analyse_editoriale`.

# Modèle de données

Base SQLite locale (`base/audit.sqlite` dans l'espace de travail). Le schéma
est versionné par des migrations numérotées (`src/auditeur/migrations/`),
appliquées automatiquement à l'ouverture.

## Collectes et pages

| Table | Contenu |
|---|---|
| `collecte` | identifiant choisi (ex. une date), profil, origine (`collecte`, `import`, `fictif`), nature (`standard`, `essai`, `reference`), début, fin |
| `page` | une ligne par URL et par collecte : URL d'origine, URL normalisée (clé de comparaison), URL finale, statut HTTP, type de contenu, date, chemin du HTML brut, SHA-256, taille, erreur éventuelle |

## Extraction (recalculable)

| Table | Contenu |
|---|---|
| `page_extraite` | type de page, langue, titre, méta-description, robots, canonical, Open Graph, premier H1 éditorial et nombre de H1, fil d'Ariane, texte éditorial, nombre de mots, zones exclues trouvées |
| `titre` | H1 à H6 dans l'ordre du document |
| `lien` | href, URL absolue, texte, type (web, ancre, mailto, tel…), interne ou externe, rel |
| `image` | src (y compris chargement différé), URL absolue, alt, **présence** de l'attribut alt (absent ≠ vide), title, dimensions |
| `video` | balise `video` ou iframe d'une plateforme vidéo |
| `caracteristique` | libellé / valeur des caractéristiques techniques, valeur restituée sans modification (règle du profil : tableau, liste de définitions ou puces « Libellé : valeur ») |
| `donnee_structuree` | JSON-LD brut, types déclarés, validité |

Les tables `titre`, `lien`, `image` et `video` portent une colonne
`zone_exclue` : vide si l'élément appartient au contenu éditorial, sinon le
libellé de l'exclusion qui le contient.

## Suivi de l'audit

| Table | Contenu | Règle |
|---|---|---|
| `probleme` | code, intitulé, statut (`a_venir`, `en_cours`, `termine_transmis`, `inconnu`) | code repris de la référence externe |
| `constat` | identifiant, problématique, intitulé, URL, statut | identifiant repris tel quel, jamais généré |
| `anomalie` | collecte, problématique, famille, constat lié, page, description, certitude (`certain`, `probable`, `a_verifier`), correction complémentaire | refusée sur une problématique close, sauf correction complémentaire explicite |
| `decision` | anomalie ou constat, valeur, commentaire, auteur, date | **ajout seul** : ni modification ni suppression (verrou en base) ; la plus récente fait foi |
| `transmission` | référence, problématique, fichier, destinataire, date, SHA-256 | **immuable** (verrou en base) |
| `point_suivi` | points mis de côté pour plus tard | clé stable, rechargeable sans doublon |

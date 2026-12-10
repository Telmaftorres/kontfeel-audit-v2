# Décisions techniques

Une fiche par décision : contexte, décision, conséquences. Une décision n'est
jamais réécrite ; si elle change, une nouvelle fiche la remplace et l'indique.

Les décisions propres au site audité (sélecteurs, règles métier) sont
consignées dans l'espace de travail privé, dossier `decisions/`.

| N° | Décision | Statut |
|---|---|---|
| [0001](0001-python-uv.md) | Python 3.12 et uv | adoptée |
| [0002](0002-moteur-public-espace-prive.md) | Moteur public, espace de travail privé | adoptée |
| [0003](0003-stockage.md) | HTML brut en fichiers, données en SQLite locale | adoptée |
| [0004](0004-collecte-verrouillee.md) | Collecte en lecture seule, doublement verrouillée, séparée de l'extraction | adoptée |
| [0005](0005-identifiants-et-journal.md) | Identifiants externes conservés, journal en ajout seul | adoptée |
| [0006](0006-controle-publication.md) | Liste blanche Git et contrôle avant publication | adoptée |
| [0007](0007-interface.md) | Interface : application web locale (FastAPI + HTMX) | adoptée |
| [0008](0008-echantillon-et-controle.md) | Collecte d'échantillon, nature des collectes, contrôle humain de l'extraction | adoptée |
| [0009](0009-extraction-enrichie-et-verification.md) | Extraction enrichie, journal des requêtes, vérification croisée | adoptée |
| [0010](0010-zones-de-contenu-et-images.md) | Zones de contenu, fonction et nature des images, complétude stricte | adoptée |
| [0011](0011-validation-et-sauvegardes.md) | Interface de validation, avis humains, sauvegarde et restauration vérifiées | adoptée |

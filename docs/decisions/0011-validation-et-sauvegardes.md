# 0011 — Interface de validation, avis humains, sauvegarde et restauration vérifiées

**Statut** : adoptée (2026-12-10) · premier module de l'interface prévue par [0007](0007-interface.md)

## Décision

- **Interface locale de validation** (`audit interface --collecte <id>`) :
  application FastAPI servie sur `127.0.0.1` uniquement. Les contrôles sont
  regroupés par règle commune : type de page, fonction des images, catégorie de
  zone, contrôle non vérifiable… Le bouton « valider la règle » confirme d'un
  coup les éléments ordinaires encore sans avis. Les **exceptions** restent en
  tête et se tranchent une par une ; elles ne sont jamais validées en bloc. La
  nature des images se qualifie image par image, ou par sélection.
- Pour ce module, l'interactivité tient en quelques lignes de JavaScript natif
  (`fetch`). HTMX reste possible pour les modules suivants s'il apporte
  quelque chose. L'interface ne charge **aucune ressource extérieure** (ni CDN,
  ni image du site audité) : les pages et les images ne s'ouvrent que sur un
  clic.
- **Avis humains** : table `validation`, en ajout seul (verrou en base).
  L'avis le plus récent fait foi, et seules les valeurs prévues sont acceptées.
  Les avis s'exportent en CSV. Qualifier une observation ne crée aucun constat.
- **Sauvegarde complète** (`audit sauvegarder`) : tout l'espace de travail
  (base, HTML brut et journaux des collectes, imports, réglages, références,
  décisions, résultats, outils privés), sauf les archives précédentes. Un
  manifeste donne l'empreinte SHA-256 de chaque fichier, la version du schéma
  et le nombre de lignes par table.
- **Restauration** (`audit restaurer --archive … --vers …`) : uniquement dans un
  dossier neuf ou vide. Elle vérifie chaque empreinte, l'intégrité SQLite et
  le nombre de lignes, et refuse les chemins suspects contenus dans l'archive.
- **Collecte** : le `robots.txt` et chaque sitemap lus sont conservés tels quels
  dans `collectes/<id>/annexes/`, ce qui rend la liste des URL collectées traçable.

## Conséquences

- Une archive contient des données privées. Elle se range uniquement dans
  l'espace privé ou sur un stockage privé, jamais dans le dépôt (le contrôle
  de publication bloque déjà les `.zip`).

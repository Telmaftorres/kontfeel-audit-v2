# 0002 — Moteur public, espace de travail privé

**Statut** : adoptée (2026-12-10)

## Contexte

Le code est sauvegardé sur un dépôt GitHub public. Les données collectées,
les règles propres au site audité, les constats et les décisions sont
confidentiels.

## Décision

- Le dépôt ne contient que le moteur générique : aucun nom de site, de client
  ou de personne, aucun sélecteur propre à un site.
- Tout ce qui est propre au site vit dans un espace de travail privé, hors du
  dépôt, désigné par `AUDIT_ESPACE` (fichier `.env`, non publié) :
  profils, collectes, base, références, décisions, résultats, sauvegardes.
- Le comportement propre à un site est décrit par un **profil** TOML
  (domaines, sitemaps, sélecteurs, exclusions, types de page, format des
  identifiants), chargé par le moteur.

## Conséquences

- Le moteur est réutilisable pour d'autres sites.
- L'espace privé se sauvegarde séparément (Drive professionnel), indépendamment du code.
- Les tests n'utilisent que des données fictives.

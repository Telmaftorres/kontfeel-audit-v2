# 0004 — Collecte en lecture seule, doublement verrouillée, séparée de l'extraction

**Statut** : adoptée (2026-12-10)

## Contexte

Le site audité ne doit jamais être modifié, et aucune collecte ne doit être
lancée sans autorisation explicite.

## Décision

- Le moteur n'émet que des requêtes **GET** ; il n'envoie aucun formulaire.
- Double verrou : `collecte_autorisee = true` dans le profil **et** option
  `--autorisation-explicite` à l'appel. Les profils sont créés verrouillés.
- Politesse : `robots.txt` respecté, délai entre requêtes (minimum imposé
  0,5 s, 2 s par défaut), agent utilisateur identifiable.
- Une collecte existante n'est jamais complétée ni réécrite : une nouvelle
  collecte porte un nouvel identifiant.
- L'extraction est une étape distincte, sans réseau, relançable à volonté.

## Conséquences

- Modifier une règle d'extraction ne nécessite jamais de recollecter.
- Les tests de collecte utilisent un faux serveur en mémoire (`httpx.MockTransport`).

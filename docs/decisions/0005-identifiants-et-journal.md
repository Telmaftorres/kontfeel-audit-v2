# 0005 — Identifiants externes conservés, journal en ajout seul

**Statut** : adoptée (2026-12-10)

## Contexte

Les problématiques et constats ont des identifiants déjà utilisés dans la
référence externe et dans les échanges. Des fichiers de corrections ont déjà
été transmis et ne doivent pas être rouverts.

## Décision

- Codes de problématique et identifiants de constat : repris tels quels
  depuis le relevé de suivi, jamais générés ni renumérotés ; leur format est
  vérifié par une expression régulière du profil.
- Une problématique au statut `termine_transmis` n'accepte plus d'anomalie,
  sauf correction **complémentaire** explicitement marquée.
- Décisions : journal en ajout seul (déclencheurs SQLite interdisant
  modification et suppression) ; la plus récente fait foi, l'historique reste.
- Transmissions : immuables une fois enregistrées.
- Recharger le relevé de suivi met à jour sans créer de doublon.

## Conséquences

- Traçabilité complète de qui a décidé quoi et quand.
- Corriger une décision = en enregistrer une nouvelle.

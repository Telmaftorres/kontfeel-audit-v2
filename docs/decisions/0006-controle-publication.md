# 0006 — Liste blanche Git et contrôle avant publication

**Statut** : adoptée (2026-12-10)

## Contexte

Le dépôt est public ; une erreur de publication est difficile à rattraper
(copies, caches, historique Git).

## Décision

- `.gitignore` en liste blanche : seuls `src/`, `tests/`, `docs/` et quelques
  fichiers de configuration peuvent être suivis ; extensions de données exclues partout.
- Contrôle automatique (`python -m auditeur.publication`) en hook pre-commit
  et pre-push : extensions, `.env`, taille, secrets, e-mails, motifs
  confidentiels de la liste privée. Sans liste privée, la publication est bloquée.
- Les messages d'alerte ne reproduisent jamais la valeur détectée.
- Identité Git : adresse « noreply » GitHub.

## Conséquences

- Les hooks doivent être réinstallés sur chaque nouvelle copie du dépôt
  (`--installer-hooks`).
- Un faux positif se corrige en reformulant le fichier, pas en contournant le contrôle.

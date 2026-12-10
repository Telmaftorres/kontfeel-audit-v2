# Confidentialité et publication

Le dépôt est public. Il ne contient que le moteur générique, des tests sur
données fictives et la documentation technique.

## Ce qui reste hors du dépôt

Dans l'espace de travail privé (chemin indiqué par `AUDIT_ESPACE` dans `.env`) :

- les profils de site (domaines, sélecteurs, règles d'exclusion) ;
- le HTML collecté, la base de données, les résultats et exports ;
- le relevé de suivi, les constats, les décisions et les fichiers transmis ;
- les documents internes et la liste des motifs confidentiels.

## Trois protections successives

1. **`.gitignore` en liste blanche** : tout est ignoré sauf `src/`, `tests/`,
   `docs/` et quelques fichiers de configuration. Même dans ces dossiers, les
   extensions de données (`.sqlite`, `.csv`, `.xlsx`, `.gz`, `.zip`, `.pdf`…)
   et les fichiers `.env` sont exclus.
2. **Hook pre-commit** : avant chaque commit, `auditeur.publication --index`
   contrôle les fichiers prêts à être validés.
3. **Hook pre-push** : avant chaque envoi, `auditeur.publication --historique`
   contrôle **tout l'historique** : chaque version de chaque fichier de chaque
   commit (une donnée ajoutée puis effacée reste dans l'historique), les
   messages de commit, les noms d'auteurs, et exige des adresses e-mail
   « noreply » GitHub.

Le contrôle bloque : extensions de données, `.env`, HTML hors des données de
test, fichiers de plus de 512 Ko, secrets apparents (clés d'API, jetons, clés
privées, mots de passe), adresses e-mail réelles, et tout motif de la liste
privée `confidentialite/motifs_interdits.txt` (nom du client, domaine,
format des identifiants internes, noms de personnes…). Cette liste étant
elle-même confidentielle, elle reste dans l'espace privé ; sans elle, la
publication est bloquée.

## Règles de travail

- Relire la liste des fichiers (`git status`, `git diff --cached`) avant chaque commit.
- Ne jamais contourner les hooks (`--no-verify`).
- Les données de test sont inventées et identifiées comme telles (domaine en `.test`).
- L'identité Git utilise l'adresse « noreply » de GitHub, pas une adresse personnelle.

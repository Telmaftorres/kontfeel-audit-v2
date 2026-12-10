# 0009 — Extraction enrichie, journal des requêtes et vérification croisée

**Statut** : adoptée (2026-12-10)

## Contexte

Le contrôle d'une extraction doit répondre à cette question : le moteur a-t-il
restitué fidèlement le HTML source ? Il faut aussi distinguer une erreur du
moteur d'une particularité du site. Une simple relecture humaine ne suffit
pas sur des pages de plusieurs centaines d'éléments.

## Décision

- **Collecte** : aucune redirection n'est suivie implicitement. Au plus
  `--redirections n` redirections sont suivies, et seulement vers les domaines
  du profil. Chaque requête est inscrite dans `collectes/<id>/journal_requetes.jsonl`
  (méthode, rôle, URL, statut, durée, taille, redirection, erreur). Le journal
  est écrit même en cas d'erreur. Si robots.txt est inaccessible (401, 403,
  5xx ou erreur réseau), la collecte est refusée.
- **Extraction** (migrations 003 et 004) : pour chaque lien, titre et image, la zone
  de la page où il se trouve (navigation, aside, dialogue, principal, en-tête, pied) ;
  pour les images, la catégorie (sélecteurs du profil, sinon heuristique), le mode
  de chargement (normal, différé par attribut, différé par script) et le srcset ;
  les blocs répétés définis par le profil (table `bloc`) ; les dates de publication
  et de modification (JSON-LD, puis meta `article:*`, puis `<time>`) ; toutes les
  balises Open Graph ; un type de page déterminé par motif d'URL, sélecteur ou
  profondeur du fil d'Ariane.
- **Vérification croisée** (`audit verifier --collecte <id>`) : chaque page est
  relue avec un second analyseur indépendant (`html.parser` de la bibliothèque
  standard, au lieu de Lexbor). Chaque champ reçoit l'un de ces statuts :
  *Conforme au HTML source*, *Incorrectement extrait*, *Absent dans la source*,
  *Non vérifiable* (rendu JavaScript, emplacement à l'écran) ou *À vérifier
  manuellement*. Le texte éditorial est contrôlé dans les deux sens : rien
  d'inventé (fidélité), et les lignes de `<main>` non retenues sont listées
  (complétude, pour vérifier qu'elles relèvent bien des zones exclues).
- Le rapport distingue les erreurs du moteur, les anomalies éventuelles du site
  (observations factuelles, jamais des constats) et les éléments à vérifier par
  un humain. Il accepte des sections propres au site audité, comme une comparaison
  avec une version antérieure, fournies par un script de l'espace privé.

## Conséquences

- Une erreur du moteur apparaît automatiquement, avant toute collecte complète.
- Les deux analyseurs peuvent diverger sur du HTML très mal formé. Une telle
  divergence apparaît comme « incorrect » et doit être examinée.
- Aucun JavaScript n'est exécuté : les contenus injectés après chargement restent
  « non vérifiables » tant qu'aucun rendu par navigateur n'est décidé.

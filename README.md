# Auditeur de site

Moteur d'audit qualité, SEO et marketing de sites web : collecte des pages à
partir des sitemaps, conservation du HTML brut, extraction des contenus
(titres, métadonnées, liens, images et textes alternatifs, vidéos,
caractéristiques techniques, fil d'Ariane, données structurées), comparaison
entre collectes et suivi des constats et des décisions.

Ce dépôt ne contient **que le moteur générique**. Les règles propres au site
audité, les données collectées, les constats, les décisions et les documents
internes vivent dans un **espace de travail privé**, hors du dépôt
(voir [docs/confidentialite.md](docs/confidentialite.md)).

## Installation (Windows et macOS)

Prérequis : [uv](https://docs.astral.sh/uv/) (installe Python 3.12 et les dépendances).

```bash
uv sync                          # crée .venv et installe tout
cp .env.exemple .env             # Windows : copy .env.exemple .env
# puis renseigner AUDIT_ESPACE dans .env
uv run audit initialiser         # crée l'espace de travail et la base
uv run python -m auditeur.publication --installer-hooks   # contrôles avant publication
uv run pytest                    # tests (données fictives uniquement)
```

## Commandes

| Commande | Rôle | Réseau |
|---|---|---|
| `audit initialiser` | crée l'espace de travail et la base | non |
| `audit etat` | résumé des collectes et du suivi | non |
| `audit profil <nom>` | vérifie un profil de site et signale les réglages manquants | non |
| `audit references` | charge le relevé de suivi (`references/suivi.toml`) | non |
| `audit importer-dossier` | importe des pages HTML locales avec un manifeste CSV | non |
| `audit extraire` | (re)calcule l'extraction d'une collecte depuis le HTML brut | non |
| `audit controler` | rapport et grille de contrôle humain de l'extraction | non |
| `audit verifier` | vérification croisée de l'extraction contre le HTML brut (5 statuts par champ) | non |
| `audit comparer A B` | compare deux collectes, export CSV dans `resultats/` | non |
| `audit interface --collecte X` | interface locale de validation (http://127.0.0.1:8765) | non |
| `audit sauvegarder` | archive datée de tout l'espace de travail, avec manifeste d'empreintes | non |
| `audit restaurer --archive A --vers D` | restaure une sauvegarde dans un dossier neuf et la vérifie | non |
| `audit collecter` | collecte le site (sitemaps ou `--urls` pour un échantillon) — **verrouillée par défaut** | oui (GET) |

La collecte exige deux autorisations distinctes : `collecte_autorisee = true`
dans le profil **et** l'option `--autorisation-explicite`. Elle n'envoie que
des requêtes GET, respecte `robots.txt` et un délai minimal entre requêtes.
Une collecte porte une nature (`standard`, `essai`, `reference`) qui
distingue les échantillons de réglage des collectes de référence.

Contrôles de publication : `python -m auditeur.publication --index`
(commit), `--historique` (avant envoi : tout l'historique, messages et auteurs).

## Documentation

- [Architecture](docs/architecture.md)
- [Modèle de données](docs/modele-donnees.md)
- [Confidentialité et publication](docs/confidentialite.md)
- [Décisions techniques](docs/decisions/)
- [Feuille de route](docs/feuille-de-route.md)

# 0007 — Interface : application web locale

**Statut** : proposée, à valider avant développement

## Contexte

L'interface doit être professionnelle, claire, en français, et permettre de
consulter les pages, filtrer, visualiser les anomalies, décider, suivre les
problématiques, comparer des collectes et exporter les corrections.
Elle doit fonctionner sous Windows et macOS, sans hébergement.

## Proposition

- Petit serveur local en Python (FastAPI) lisant la même base SQLite,
  ouvert dans le navigateur à l'adresse `http://127.0.0.1:…` uniquement.
- Pages générées côté serveur (gabarits Jinja) avec HTMX pour l'interactivité :
  pas de chaîne de compilation JavaScript à maintenir.
- Images affichées depuis les copies locales de l'espace de travail.
- Lancement : `uv run audit interface`.

## Alternatives écartées

- Application de bureau (Electron, Qt) : plus lourde à maintenir sur deux systèmes.
- Interface HTML statique avec export CSV : ne permet pas d'enregistrer
  directement les décisions dans la base.

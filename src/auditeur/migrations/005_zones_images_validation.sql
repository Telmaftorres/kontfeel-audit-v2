-- Zones de contenu, double classification des images, validations humaines.

-- Images : la « catégorie » devient la fonction (emplacement), et la nature
-- visuelle est une dimension distincte, jamais déduite automatiquement.
ALTER TABLE image RENAME COLUMN categorie TO fonction;
ALTER TABLE image ADD COLUMN nature TEXT NOT NULL DEFAULT 'non_determinee';
ALTER TABLE image ADD COLUMN zone TEXT;                  -- catégorie de la zone de contenu qui la contient

ALTER TABLE titre ADD COLUMN zone TEXT;
ALTER TABLE lien ADD COLUMN zone TEXT;

ALTER TABLE page_extraite ADD COLUMN nb_mots_zones INTEGER;  -- mots du contenu principal hors texte éditorial

-- Texte des zones de contenu et des exclusions, tenu à part du texte éditorial.
-- Texte éditorial + segments = tout le texte du contenu principal.
CREATE TABLE segment (
    id                 INTEGER PRIMARY KEY,
    page_id            INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre              INTEGER NOT NULL,
    categorie          TEXT NOT NULL,          -- catégorie de zone, ou « exclusion »
    libelle            TEXT NOT NULL,
    analyse_editoriale INTEGER NOT NULL DEFAULT 0,
    exclu              INTEGER NOT NULL DEFAULT 0,
    texte              TEXT NOT NULL,
    nb_mots            INTEGER NOT NULL
);
CREATE INDEX idx_segment_page ON segment(page_id);

-- Validations humaines (contrôles, règles communes, nature des images…).
-- Ajout seul : la plus récente pour une même cible fait foi.
CREATE TABLE validation (
    id          INTEGER PRIMARY KEY,
    collecte_id TEXT NOT NULL,
    type_cible  TEXT NOT NULL,                 -- controle, regle, nature_image, zone…
    cible       TEXT NOT NULL,                 -- clé stable de l'élément validé
    valeur      TEXT NOT NULL,                 -- valide, rejete, a_revoir, ou valeur qualifiée
    commentaire TEXT NOT NULL DEFAULT '',
    auteur      TEXT NOT NULL DEFAULT '',
    cree_le     TEXT NOT NULL
);
CREATE INDEX idx_validation_cible ON validation(collecte_id, type_cible, cible);

CREATE TRIGGER validation_sans_modification BEFORE UPDATE ON validation
BEGIN SELECT RAISE(ABORT, 'Une validation enregistrée ne se modifie pas : ajoutez-en une nouvelle.'); END;

CREATE TRIGGER validation_sans_suppression BEFORE DELETE ON validation
BEGIN SELECT RAISE(ABORT, 'Une validation enregistrée ne se supprime pas.'); END;

-- Redirections, dates, contexte des liens, détails des images, blocs répétés.

ALTER TABLE page ADD COLUMN redirections TEXT;          -- JSON : chaîne d'URL suivies (vide si aucune)
ALTER TABLE page ADD COLUMN redirection_vers TEXT;      -- en-tête Location d'une redirection non suivie

ALTER TABLE page_extraite ADD COLUMN date_publication TEXT;
ALTER TABLE page_extraite ADD COLUMN date_modification TEXT;
ALTER TABLE page_extraite ADD COLUMN source_dates TEXT;  -- d'où viennent les dates (meta, json-ld, time)

ALTER TABLE lien ADD COLUMN contexte TEXT;               -- zone de la page : entete, navigation, principal, pied, aside, autre
ALTER TABLE titre ADD COLUMN contexte TEXT;

ALTER TABLE image ADD COLUMN srcset TEXT;
ALTER TABLE image ADD COLUMN chargement TEXT;            -- normal, differe-attribut (loading=lazy), differe-script (data-src…)
ALTER TABLE image ADD COLUMN categorie TEXT;             -- classement par les règles du profil
ALTER TABLE image ADD COLUMN contexte TEXT;

-- Blocs répétés définis par le profil (ex. cartes produits) : un enregistrement par occurrence.
CREATE TABLE bloc (
    id          INTEGER PRIMARY KEY,
    page_id     INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre       INTEGER NOT NULL,
    type        TEXT NOT NULL,
    champs      TEXT NOT NULL,                           -- JSON {champ: texte}
    zone_exclue TEXT
);
CREATE INDEX idx_bloc_page ON bloc(page_id);

-- Schéma initial. Toutes les dates sont en ISO 8601 (UTC pour les horodatages).

-- ───────────── Collectes et pages brutes ─────────────

CREATE TABLE collecte (
    id           TEXT PRIMARY KEY,               -- ex. 2026-12-04 ; fourni par l'utilisateur
    profil       TEXT NOT NULL,
    origine      TEXT NOT NULL CHECK (origine IN ('collecte', 'import', 'fictif')),
    debut        TEXT,
    fin          TEXT,
    description  TEXT,
    cree_le      TEXT NOT NULL
);

CREATE TABLE page (
    id              INTEGER PRIMARY KEY,
    collecte_id     TEXT NOT NULL REFERENCES collecte(id),
    url             TEXT NOT NULL,                -- telle que trouvée (sitemap, manifeste)
    url_normalisee  TEXT NOT NULL,                -- clé de comparaison entre collectes
    url_finale      TEXT,                         -- après redirections éventuelles
    statut_http     INTEGER,
    type_contenu    TEXT,
    recupere_le     TEXT,
    fichier_brut    TEXT,                         -- chemin relatif à l'espace (séparateur /)
    sha256_brut     TEXT,
    taille_brut     INTEGER,
    erreur          TEXT,
    UNIQUE (collecte_id, url_normalisee)
);

-- ───────────── Extraction (recalculable à tout moment depuis le HTML brut) ─────────────

CREATE TABLE page_extraite (
    page_id             INTEGER PRIMARY KEY REFERENCES page(id) ON DELETE CASCADE,
    version_extraction  TEXT NOT NULL,
    extrait_le          TEXT NOT NULL,
    type_page           TEXT,
    langue              TEXT,
    titre               TEXT,
    meta_description    TEXT,
    meta_robots         TEXT,
    canonical           TEXT,
    og_titre            TEXT,
    og_description      TEXT,
    og_image            TEXT,
    h1                  TEXT,
    nb_h1               INTEGER,
    fil_ariane          TEXT,                     -- JSON : liste de libellés
    texte_editorial     TEXT,                     -- hors zones exclues et zones techniques
    nb_mots             INTEGER,
    zones_exclues       TEXT                      -- JSON : {libellé: nombre d'éléments}
);

-- zone_exclue : NULL si l'élément fait partie du contenu éditorial,
-- sinon le libellé de l'exclusion qui le contient (ex. fenêtre de devis).
CREATE TABLE titre (
    id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL, niveau INTEGER NOT NULL, texte TEXT, zone_exclue TEXT
);

CREATE TABLE lien (
    id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL, href TEXT, url_absolue TEXT, texte TEXT,
    type_lien TEXT, interne INTEGER, rel TEXT, zone_exclue TEXT
);

CREATE TABLE image (
    id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL, src TEXT, url_absolue TEXT,
    alt TEXT, alt_present INTEGER NOT NULL, titre TEXT, largeur TEXT, hauteur TEXT, zone_exclue TEXT
);

CREATE TABLE video (
    id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL, balise TEXT, src TEXT, url_absolue TEXT, titre TEXT, zone_exclue TEXT
);

CREATE TABLE caracteristique (
    id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL, libelle TEXT, valeur TEXT
);

CREATE TABLE donnee_structuree (
    id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES page(id) ON DELETE CASCADE,
    ordre INTEGER NOT NULL, format TEXT NOT NULL, types TEXT, contenu TEXT, valide INTEGER NOT NULL
);

CREATE INDEX idx_page_collecte ON page(collecte_id);
CREATE INDEX idx_titre_page ON titre(page_id);
CREATE INDEX idx_lien_page ON lien(page_id);
CREATE INDEX idx_image_page ON image(page_id);
CREATE INDEX idx_video_page ON video(page_id);
CREATE INDEX idx_carac_page ON caracteristique(page_id);
CREATE INDEX idx_ds_page ON donnee_structuree(page_id);

-- ───────────── Suivi de l'audit ─────────────
-- Les identifiants (codes de problématique, identifiants de constat) viennent
-- de la référence externe et ne sont jamais générés ni renumérotés ici.

CREATE TABLE probleme (
    code           TEXT PRIMARY KEY,
    intitule       TEXT,
    statut         TEXT NOT NULL CHECK (statut IN ('a_venir', 'en_cours', 'termine_transmis', 'inconnu')),
    notes          TEXT,
    mis_a_jour_le  TEXT NOT NULL
);

CREATE TABLE constat (
    id             TEXT PRIMARY KEY,
    probleme_code  TEXT REFERENCES probleme(code),
    intitule       TEXT,
    url            TEXT,
    statut         TEXT,
    origine        TEXT,
    notes          TEXT,
    mis_a_jour_le  TEXT NOT NULL
);

CREATE TABLE anomalie (
    id             INTEGER PRIMARY KEY,
    collecte_id    TEXT REFERENCES collecte(id),
    probleme_code  TEXT NOT NULL REFERENCES probleme(code),
    famille        TEXT,
    constat_id     TEXT REFERENCES constat(id),
    page_id        INTEGER REFERENCES page(id),
    url            TEXT,
    description    TEXT NOT NULL,
    certitude      TEXT NOT NULL CHECK (certitude IN ('certain', 'probable', 'a_verifier')),
    complementaire INTEGER NOT NULL DEFAULT 0,    -- correction complémentaire d'une problématique close
    donnees        TEXT,                          -- JSON libre
    cree_le        TEXT NOT NULL
);

-- Journal des décisions : on n'efface ni ne modifie jamais une décision,
-- on en ajoute une nouvelle. La décision courante est la plus récente.
CREATE TABLE decision (
    id           INTEGER PRIMARY KEY,
    anomalie_id  INTEGER REFERENCES anomalie(id),
    constat_id   TEXT REFERENCES constat(id),
    valeur       TEXT NOT NULL,
    commentaire  TEXT,
    decide_par   TEXT NOT NULL,
    decide_le    TEXT NOT NULL,
    CHECK (anomalie_id IS NOT NULL OR constat_id IS NOT NULL)
);

-- Fichiers transmis pour correction : immuables une fois enregistrés.
CREATE TABLE transmission (
    id             INTEGER PRIMARY KEY,
    reference      TEXT NOT NULL UNIQUE,
    probleme_code  TEXT NOT NULL REFERENCES probleme(code),
    fichier        TEXT,
    destinataire   TEXT,
    transmis_le    TEXT,
    sha256         TEXT,
    notes          TEXT,
    enregistre_le  TEXT NOT NULL
);

-- Points mis de côté pour plus tard.
CREATE TABLE point_suivi (
    id             INTEGER PRIMARY KEY,
    cle            TEXT NOT NULL UNIQUE,
    probleme_code  TEXT REFERENCES probleme(code),
    description    TEXT NOT NULL,
    origine        TEXT,
    mis_a_jour_le  TEXT NOT NULL
);

CREATE INDEX idx_anomalie_probleme ON anomalie(probleme_code);
CREATE INDEX idx_decision_anomalie ON decision(anomalie_id);

CREATE TRIGGER decision_sans_modification BEFORE UPDATE ON decision
BEGIN SELECT RAISE(ABORT, 'Une décision enregistrée ne se modifie pas : ajoutez-en une nouvelle.'); END;

CREATE TRIGGER decision_sans_suppression BEFORE DELETE ON decision
BEGIN SELECT RAISE(ABORT, 'Une décision enregistrée ne se supprime pas.'); END;

CREATE TRIGGER transmission_sans_modification BEFORE UPDATE ON transmission
BEGIN SELECT RAISE(ABORT, 'Une transmission ne se modifie pas : traitez le manque par une correction complémentaire.'); END;

CREATE TRIGGER transmission_sans_suppression BEFORE DELETE ON transmission
BEGIN SELECT RAISE(ABORT, 'Une transmission ne se supprime pas.'); END;

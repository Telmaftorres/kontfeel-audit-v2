-- Nature d'une collecte : distingue une collecte d'essai (échantillon, réglage
-- des sélecteurs) d'une collecte de référence servant aux contre-audits.
ALTER TABLE collecte ADD COLUMN nature TEXT NOT NULL DEFAULT 'standard'
    CHECK (nature IN ('standard', 'essai', 'reference'));

PRAGMA foreign_keys = ON;
PRAGMA trusted_schema = OFF;
PRAGMA journal_mode = WAL;
CREATE TABLE IF NOT EXISTS venue (
    id TEXT PRIMARY KEY,
    region TEXT NOT NULL,
    country TEXT NOT NULL,
    city TEXT NOT NULL,
    checked TEXT NOT NULL,
    lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180),
    data TEXT NOT NULL CHECK (json_valid(data)),
    listed INTEGER NOT NULL CHECK (listed IN (0,1))
) STRICT;
CREATE INDEX IF NOT EXISTS area ON venue(country, city, listed, checked);
CREATE INDEX IF NOT EXISTS scope ON venue(region, checked);
CREATE TABLE IF NOT EXISTS hold (
    id TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    since TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;
CREATE TABLE IF NOT EXISTS attempts (started INTEGER PRIMARY KEY) STRICT;
CREATE TABLE IF NOT EXISTS batch (
    region TEXT NOT NULL,
    imported TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    records INTEGER NOT NULL,
    withdrawn INTEGER NOT NULL
) STRICT;

-- Source membership only. A missing observation never proves closure.
-- No wall-clock values here, so two snapshots can be compared at the same cutoff.
CREATE VIEW IF NOT EXISTS venue_audit AS
SELECT v.id, v.country, v.city, v.region,
       json_extract(v.data, '$.district') AS district,
       json_extract(v.data, '$.street') AS street,
       v.checked, json_extract(v.data, '$.edited') AS edited,
       CASE WHEN h.id IS NOT NULL THEN 'held'
            WHEN v.listed = 0 THEN 'not_listed'
            ELSE 'listed_unverified'
       END AS snapshot_state
FROM venue AS v LEFT JOIN hold AS h ON h.id = v.id;

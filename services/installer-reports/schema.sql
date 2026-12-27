CREATE TABLE IF NOT EXISTS reports (
    signature TEXT PRIMARY KEY,
    created INTEGER NOT NULL,
    issue INTEGER
);

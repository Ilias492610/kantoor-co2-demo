CREATE TABLE users (
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('USER','ADMIN')),
    active INTEGER NOT NULL CHECK (active IN (0,1))
);
CREATE TABLE sessions (
    id_hash TEXT PRIMARY KEY, user_id TEXT REFERENCES users(id), expires_at TEXT NOT NULL,
    csrf_hash TEXT NOT NULL
);
CREATE INDEX session_expiry ON sessions(expires_at);
CREATE TABLE devices (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL CHECK (enabled IN (0,1))
);
CREATE TABLE configurations (
    device_id TEXT PRIMARY KEY REFERENCES devices(id),
    version INTEGER NOT NULL CHECK (version >= 1),
    co2_limit_ppm INTEGER NOT NULL CHECK (co2_limit_ppm BETWEEN 400 AND 2000), updated_at TEXT NOT NULL
);

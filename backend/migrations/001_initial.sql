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
CREATE TABLE measurements (
    id INTEGER PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id), boot_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence BETWEEN 0 AND 2147483647), measured_at TEXT, received_at TEXT NOT NULL,
    temp_c REAL NOT NULL CHECK (temp_c BETWEEN -40 AND 85),
    co2_ppm INTEGER NOT NULL CHECK (co2_ppm BETWEEN 1 AND 40000),
    simulated INTEGER NOT NULL CHECK (simulated IN (0,1)),
    UNIQUE (device_id, boot_id, sequence)
);
CREATE INDEX measurement_received ON measurements(device_id, received_at, id);
CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY, actor TEXT NOT NULL, device_id TEXT REFERENCES devices(id), event_type TEXT NOT NULL,
    at TEXT NOT NULL, request_id TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX audit_device ON audit_events(device_id, at);
CREATE INDEX audit_device_type ON audit_events(device_id, event_type, id);

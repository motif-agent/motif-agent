CREATE DATABASE support;
\connect support

CREATE TABLE orders (
    id integer PRIMARY KEY,
    customer text NOT NULL,
    total numeric(12, 2) NOT NULL,
    card_number text NOT NULL
);
INSERT INTO orders VALUES
    (1, 'kim', 129000, '4111-1111-1111-1111'),
    (2, 'lee', 54000, '5500-0000-0000-0004'),
    (3, 'park', 87000, '3400-0000-0000-009');

CREATE TABLE audit_events (
    sequence bigserial PRIMARY KEY,
    event_id text NOT NULL UNIQUE,
    run_id text NOT NULL,
    event_type text NOT NULL,
    operation_id text,
    occurred_at timestamptz NOT NULL,
    record jsonb NOT NULL
);
CREATE INDEX audit_events_run ON audit_events (run_id, sequence);

CREATE ROLE agent_reader LOGIN PASSWORD 'reader-pw';
GRANT CONNECT ON DATABASE support TO agent_reader;
GRANT SELECT (id, customer, total) ON orders TO agent_reader;
ALTER ROLE agent_reader SET default_transaction_read_only = on;
ALTER ROLE agent_reader SET statement_timeout = '5s';

CREATE ROLE agent_audit LOGIN PASSWORD 'audit-pw';
GRANT CONNECT ON DATABASE support TO agent_audit;
GRANT INSERT ON audit_events TO agent_audit;
GRANT USAGE ON SEQUENCE audit_events_sequence_seq TO agent_audit;

-- One row per received message, in receive order.
-- Control messages (e.g. END, KRAJ) and messages that do not match the
-- record layout are still stored, with the transaction columns left NULL.
CREATE TABLE IF NOT EXISTS received_message (
    id           BIGSERIAL     PRIMARY KEY,
    received_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    session_id   UUID          NOT NULL,        -- one TCP connection
    seq_no       INTEGER       NOT NULL,        -- message number within the connection
    raw_message  TEXT          NOT NULL,        -- full decoded payload
    msg_kind     VARCHAR(16)   NOT NULL
                 CHECK (msg_kind IN ('TRANSACTION', 'CONTROL', 'UNPARSED')),
    tx_type      VARCHAR(32),
    tx_id        VARCHAR(64),
    amount       NUMERIC(18, 2),                -- never float for money
    currency     CHAR(3)       CHECK (currency ~ '^[A-Z0-9]{3}$'),
    UNIQUE (session_id, seq_no),
    CHECK (msg_kind <> 'TRANSACTION'
           OR (tx_type IS NOT NULL AND tx_id IS NOT NULL
               AND amount IS NOT NULL AND currency IS NOT NULL))
);

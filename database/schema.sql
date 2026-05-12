-- SmartFlow AI Database Schema

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================
-- BACKTEST RUNS
-- ============================================================
CREATE TABLE IF NOT EXISTS backtest_runs (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    symbol          VARCHAR(20) NOT NULL DEFAULT 'NQ1!',
    ltf             VARCHAR(10) NOT NULL,
    htf             VARCHAR(10) NOT NULL,
    date_from       DATE NOT NULL,
    date_to         DATE NOT NULL,
    account_size    NUMERIC(15,2) NOT NULL,
    risk_pct        NUMERIC(5,2) NOT NULL,
    min_rr          NUMERIC(4,2) NOT NULL,
    min_confluences INTEGER NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING',  -- PENDING / RUNNING / COMPLETED / FAILED
    error_message   TEXT
);

-- ============================================================
-- BACKTEST RESULTS (one per run)
-- ============================================================
CREATE TABLE IF NOT EXISTS backtest_results (
    id                      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_id                  UUID NOT NULL REFERENCES backtest_runs(id) ON DELETE CASCADE,
    total_signals           INTEGER NOT NULL DEFAULT 0,
    total_trades            INTEGER NOT NULL DEFAULT 0,
    wins                    INTEGER NOT NULL DEFAULT 0,
    losses                  INTEGER NOT NULL DEFAULT 0,
    breakevens              INTEGER NOT NULL DEFAULT 0,
    win_rate                NUMERIC(5,2),
    avg_rr_achieved         NUMERIC(6,2),
    profit_factor           NUMERIC(8,2),
    max_consecutive_losses  INTEGER NOT NULL DEFAULT 0,
    max_drawdown_pct        NUMERIC(6,2),
    max_drawdown_points     NUMERIC(10,2),
    sharpe_ratio            NUMERIC(6,3),
    total_pnl_points        NUMERIC(12,2),
    total_pnl_usd           NUMERIC(15,2),
    best_session            VARCHAR(20),
    best_day_of_week        VARCHAR(10),
    equity_curve            JSONB  -- array of {timestamp, equity}
);

-- ============================================================
-- TRADES (backtest + live)
-- ============================================================
CREATE TABLE IF NOT EXISTS trades (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_id              UUID REFERENCES backtest_runs(id) ON DELETE CASCADE,  -- NULL for live trades
    is_live             BOOLEAN NOT NULL DEFAULT FALSE,
    signal_id           UUID,
    symbol              VARCHAR(20) NOT NULL DEFAULT 'NQ1!',
    direction           VARCHAR(10) NOT NULL,  -- LONG / SHORT
    entry_price         NUMERIC(12,2) NOT NULL,
    stop_loss           NUMERIC(12,2) NOT NULL,
    take_profit_1       NUMERIC(12,2) NOT NULL,
    take_profit_2       NUMERIC(12,2),
    planned_rr          NUMERIC(5,2),
    achieved_rr         NUMERIC(5,2),
    pnl_points          NUMERIC(10,2),
    pnl_usd             NUMERIC(12,2),
    contracts           NUMERIC(6,2),
    result              VARCHAR(10),           -- WIN / LOSS / BREAKEVEN / OPEN
    entry_time          TIMESTAMPTZ NOT NULL,
    exit_time           TIMESTAMPTZ,
    session             VARCHAR(20),
    confluences_used    JSONB,                 -- list of confluence names
    ibkr_order_id       INTEGER,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- SIGNALS (live analysis signals)
-- ============================================================
CREATE TABLE IF NOT EXISTS signals (
    id                      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    symbol                  VARCHAR(20) NOT NULL DEFAULT 'NQ1!',
    ltf                     VARCHAR(10) NOT NULL,
    htf                     VARCHAR(10) NOT NULL,
    direction               VARCHAR(10) NOT NULL,   -- LONG / SHORT
    state                   VARCHAR(30) NOT NULL,   -- SetupState enum
    entry_price             NUMERIC(12,2),
    stop_loss               NUMERIC(12,2),
    take_profit_1           NUMERIC(12,2),
    take_profit_2           NUMERIC(12,2),
    rr_ratio                NUMERIC(5,2),
    contracts               NUMERIC(6,2),

    -- SMC data snapshot
    htf_bias                JSONB,
    sweep                   JSONB,
    mss                     JSONB,
    bos                     JSONB,
    confluences             JSONB,

    -- AI analysis
    technical_score         NUMERIC(4,1),
    technical_validation    VARCHAR(10),     -- VALID / INVALID / WEAK
    technical_recommendation VARCHAR(10),   -- ENTER / WAIT / AVOID
    technical_reasoning     TEXT,
    news_sentiment          VARCHAR(10),     -- BULLISH / BEARISH / NEUTRAL
    news_risk_level         VARCHAR(10),     -- LOW / MEDIUM / HIGH
    news_recommendation     VARCHAR(30),     -- PROCEED / CAUTION / AVOID DUE TO NEWS
    news_summary            TEXT,
    high_impact_news        JSONB,

    -- Final decision
    final_decision          VARCHAR(40),     -- ENTER / ENTER WITH CAUTION / HOLD / WAIT / INVALID
    session                 VARCHAR(20),
    priority                VARCHAR(10),     -- HIGH / MEDIUM / LOW

    expired                 BOOLEAN NOT NULL DEFAULT FALSE,
    expiry_reason           VARCHAR(50)
);

-- ============================================================
-- LIQUIDITY LEVELS (persistent across sessions)
-- ============================================================
CREATE TABLE IF NOT EXISTS liquidity_levels (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    symbol          VARCHAR(20) NOT NULL DEFAULT 'NQ1!',
    timeframe       VARCHAR(10) NOT NULL,
    level_type      VARCHAR(20) NOT NULL,   -- PDL / PDH / EQL / EQH / SwingLow / SwingHigh / SessionLow / SessionHigh
    side            VARCHAR(5) NOT NULL,    -- SSL / BSL
    price           NUMERIC(12,2) NOT NULL,
    formed_at       TIMESTAMPTZ NOT NULL,
    status          VARCHAR(10) NOT NULL DEFAULT 'INTACT',  -- INTACT / SWEPT
    swept_at        TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- SETTINGS (user preferences, persisted)
-- ============================================================
CREATE TABLE IF NOT EXISTS user_settings (
    id                  SERIAL PRIMARY KEY,
    account_size        NUMERIC(15,2) NOT NULL DEFAULT 100000,
    risk_pct            NUMERIC(5,2) NOT NULL DEFAULT 1.0,
    min_rr              NUMERIC(4,2) NOT NULL DEFAULT 2.0,
    entry_tf            VARCHAR(10) NOT NULL DEFAULT '5m',
    htf_tf              VARCHAR(10) NOT NULL DEFAULT '1D',
    min_confluences     INTEGER NOT NULL DEFAULT 2,
    news_sensitivity    VARCHAR(10) NOT NULL DEFAULT 'HIGH',
    session_filter      JSONB NOT NULL DEFAULT '["LONDON","NY_OPEN"]',
    ibkr_host           VARCHAR(100) NOT NULL DEFAULT '127.0.0.1',
    ibkr_port           INTEGER NOT NULL DEFAULT 7497,
    ibkr_client_id      INTEGER NOT NULL DEFAULT 1,
    paper_mode          BOOLEAN NOT NULL DEFAULT TRUE,
    sound_alerts        BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Insert default settings row
INSERT INTO user_settings (id) VALUES (1) ON CONFLICT DO NOTHING;

-- ============================================================
-- INDEXES
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_trades_run_id ON trades(run_id);
CREATE INDEX IF NOT EXISTS idx_trades_live ON trades(is_live, entry_time DESC);
CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_signals_state ON signals(state);
CREATE INDEX IF NOT EXISTS idx_liquidity_symbol_tf ON liquidity_levels(symbol, timeframe, status);

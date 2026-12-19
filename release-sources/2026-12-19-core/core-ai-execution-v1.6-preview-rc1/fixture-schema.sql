-- Schema-only subset captured in technical evidence supplement 001. No production rows.
CREATE TABLE ai_blocked_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            source_service TEXT,
            requested_by TEXT,
            purpose TEXT,
            reason_code TEXT NOT NULL,
            configuration_revision INTEGER
        );
CREATE TABLE ai_generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                war_id TEXT NOT NULL,
                fingerprint TEXT,
                purpose TEXT,
                model TEXT,
                status TEXT,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                estimated_cost REAL DEFAULT 0,
                headline TEXT,
                narrative TEXT,
                facts_json TEXT,
                published_at TEXT
            , completed_at TEXT, duration_ms INTEGER, source_service TEXT, requested_by TEXT, trigger_type TEXT, failure_stage TEXT, failure_code TEXT, failure_detail TEXT, retry_parent_id INTEGER, prompt_version TEXT, provider_response_id TEXT, configuration_revision INTEGER, reserved_cost_usd REAL, utilization_status TEXT, utilized_at TEXT);
CREATE TABLE ai_global_settings (
                id INTEGER PRIMARY KEY CHECK(id=1),
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                monthly_budget_cents INTEGER NOT NULL,
                daily_request_limit INTEGER NOT NULL,
                revision INTEGER NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL
            );
CREATE TABLE ai_settings_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                changed_at TEXT NOT NULL,
                actor TEXT NOT NULL,
                reason TEXT NOT NULL,
                previous_json TEXT,
                current_json TEXT NOT NULL,
                revision INTEGER NOT NULL
            );
CREATE INDEX idx_ai_blocked_time
        ON ai_blocked_requests(created_at)
    ;
CREATE INDEX idx_ai_retry_parent
        ON ai_generations(retry_parent_id)
    ;
CREATE INDEX idx_ai_time
            ON ai_generations(created_at);
CREATE INDEX idx_ai_war
            ON ai_generations(war_id, created_at);

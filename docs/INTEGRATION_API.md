# Integration interfaces
Existing local interfaces, not externally accessible REST API.
- /usr/local/bin/bnsn-export: human-readable full newsroom package; Reader Guide needs progression update.
- detailed_progression.py --month / --hours N / --days N / --player PLAYER_TAG / --json: schema version, time range, source coverage, warnings, player/category/item credited levels, events and boundary uncertainty. PRIVATE_BACKEND. No reliable current-clan filter yet; max milestones unverified.
- bnsn_intelligence.py --season / --clan: structured CWL qualification and finalized standings, private ledger and validation indicators. Do not publish raw payload.
- ai_model_config.py: DEFAULT_MODEL, supported, profile, reasoning, estimated_cost, reservation. Terra low reasoning, input $1/M and output $5/M as installed configuration; historical mini pricing retained. Current provider pricing should be independently rechecked when changing models.
- ai_commentary.py: settings, usage, reserve, finish, generate; shared persistent caps and model-specific accounting. Website must use shared configuration and accounting, not duplicate model allowlists. $0.05 reservation provisional, not hard provider cap.
Future: versioned authenticated read interfaces, scoped events/health/reporting/AI service. No implementation authorized by this document.

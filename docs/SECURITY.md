# Security

## December 23, 2026 — Core releases and activity privacy rule

**Owner rule.** If anyone can look it up in the game, it can be public. If Core only knows it because it keeps polling, it stays private.

- Public: war and CWL results, attacks, stars, player stats, streaks, records, current roster, role and Town Hall.
- Private, admin only: when or on which days a player was active, activity streaks, donation changes with times, and join, leave or return history with times.
- Newsroom reports must not list activity times, because their text is given to AI tools that write public scripts and articles.

Never commit credentials, .env, private keys, production databases, private identities, backups, server addresses or unrestricted logs. Private repository is not a secret vault. Preserve exact-value checks, custom sensitive patterns and Gitleaks. Do not paste secrets into chat. Backup secrets encrypted with separate recovery credentials.

Authentication is not authorization: observed clan association and player tags are not access proof. Backend enforce user/role/clan scope, allowlist public fields, retain audit. PRIVATE_BACKEND is not a public feed. Shared AI reserve/finish controls are mandatory, including diagnostics. Sanitize provider errors; do not expose headers or raw provider messages. Use least privilege and versioned contracts. Future separation must preserve boundaries.

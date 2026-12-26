# Data dictionary

## December 26, 2026 — The Discord bot can no longer change Core data

- **Bot Read-Only v1.0:** the Discord bot opens `data/clan.db` read-only. `bot_store.protect_core()` applies this to every connection the bot opens, and a refused change is logged as `BLOCKED: the bot tried to change Core data`.
- One exception: `bot_store.allow_ai()` lets the bot record its AI use in the `ai_` tables and nowhere else, so AI spending stays in one total. This moves to a Core service before the bot gets its own account.
- Core now writes what the bot used to: `tracking.py` saves news stories right after it saves a war, and `achievement_collect.py` finds new achievements every 5 minutes (`/etc/cron.d/bash-nation-achievements`).
- Importing `tracking.py` or `cwl_archive.py` no longer changes the database. Core's collectors call `tracking.prepare()`.
- The bot's own war and player collection loops are gone. Core has collected both by itself since `/etc/bnsn-core-collectors.external` was added.

## December 26, 2026 — The Discord bot has its own database

- **Bot Database v1.2:** 29 bot-only tables moved from `data/clan.db` to `data/discord/bot.db`: channels, sent messages, giveaways, player links and replays. `bot_store.py` opens it and gives the bot read-only access to Core as `core.<table>` on that connection. `bot_move.py` moves the tables and puts them back.
- `achievement_registry` stays in `clan.db`, because the website reads it. The bot still writes it, along with AI usage and news stories. Release 2 of the separation removes those writes.
- The old tables are still in `clan.db`, unused and out of date. Never read them. They go away after the last separation release.
- If `bot.db` is missing the bot refuses to start. Restore it from `backups/discord`. An empty one would make the bot repeat old announcements.

| Store | Holds | Written by |
|---|---|---|
| `data/discord/bot.db` | Discord channels, sent-message records, giveaways, player links, replay lists | Discord bot only |

## December 25, 2026 — Room for more clans

- **Room for More Clans v1.0:** the followed-clan limit is 60 (was 40). `world_archive.py` moves world-collector records older than 3 days into `data/world_collection/archive.db`, compressed and checked, once a day. `world.db` keeps each clan's first and newest record. `--restore` reverses it. The nightly backup includes the archive.

## December 25, 2026 — Past war results

- **Past War Results v1.0:** `war_results.py` saves win, loss or draw and the score of past wars for every followed clan with a public war log, in `data/war_results/results.db`, once a day. Score only: no player detail, and never used for player stats. BashNation wars the game no longer returns come from 48 screenshot rows read on December 25, marked `GAME_SCREENSHOT`. CWL appears as one total per season and is not counted in a record. The nightly backup includes the database.

## Durable stores (relative to Core)
| Path | Purpose |
|---|---|
| data/clan.db | Home intelligence and shared AI ledger |
| data/family/players.db | Affiliate observations and CWL |
| data/special/bash_cwl.db | Independent Bash CWL |
| data/qualification_events.db | Qualification state/events |
| data/records/record_history.db | Historical records |
| data/world_collection/world.db | Independent clan observations |

Home player_profile_history: player_tag, observed_at, fingerprint, raw_json. player_level_current: player_tag, category, village, item, level, max_level, observed_at. player_upgrade_history: id, player_tag/name, category, village, item, previous_level, new_level, previous_observation, detected_at. Family player_history/upgrades use clan_tag and old_level; special special_player_history/special_upgrades use previous_level. Normalize categories, preserve provenance and boundary uncertainty.

wars, war_observations, war_score_history, war_attacks and war_roster_history preserve archived payloads, scores, attack evidence and observation times. family_groups/family_wars and CWL archives preserve group, season, round. Inspect live schemas before changes.

World: clans, payloads (fingerprint), observations (changed payload references), latest (successful observation), health (attempt status). Registry currently not fully dynamic.

AI ai_generations: model, status, request reservation, token counts, estimated cost, provider identity, completion/failure metadata. Persistent global settings and blocked request audit separate.

## Terms
Battle stars, finalized league stars (including earned victory bonus), live battle stars, effective stars (including secured live bonus), maximum mathematical ceiling, projected estimate are distinct. Raw attack stars are not net improvement; best attack per defender determines score. Detection is first observation, not actual event time. Combat levels exclude account XP; distinguish Home Village from Builder Base. Missing data is not inactivity.

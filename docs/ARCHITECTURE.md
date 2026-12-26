# Architecture

## December 26, 2026 — The Discord bot has its own database

- **Bot Database v1.2:** 29 bot-only tables moved from `data/clan.db` to `data/discord/bot.db`: channels, sent messages, giveaways, player links and replays. `bot_store.py` opens it and gives the bot read-only access to Core as `core.<table>` on that connection. `bot_move.py` moves the tables and puts them back.
- `achievement_registry` stays in `clan.db`, because the website reads it. The bot still writes it, along with AI usage and news stories. Release 2 of the separation removes those writes.
- The old tables are still in `clan.db`, unused and out of date. Never read them. They go away after the last separation release.
- If `bot.db` is missing the bot refuses to start. Restore it from `backups/discord`. An empty one would make the bot repeat old announcements.

Current deployment evolved from Discord-centric collection into shared intelligence. Some collection remains tied to bot lifecycle; other collectors run independently.

```mermaid
flowchart TD
 API[Clash API] --> Collect[Bot and scheduled collectors]
 Collect --> DB[Historical SQLite archives]
 DB --> Intel[Shared intelligence]
 Intel --> Export[BNSN reports]
 Intel --> Discord[Discord]
 Intel --> Web[Website backend]
 Replay[Replay Center] --> Export
 AI[Shared AI configuration and accounting] --> Discord
 AI --> Web
```

## Proposed target — brainstorming only
Core owns collection, durable archives, authoritative calculations, AI and backend authorization. Discord becomes an independent consumer owning commands, embeds, notifications and interactions. Website owns its presentation and application workflows; broadcasts own editorial production; future mobile/desktop consumers use versioned interfaces. Start with incremental extraction on same server, not wholesale rewrite or unnecessary microservices. Audit dependencies, establish independent scheduling, validate equivalent results, cut over one consumer at a time and retain rollback. No architectural implementation authorized.

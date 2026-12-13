# Architecture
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

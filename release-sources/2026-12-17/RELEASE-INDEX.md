# Approved release source inventory — December 17, 2026

Sanitized source preservation only; original immutable ZIPs, SHA256SUMS, baseline metadata and true release integrity remain in the private continuity checkpoint. This directory contains no databases, credentials, logs or media. Sanitization can change identifiers and exact hashes; verify and validate original ZIPs before deployment. No installer in this tree is authorized by preservation.

| Release ZIP | Original SHA-256 | Text files | Status at checkpoint |
|---|---|---:|---|
| competitive-events-v1.0-current-stage.zip | `fc924fdb40a112379bfe1da5b132d60672996f6d5313eef6972bf1f24476ed07` | 21 | Staging candidate; not installed as this package |
| competitive-events-v1.0-gateway-stage.zip | `d960fedfddf8d780963cd48db0358dd16e3ea8d8f65a4cc76d5e6316900c9b8f` | 18 | Staging candidate; not installed as this package |
| competitive-events-v1.0-ledger-stage.zip | `0664e1e829cb239546cbed95750dd8f6e922ad59a1c7f03b40fe11930a850495` | 25 | Staging candidate; not installed as this package |
| core-collector-separation-v1.0-rc1.zip | `51d6a7de0f059896729ff565244921fd0c7a428b20ad81745544f6ee7d26da6f` | 20 | Production acceptance recorded in original checkpoint |
| core-collector-separation-v1.0-stage.zip | `152fe42d29384abb781f1c1f42be1c3836f3e60d483c9baf5c842d26090ba17e` | 13 | Staging candidate; not installed as this package |
| family-player-war-v1.2-rc1.zip | `3aa3901d663711160a2078c8bab78338de2fe728b849c3fe455658c3c97ae399` | 20 | Production acceptance recorded in original checkpoint |
| family-player-war-v1.2-stage.zip | `5b4f2ec4db692336ad362ad2c6cdb863e4a51c0816865b485bb5b53d40a6b6e3` | 17 | Staging candidate; not installed as this package |

Collector RC1 and Family Player War RC1 are already installed. Competitive Event Ledger durable stage has 65 local tests reported; Ubuntu validation pending at checkpoint. Original release archives are not stored in Git.

Provider-independent recovery: restore the private continuity checkpoint and approved source tree; review Core ownership, current status and backlog from the checkpoint. Do not start duplicate Discord or collector processes.

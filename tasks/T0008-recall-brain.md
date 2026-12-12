---
id: T0008
title: Recall — discovery, memory and run coordination
owner: "@NoFunCode"
status: doing
priority: high
paths: [brain/, ai/prompts/, skills/, pyproject.toml, uv.lock]
---

## Goal
Discover after two verified examples. Recall only an explicitly saved skill on a reordered sheet. Stay quiet for browsing, ambiguous matches and stale scope.

## Context
Use [PLAN_Gerrit.md](../PLAN_Gerrit.md) §§4–9 and 14–16 for contracts, milestones and checks. PLAN.md is the original reference.

Own Python launch command, shared dependencies, brain/schema.py, WebSocket server and feedback handler. Normalize, segment, infer via ai/llm.py, then decide in code. Bind approval to reviewed version and IDs. Group T0011 traces by session.

## Needs from others
- [ ] T0007: observation and inventory samples for M0
- [ ] T0010: two-leads, noisy and reordered fixtures before M1

## For others
Publish §5 JSON examples and stub at M0 for T0009. Forward shown/choice events to the T0011 scoring handler. Coordinate launch, cancellation and result IDs with T0010.

## Log
- 02:40 @NoFunCode claimed: build brain/ + skills/: code-only detector, skill matcher, SOP writer via ai/llm.py, WebSocket server speaking app/src/shared/protocol.ts
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md

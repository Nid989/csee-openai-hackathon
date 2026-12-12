---
id: T0003
title: Walking skeleton: UI to backend to ask(), runnable end-to-end
owner: "@NoFunCode"
status: done
priority: high
paths: [demo/e2e.py]
---

## Goal
One input in the UI reaches `ask()` and the answer shows up. Ugly is fine, end-to-end is the point.

## Context

## Needs from others

## For others

## Log
- kickoff: created
- 12.12 @NoFunCode claimed (agents act for @NoFunCode)
- 12.12 done: the skeleton is the full demo loop, `uv run python -m demo.e2e` (pet ws → brain → sensor/LLM → executor in real Chrome + Excel) passes 31/31

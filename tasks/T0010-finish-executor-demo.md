---
id: T0010
title: Finish — real Chrome execution, Excel write-back and fixtures
owner: "@NoFunCode"
status: doing
priority: high
paths: [executor/, demo/]
---

## Goal
Verify recipient-specific delivery in real Chrome before Excel write-back. Resolve one ambiguity and prevent duplicate sends.

## Context
Use [PLAN_Gerrit.md](../PLAN_Gerrit.md) §§4–9 and 14–16 for contracts, milestones and checks. PLAN.md is the original reference.

Own Playwright and Excel actions, mock networking site, dedicated profile launcher and two workbooks with unique IDs. Provide separate negative fixtures. Keep a pending-action ledger and reconcile unknown sends. Test takeover and a failed status write. Prepare invoice transfer after the primary path works.

## Needs from others
- [ ] T0007: snapshot and identity contract for M0
- [ ] T0008: approved run and result examples for M0

## For others
Publish mock origin, demo launcher and workbook for M0, then two-leads, noisy and fresh-sheet-reordered observation fixtures before M1. Supply per-record evidence for T0011 and dependencies for T0008.

## Log
- 02:40 @NoFunCode claimed: build executor/ + demo/: mock networking site, leads.xlsx, typed SOP runner with Playwright + AppleScript lanes, ledger
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md

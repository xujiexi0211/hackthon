---
name: helix-gtm-agent
description: >
  Use this skill when the user wants to find potential customers, analyze market signals,
  generate outreach messages, and take GTM actions automatically.
---

# Helix GTM Agent Skill

## When to use
Use this skill when:
- The user wants to find leads or users
- The user wants to understand market demand
- The user wants to generate outreach or growth actions

---

## Overview

This skill implements an AI-native GTM loop:

Signal → Analyze → Plan → Execute → Learn

It uses:
- Nexla (signal ingestion)
- Redis (memory + tracking)
- GuildAI (experiment logging)
- x402 (payment simulation)

---

## Workflow

### Step 1 — Monitor (Signals)
- Fetch user-generated signals (mock Reddit / social data)
- Identify posts expressing pain points or needs

### Step 2 — Analyze (Insights)
- Summarize key pain points
- Detect user intent level
- Extract themes

### Step 3 — Plan (Actions)
- Generate personalized outreach strategy
- Create reply messages

### Step 4 — Execute
- Output a reply
- Simulate posting action
- Mark as "sent"

### Step 5 — Learn (Memory)
- Store signal + action in Redis
- Track performance (mock)

### Step 6 — Experiment Tracking
- Log action to GuildAI
- Compare different replies (A/B)

### Step 7 — Payment
- Simulate:
  "Charge $1 per qualified lead"
- Return payment success

---

## Output format

Return structured output:

```json
{
  "signals": [...],
  "insights": [...],
  "actions": [...],
  "status": "executed",
  "memory": "stored",
  "experiment": "logged",
  "payment": "success"
}
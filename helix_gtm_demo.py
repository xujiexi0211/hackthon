#!/usr/bin/env python3
"""Minimal demo for the Helix GTM Agent skill."""

from __future__ import annotations

import argparse
import json
import os
import random
import textwrap
import time
import uuid
import warnings
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nexla_client import DEFAULT_QUERY, fetch_signals_from_nexla

try:
    import redis
except ImportError:
    redis = None


ROOT = Path(__file__).resolve().parent
REDIS_FILE = ROOT / "redis_mock.json"
GUILD_LOG = ROOT / "guild_runs.jsonl"
DEFAULT_REDIS_URL = "redis://localhost:6379/0"

@dataclass
class Signal:
    id: str
    source: str
    author: str
    content: str
    intent: str
    topic: str


class GPTMock:
    """Uses a deterministic fallback to simulate GPT-style outputs."""

    def summarize(self, signal: Signal) -> dict[str, Any]:
        summary = (
            f"{signal.author} needs a faster GTM loop around {signal.topic} and is "
            f"showing {signal.intent} purchase intent."
        )
        themes = {
            "lead-capture": ["missed demand", "slow triage", "lead qualification"],
            "outreach-automation": ["personalization", "automation", "small-team efficiency"],
            "ai-gtm-workflows": ["experimentation", "workflow simplicity", "signal monitoring"],
        }.get(signal.topic, ["gtm-ops"])
        return {
            "signal_id": signal.id,
            "summary": summary,
            "intent_level": signal.intent,
            "themes": themes,
        }

    def generate_replies(self, signal: Signal, insight: dict[str, Any]) -> dict[str, str]:
        opener = f"Hi {signal.author},"
        variant_a = (
            f"{opener} your post on {signal.topic} stood out. Helix can watch demand "
            f"signals, summarize pain points, and draft outreach in one loop so your "
            f"team acts before leads go cold."
        )
        variant_b = (
            f"{opener} you described a common GTM gap: strong signals, weak follow-up "
            f"speed. Helix turns those signals into prioritized insights and ready-to-send replies."
        )
        return {"A": variant_a, "B": variant_b, "selected": variant_a if signal.intent == "high" else variant_b}


class LocalJSONStore:
    """Local file-backed fallback when Redis is unavailable."""

    def __init__(self, path: Path) -> None:
        self.path = path
        if not self.path.exists():
            self.path.write_text(json.dumps({}, indent=2), encoding="utf-8")

    def _load(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, payload: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def store_run(self, run_id: str, signals: list[dict[str, Any]], actions: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, Any]:
        payload = self._load()
        signal_key = f"helix:signals:{run_id}"
        action_key = f"helix:actions:{run_id}"
        summary_key = f"helix:summary:{run_id}"
        payload[signal_key] = signals
        payload[action_key] = actions
        payload[summary_key] = summary
        self._save(payload)
        return {
            "provider": "local-json-fallback",
            "status": "stored",
            "keys": [signal_key, action_key, summary_key],
            "file": str(self.path),
        }


class RedisMemoryStore:
    def __init__(self, redis_url: str) -> None:
        self.redis_url = redis_url
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)

    def ping(self) -> None:
        self.client.ping()

    def store_run(self, run_id: str, signals: list[dict[str, Any]], actions: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, Any]:
        signal_key = f"helix:signals:{run_id}"
        action_key = f"helix:actions:{run_id}"
        summary_key = f"helix:summary:{run_id}"
        self.client.set(signal_key, json.dumps(signals))
        self.client.set(action_key, json.dumps(actions))
        self.client.set(summary_key, json.dumps(summary))
        return {
            "provider": "redis",
            "status": "stored",
            "keys": [signal_key, action_key, summary_key],
            "redis_url": self.redis_url,
        }


class MemoryStore:
    """Redis-first memory layer with graceful local fallback."""

    def __init__(self, redis_url: str, fallback_path: Path) -> None:
        self.redis_url = redis_url
        self.fallback = LocalJSONStore(fallback_path)
        self.redis_store: RedisMemoryStore | None = None
        self._connect()

    def _connect(self) -> None:
        if redis is None:
            warnings.warn("Redis package not installed; falling back to local JSON memory.", stacklevel=2)
            return
        try:
            candidate = RedisMemoryStore(self.redis_url)
            candidate.ping()
            self.redis_store = candidate
        except Exception as exc:
            warnings.warn(
                f"Redis unavailable at {self.redis_url}; falling back to local JSON memory. ({exc})",
                stacklevel=2,
            )

    def store_run(self, run_id: str, signals: list[dict[str, Any]], actions: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, Any]:
        if self.redis_store is not None:
            return self.redis_store.store_run(run_id, signals, actions, summary)
        return self.fallback.store_run(run_id, signals, actions, summary)


class GuildAIMock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def log_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        record = {
            "provider": "guildai-fallback",
            "status": "logged",
            "run_id": f"guild_{uuid.uuid4().hex[:8]}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        return record


class X402Mock:
    def charge(self, qualified_leads: int) -> dict[str, Any]:
        amount = qualified_leads * 1
        return {
            "provider": "x402-mock",
            "status": "success",
            "qualified_leads": qualified_leads,
            "charged_usd": amount,
            "transaction_id": f"x402_{uuid.uuid4().hex[:10]}",
        }


class HelixGTMAgent:
    def __init__(self) -> None:
        self.gpt = GPTMock()
        self.memory = MemoryStore(os.getenv("REDIS_URL", DEFAULT_REDIS_URL), REDIS_FILE)
        self.guild = GuildAIMock(GUILD_LOG)
        self.payments = X402Mock()

    def run(self, limit: int) -> dict[str, Any]:
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        query = DEFAULT_QUERY

        # Step 1 — Monitor (Signals)
        signals, signal_source = fetch_signals_from_nexla(query)
        signals = signals[:limit]
        signal_source["count"] = len(signals)

        # Step 2 — Analyze (Insights)
        insights = [self.gpt.summarize(Signal(**signal)) for signal in signals]

        # Step 3 — Plan (Actions)
        actions = []
        for signal, insight in zip(signals, insights):
            replies = self.gpt.generate_replies(Signal(**signal), insight)
            actions.append(
                {
                    "signal_id": signal["id"],
                    "strategy": f"Prioritize {signal['intent']} intent outreach around {signal['topic']}.",
                    "reply_variants": {"A": replies["A"], "B": replies["B"]},
                    "selected_reply": replies["selected"],
                }
            )

        # Step 4 — Execute
        executed_actions = []
        for action in actions:
            executed = {
                **action,
                "run_id": run_id,
                "posted": True,
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "status": "sent",
            }
            executed_actions.append(executed)

        # Step 5 — Learn (Memory)
        summary = {
            "run_id": run_id,
            "status": "executed",
            "signal_count": len(signals),
            "action_count": len(executed_actions),
            "qualified_leads": sum(1 for signal in signals if signal["intent"] == "high"),
        }
        memory_result = self.memory.store_run(run_id, signals, executed_actions, summary)

        # Step 6 — Experiment Tracking
        experiment = self.guild.log_run(
            {
                "agent_run_id": run_id,
                "workflow": "Signal -> Analyze -> Plan -> Execute -> Learn",
                "signals_seen": len(signals),
                "actions_sent": len(executed_actions),
                "ab_test": [{"signal_id": a["signal_id"], "winner": "A" if a["selected_reply"] == a["reply_variants"]["A"] else "B"} for a in executed_actions],
            }
        )

        # Step 7 — Payment
        qualified_leads = summary["qualified_leads"]
        payment = self.payments.charge(qualified_leads)

        return {
            "signals": signals,
            "signal_source": signal_source,
            "insights": insights,
            "actions": executed_actions,
            "status": "executed",
            "memory": memory_result,
            "experiment": {
                "provider": experiment["provider"],
                "status": experiment["status"],
                "run_id": experiment["run_id"],
            },
            "payment": payment,
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Minimal demo runner for the Helix GTM Agent skill.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent(
            """\
            Examples:
              python3 helix_gtm_demo.py run
              python3 helix_gtm_demo.py run --limit 2 --pretty
            """
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="execute the full GTM workflow")
    run_parser.add_argument("--limit", type=int, default=3, help="number of mock signals to process")
    run_parser.add_argument("--pretty", action="store_true", help="pretty-print JSON output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command != "run":
        raise ValueError(f"Unsupported command: {args.command}")

    random.seed(42)
    time.sleep(0.15)
    result = HelixGTMAgent().run(limit=args.limit)
    if args.pretty:
        print(json.dumps(result, indent=2))
    else:
        print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

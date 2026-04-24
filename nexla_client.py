"""Nexla signal ingestion with real API, public API fallback, and mock fallback."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib import error, parse, request


DEFAULT_NEXLA_API_BASE_URL = "https://dataops.nexla.io/nexla-api"
DEFAULT_QUERY = "gtm pain points"
COINGECKO_SIMPLE_PRICE_URL = (
    "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd"
)


MOCK_SIGNALS: list[dict[str, Any]] = [
    {
        "id": "sig_001",
        "source": "nexla:mock-reddit-startups",
        "author": "founder_ash",
        "content": (
            "We keep missing product-qualified leads because our team cannot "
            "turn social chatter into outreach fast enough."
        ),
        "intent": "high",
        "topic": "lead-capture",
    },
    {
        "id": "sig_002",
        "source": "nexla:mock-reddit-sales",
        "author": "revops_kim",
        "content": (
            "Looking for a way to summarize inbound demand signals and draft "
            "personalized follow-ups without building a huge GTM stack."
        ),
        "intent": "high",
        "topic": "outreach-automation",
    },
    {
        "id": "sig_003",
        "source": "nexla:mock-reddit-marketing",
        "author": "growth_lee",
        "content": (
            "Anyone using AI agents to monitor pain points and suggest campaign "
            "tests? We need a lightweight workflow, not more tooling."
        ),
        "intent": "medium",
        "topic": "ai-gtm-workflows",
    },
]


def _fallback(reason: str, query: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    return (
        [dict(signal) for signal in MOCK_SIGNALS],
        {
            "provider": "nexla",
            "status": "fallback_mock",
            "mode": "nexla-compatible",
            "source": "mock",
            "reason": reason,
            "count": len(MOCK_SIGNALS),
            "query": query,
        },
    )


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }


def _request_json(url: str, token: str) -> Any:
    req = request.Request(url, headers=_headers(token), method="GET")
    with request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _request_public_json(url: str) -> Any:
    req = request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "helix-gtm-demo/1.0",
        },
        method="GET",
    )
    with request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _infer_intent(text: str) -> str:
    lowered = text.lower()
    high_terms = ["need", "looking for", "cannot", "can't", "urgent", "asap", "missing"]
    medium_terms = ["want", "exploring", "trying", "interested", "anyone using"]
    if any(term in lowered for term in high_terms):
        return "high"
    if any(term in lowered for term in medium_terms):
        return "medium"
    return "low"


def _infer_topic(text: str, fallback: str) -> str:
    lowered = text.lower()
    if "lead" in lowered:
        return "lead-capture"
    if "outreach" in lowered or "follow-up" in lowered:
        return "outreach-automation"
    if "campaign" in lowered or "experiment" in lowered:
        return "ai-gtm-workflows"
    return fallback or "gtm-signals"


def _content_from_record(record: Any) -> str:
    if isinstance(record, str):
        return record
    if isinstance(record, dict):
        for key in ("content", "message", "text", "body", "description", "summary", "title", "name"):
            value = record.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return json.dumps(record, sort_keys=True)
    return str(record)


def _normalize_sample_record(record: Any, dataset: dict[str, Any], index: int) -> dict[str, Any]:
    source_name = dataset.get("name") or dataset.get("data_source", {}).get("name") or "dataset"
    author = (
        dataset.get("owner", {}).get("full_name")
        or dataset.get("owner", {}).get("email")
        or "nexla-user"
    )
    content = _content_from_record(record)
    topic_seed = dataset.get("name") or dataset.get("description") or "gtm-signals"
    return {
        "id": str(record.get("id") if isinstance(record, dict) and record.get("id") is not None else f"{dataset.get('id', 'dataset')}_{index}"),
        "source": f"nexla:{source_name}",
        "author": author,
        "content": content,
        "intent": _infer_intent(content),
        "topic": _infer_topic(content, topic_seed.lower().replace(" ", "-")),
    }


def _normalize_dataset_record(dataset: dict[str, Any], index: int, query: str) -> dict[str, Any]:
    source_name = dataset.get("name") or f"dataset-{dataset.get('id', index)}"
    author = (
        dataset.get("owner", {}).get("full_name")
        or dataset.get("owner", {}).get("email")
        or "nexla-user"
    )
    description = dataset.get("description") or f"Nexla dataset {source_name} relevant to {query}."
    content = f"{source_name}: {description}"
    return {
        "id": str(dataset.get("id", f"dataset_{index}")),
        "source": f"nexla:{source_name}",
        "author": author,
        "content": content,
        "intent": _infer_intent(content),
        "topic": _infer_topic(content, source_name.lower().replace(" ", "-")),
    }


def _fetch_dataset_samples(base_url: str, token: str, dataset_id: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dataset_url = f"{base_url.rstrip('/')}/data_sets/{dataset_id}"
    dataset = _request_json(dataset_url, token)
    samples_url = f"{base_url.rstrip('/')}/data_sets/{dataset_id}/samples?count=5&live=false"
    samples = _request_json(samples_url, token)
    normalized = [_normalize_sample_record(record, dataset, index) for index, record in enumerate(samples[:5], start=1)]
    return normalized, {
        "provider": "nexla",
        "status": "fetched",
        "mode": "nexla-compatible",
        "source": "nexla",
        "count": len(normalized),
        "dataset_id": dataset_id,
        "endpoint": f"/data_sets/{dataset_id}/samples",
    }


def _fetch_datasets(base_url: str, token: str, query: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    params = parse.urlencode({"access_role": "owner"})
    url = f"{base_url.rstrip('/')}/data_sets?{params}"
    datasets = _request_json(url, token)
    if not isinstance(datasets, list):
        raise ValueError("Unexpected Nexla response for /data_sets")
    normalized = [_normalize_dataset_record(dataset, index, query) for index, dataset in enumerate(datasets[:5], start=1)]
    return normalized, {
        "provider": "nexla",
        "status": "fetched",
        "mode": "nexla-compatible",
        "source": "nexla",
        "count": len(normalized),
        "endpoint": "/data_sets",
    }


def _normalize_public_market_signals(payload: dict[str, Any]) -> list[dict[str, Any]]:
    signals: list[dict[str, Any]] = []
    coin_labels = {
        "bitcoin": "Bitcoin",
        "ethereum": "Ethereum",
    }
    for coin_id, label in coin_labels.items():
        usd_price = payload.get(coin_id, {}).get("usd")
        if usd_price is None:
            continue
        signals.append(
            {
                "id": f"coingecko_{coin_id}",
                "source": "nexla-compatible:coingecko",
                "author": "public-api",
                "content": (
                    f"{label} is trading at ${usd_price}. Crypto founders may use this as a "
                    "timing signal for investor or community outreach."
                ),
                "intent": "medium",
                "topic": "crypto-market-signal",
            }
        )
    return signals


def _fetch_public_api_signals(query: str, reason: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = _request_public_json(COINGECKO_SIMPLE_PRICE_URL)
    normalized = _normalize_public_market_signals(payload)
    if not normalized:
        raise ValueError("No usable CoinGecko records returned")
    return normalized, {
        "provider": "nexla",
        "status": "public_api_fallback",
        "mode": "nexla-compatible",
        "source": "coingecko",
        "reason": reason,
        "count": len(normalized),
        "query": query,
    }


def fetch_signals_from_nexla(query: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    token = os.getenv("NEXLA_ACCESS_TOKEN")
    base_url = os.getenv("NEXLA_API_BASE_URL", DEFAULT_NEXLA_API_BASE_URL)
    dataset_id = os.getenv("NEXLA_DATASET_ID")
    normalized_query = query or DEFAULT_QUERY

    try:
        if token:
            if dataset_id:
                return _fetch_dataset_samples(base_url, token, dataset_id)
            return _fetch_datasets(base_url, token, normalized_query)

        return _fetch_public_api_signals(normalized_query, "missing_access_token")
    except error.HTTPError as exc:
        nexla_reason = f"http_{exc.code}"
    except error.URLError as exc:
        nexla_reason = f"request_failed:{exc.reason}"
    except Exception as exc:
        nexla_reason = f"request_failed:{exc}"

    try:
        return _fetch_public_api_signals(normalized_query, nexla_reason)
    except error.HTTPError as exc:
        return _fallback(f"{nexla_reason};public_api_http_{exc.code}", normalized_query)
    except error.URLError as exc:
        return _fallback(f"{nexla_reason};public_api_failed:{exc.reason}", normalized_query)
    except Exception as exc:
        return _fallback(f"{nexla_reason};public_api_failed:{exc}", normalized_query)

# Helix GTM Agent Demo

Minimal demo for the Helix GTM Agent skill defined in `SKILL.md`.

## Install

```bash
pip install redis
```

No extra HTTP dependency is required for Nexla; the demo uses Python's standard library for the Nexla API call.

## Run Local Redis

If you have Docker:

```bash
docker run --name helix-redis -p 6379:6379 redis:7
```

If you have Redis installed locally:

```bash
redis-server
```

## Configure Redis

The demo reads `REDIS_URL` from the environment and falls back to `redis://localhost:6379/0`.

```bash
export REDIS_URL=redis://localhost:6379/0
```

## Configure Nexla

The demo reads these Nexla environment variables:

```bash
export NEXLA_ACCESS_TOKEN=...
export NEXLA_API_BASE_URL=https://dataops.nexla.io/nexla-api
export NEXLA_DATASET_ID=...
```

Nexla is the intended ingestion layer for the demo.

If `NEXLA_ACCESS_TOKEN` is present, the demo attempts a real Nexla API fetch first.

If Nexla credentials are missing, or if the Nexla request fails, the demo uses a Nexla-compatible normalization layer over public no-auth API data. The first public fallback is CoinGecko:

```text
https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd
```

If the public API path also fails, the demo falls back to the existing static mock signals.

## Run The Demo

```bash
python3 helix_gtm_demo.py run --pretty
```

The CLI output includes a `memory.provider` field:
- `redis` means the demo wrote to a real Redis instance.
- `local-json-fallback` means Redis was unavailable and the demo wrote to `redis_mock.json` instead.

The CLI output also includes:
- `signal_source.provider = "nexla"` with `status = "fetched"` for a real Nexla API read, `status = "public_api_fallback"` for the CoinGecko-backed Nexla-compatible fallback, or `status = "fallback_mock"` when static mock signals were used.
- `experiment.provider = "guildai-fallback"` because experiment tracking is still simulated locally.

## Verify Redis Keys

After running the demo against a real Redis container, confirm the keys were written:

```bash
docker exec -it helix-redis redis-cli keys "helix:*"
```

## Verification

The final JSON should make these paths obvious:
- `signal_source.provider` should be `nexla`
- `signal_source.mode` should be `nexla-compatible`
- `memory.provider` should be `redis` when a real Redis server is reachable
- `experiment.provider` should be `guildai-fallback` until a real GuildAI integration is added

## End-to-End Verification

Run the skill:

```bash
export REDIS_URL=redis://localhost:6379/0
python3 helix_gtm_demo.py run --pretty
```

Verify Redis keys:

```bash
redis-cli keys "helix:*"
```

Inspect GuildAI fallback logs:

```bash
tail -n 5 guild_runs.jsonl
```

Confirm Nexla-compatible ingestion mode from the JSON output:

```bash
python3 helix_gtm_demo.py run --pretty | grep -E '"signal_source"|"provider"|"status"|"mode"|"source"'
```

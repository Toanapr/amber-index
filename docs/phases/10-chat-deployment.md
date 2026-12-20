# Phase 10 · Deploy the chat demo

[← Retrieval evaluation](09-retrieval.md) · [All phases](../../PHASES.md) · [Open OptiBot](https://amber-index-chat.up.railway.app/)

**Verified on December 20, 2026 (UTC).** The public `chat-demo` service
serves the React build and FastAPI on one Railway domain. It reads the
store maintained by [daily-import](06-deployment.md). Each question uses
Gemini quota. Avoid sending personal information.

## Checks

- [x] Run the [chat image](../../Dockerfile.chat) without network access.
      Confirm a non-root process, a configurable port, the built page and
      `/healthz`. Verify that the importer image still passes its own checks.
- [x] Load the public site in Chromium at 1340 × 820 and 390 × 844.
      The YouTube question returned five steps and the
      [setup guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns).
      The bread question returned a refusal with no links.
- [x] Verify HTTP 403 for a missing or foreign origin, 413 for an oversized
      body and 422 for an empty question. Check the [rate limits](../../tests/test_chat_api.py)
      offline with a simulated clock.
- [x] Confirm that the existing importer deployment and its 02:00 UTC
      schedule stayed unchanged.

## Railway settings

In the `amber-index` project, use the separate `chat-demo` service in
`production`. Route its public domain to port 8080. Set `PORT=8080` and
`CHAT_PUBLIC_DOMAIN=amber-index-chat.up.railway.app` without a scheme or path.
Define `API_KEY` and `VECTOR_STORE_ID` as Railway references to the matching
`daily-import` variables. Keep both values out of the frontend and build arguments.

The [service settings](../../deploy/chat.graphql) select one replica,
`Dockerfile.chat` and the [health check](https://docs.railway.com/deployments/healthchecks)
at `/healthz`. It checks the page and required configuration without calling
Gemini. Keep the start command empty and the cron schedule unset.

The public service accepts up to five questions per address per minute,
15 total per minute and 100 per rolling 24 hours. A restart clears the
counters. These application limits cannot guarantee a spending cap.
Use the [local setup](07.5-chatbot.md#run-locally) if the demo is unavailable.

## Redeploy the chat

Run from the repository root with Railway CLI linked to `amber-index`.
After committing runtime changes, upload the selected files from that revision.
A Git push alone leaves the CLI deployment unchanged.

```sh
(
  set -eu
  bundle=$(mktemp -d)
  trap 'rm -r -- "$bundle"' EXIT
  git archive HEAD -- Dockerfile.chat Dockerfile.chat.dockerignore pyproject.toml uv.lock \
    src prompts/optibot.txt frontend/package.json frontend/package-lock.json \
    frontend/index.html frontend/tsconfig.json frontend/vite.config.ts \
    frontend/src frontend/public | tar -xf - -C "$bundle"
  cp "$bundle/Dockerfile.chat.dockerignore" "$bundle/.dockerignore"
  railway up "$bundle" --path-as-root --detach -s chat-demo -e production \
    --message "Chat demo $(git rev-parse --short HEAD)"
)
railway deployment list -s chat-demo -e production --limit 1
```

Wait for `SUCCESS`, then open [the health check](https://amber-index-chat.up.railway.app/healthz)
and submit a suggested question. Confirm that its source opens a public guide.

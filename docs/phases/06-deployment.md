# Phase 06 · Deploy the daily job

[← Incremental sync](05-delta-sync.md) · [All phases](../../PHASES.md) · [Next → Automated tests](07-tests.md)

**Planned time** · 04:30–05:30 · 60 minutes

**Verified on December 19, 2026 (UTC).** Railway built the same Dockerfile
as the local checks. Two manual executions each fetched 40 articles,
verified 112 active parts and exited without uploading a file.

## Tasks

- [x] Build the [Dockerfile](../../Dockerfile) with Python 3.12 and
      `uv.lock`. Run `python main.py --check` without network access.
      Verify that the image excludes `.env`, Git metadata and planning files.
- [x] Pass `API_KEY` through the host
      environment, build with `docker build -t main.py .` and run
      `docker run --rm -e API_KEY main.py` twice.
- [x] Verify that `-v "$PWD/data:/app/data"` preserves Markdown after the
      container exits. Repeat without the mount to verify that change
      detection still works.
- [x] Deploy the image to Railway. Set the key as a service variable and pin
      `VECTOR_STORE_ID` to the verified store. Configure [Railway Cron](https://docs.railway.com/cron-jobs)
      for `0 2 * * *`, or 02:00 UTC daily (09:00 in Vietnam).
- [x] Trigger a cloud execution. Save the effective schedule and both
      [sanitized run summaries](../runs/phase-06.json) for reviewers without
      Railway access.

## Deploy the importer

Railway supports cron during the trial. The
[Free plan](https://docs.railway.com/pricing/free-plan#free-vs-trial) does
not support cron after the trial ends.

These commands use Railway CLI 5.91.2, Git and `jq` from the repository root.
After `railway login`, link the existing service with
`railway link --project amber-index --environment production --service daily-import`.
For a new project, run these commands instead.

```sh
railway init --name amber-index
railway add --service daily-import
railway service link daily-import
```

Confirm the target with `railway status`. Set `API_KEY` and `VECTOR_STORE_ID`
as private [service variables](https://docs.railway.com/variables) on
`daily-import` in `production`. Pin the store verified in [Phase 04](04-vector-store.md).
For CLI setup, pass each value through stdin with
`railway variable set NAME --stdin --skip-deploys`. Keep `.env` local.

Apply the [service settings](../../deploy/railway.graphql) once, then read
them back. Use one replica, the Docker entry point and no volume. Gemini
holds the state needed for the next run.

```sh
targets=$(railway status --json | jq -ce '
  select(.name == "amber-index") | {
    serviceId: (.services.edges[].node | select(.name == "daily-import").id),
    environmentId: (.environments.edges[].node | select(.name == "production").id)
  }')
railway api --file deploy/railway.graphql --operation-name ConfigureImport \
  --variables "$targets"
railway api --file deploy/railway.graphql --operation-name ImportSchedule \
  --variables "$targets"
```

Upload only the committed runtime files. Repeat this step after a runtime
change. This service uses CLI uploads, so a GitHub push alone leaves the
running revision unchanged.

```sh
(
  set -eu
  bundle=$(mktemp -d)
  trap 'rm -r -- "$bundle"' EXIT
  git archive HEAD -- .dockerignore Dockerfile main.py pyproject.toml uv.lock \
    src prompts examples | tar -xf - -C "$bundle"
  railway up "$bundle" --path-as-root --detach -s daily-import -e production \
    --message "Daily import $(git rev-parse --short HEAD)"
)
railway deployment list -s daily-import -e production --limit 1
```

Wait for deployment status `SUCCESS`. Read `ImportSchedule` again to check
`nextCronRunAt`. For a manual check, first confirm no other writer is
running against the store. [Trigger one run](https://docs.railway.com/cli/cron),
wait for `EXITED` and inspect the JSON summary before repeating.

```sh
railway cron run -s daily-import -e production --yes
railway cron list -s daily-import -e production --limit 2
railway logs --deployment --latest -s daily-import -e production --lines 50 --json
```

## Completion check

A clean clone built with `docker build -t main.py .`. Two fresh local
containers each exited with code 0 and skipped all 40 unchanged articles.
Without credentials or network access, `--check` exited with code 0 and
the default import exited with code 2.
[Phase 05](05-delta-sync.md#simulated-changes-and-recovery) covers nonzero
exits and recovery from a partial import.

The [original Railway log](../runs/phase-06.json) records both **manual** runs on
December 19 UTC. The times below come from the importer. Railway's
container durations also include startup and shutdown.

| Start (UTC) | Added | Updated | Skipped | Failed | Uploaded | Active parts | Duration |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 18:20:28 | 0 | 0 | 40 | 0 | 0 | 112 | 6.28 s |
| 18:21:11 | 0 | 0 | 40 | 0 | 0 | 112 | 5.09 s |

At capture time Railway reported the next scheduled run as December 20,
2026 at 02:00 UTC. See the [latest Railway log](../last-run.log) for the
[five-section deployment](09-retrieval.md#limits-and-deployment).

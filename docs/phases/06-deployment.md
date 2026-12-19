# Phase 06 · Deploy the daily job

[← Incremental sync](05-delta-sync.md) · [All phases](../../PHASES.md) · [Next → Automated tests](07-tests.md)

**Planned time** · 04:30–05:30 · 60 minutes

Use the same image locally and in the cloud. Each invocation processes the
source once, emits a summary and exits.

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
- [ ] Deploy the image to Railway. Set the key as a service secret and pin
      `VECTOR_STORE_ID` to the verified store. Configure [Railway Cron](https://docs.railway.com/cron-jobs)
      for `0 2 * * *`, or 02:00 UTC daily (09:00 in Vietnam).
- [ ] Trigger one cloud execution. Link to accessible logs or keep a
      sanitized copy in `docs/last-run.log`. Capture the configured schedule
      if the dashboard requires a login.

[Phase 05](05-delta-sync.md#live-gemini-runs) verified the local Docker
steps with the live store. Cloud deployment and scheduling remain open.

## Completion check

- A clean container exits with code 0 on success and a nonzero code on
  missing credentials or an incomplete import.
- A second container uses the same store and uploads zero files if nothing
  changed. The cloud log includes a timestamp, `added`, `updated`, `skipped`
  and `failed`.
- Record how the run started. Label a manual execution as manual if the first
  scheduled run has yet to occur.

**Outputs** · Dockerfile, `.dockerignore`, a deployed job, its daily schedule
and a shareable run log.

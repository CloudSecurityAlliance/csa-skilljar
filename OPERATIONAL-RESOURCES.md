# Operational Resources

Recurring operational work. This project deploys no service and runs no infrastructure — it is a
library and a local process on the user's machine — so there are two entries, both about
watching someone else's API rather than running our own.

## api_review — Skilljar's API documents

- **What it does** — Compares both published API documents with `specs/`, weekly, and keeps one `upstream-drift` issue
  open while there is something to review.
- **Code** — `scripts/api_review.py`; workflow `.github/workflows/api-review.yml`
- **Exit codes** — `0` nothing to review, `10` something is, `2` could not check (fails the run).
- **Runbook** — `specs/PROVENANCE.md`.

## check_upstream — Skilljar API drift detection

- **What it does** — Reports what no API document says: the advertised OAuth scope catalogue, whether each
  reserved area has an endpoint yet (`401` vs `404`), and whether the sign-in grant is still accepted. Keeps one
  `upstream-probe` issue open while something has moved.
- **Tier** — `simple-scheduled`
- **Status** — `production`
- **Code** — `scripts/check_upstream.py`; workflow `.github/workflows/upstream.yml`
- **Runtime** — Python, GitHub Actions
- **Schedule** — weekly, plus manual dispatch
- **Inputs** — `analysis/live-authz-metadata.json`
- **Outputs** — a diff report in the job log; a GitHub issue when anything changed
- **Serves** — the project's central premise. The coverage map has a shelf life (GOALS "shrink";
  `WAITING-FOR-001`), and this is the mechanism that notices, so retirement is triggered by
  evidence rather than by someone remembering to look.
- **Reads from** — `api.skilljar.com` (spec documents, authorization-server metadata, endpoint
  probes), `mcp.skilljar.com` (tool registry, credentials permitting)
- **Writes to** — GitHub Issues on this repo
- **Backfill** — `none`
- **Cadence** — weekly is deliberate. Skilljar ships on a release cadence measured in months; a
  daily check would be noise, and a quarterly one would let a whole phase get built against a gap
  that had already closed.
- **Health check** — three exit codes, kept distinct on purpose: `0` no drift, `1` Skilljar
  moved (files an issue), `2` could not reach Skilljar (an outage, files nothing). The first
  scheduled run failed on one transient SSL timeout among 34 probes and reported identically
  to real drift; an outage that looks like a finding trains people to ignore findings.
  A run that finds nothing must say so explicitly.
  Per ZERO-DEFECT, silence is not health — "no drift" and "the check ran" are two separate facts
  and both get reported.
- **Runbook** — on an opened issue: confirm the change by hand, then decide whether it triggers a
  v1 family retirement (`WAITING-FOR-001`), a parity-surface update (ADR-006), or only a snapshot
  refresh. Update `specs/` in the same PR as any code change so the baseline and the code move
  together.
- **Owner** — Kurt Seifried
- **Last touched** — 2026-08-26 (shipped)
- **Next review** — 2026-11-26
- **Notes** — Degrades gracefully without credentials: the spec and scope-catalogue checks need no
  authentication, the registry check does. A skipped check is reported as skipped, never as passed.

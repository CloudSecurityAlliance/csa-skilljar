# Upstream API spec snapshots

Fetched from `api.skilljar.com`, unauthenticated, on the date in **Current pins** below. These
are snapshots of someone else's moving target. Skilljar publishes no revision on either
document, and `info.version` doesn't move when the surface changes, so the digests are the only
identity these files have.

To see what has changed since, and to re-pin once you have read it:

```
python scripts/api_review.py check
python scripts/api_review.py update --reviewed CODE    # check prints this line
```

Re-pinning is one change with everything derived from the documents: `skilljar-v1-openapi.json`,
`src/csa_skilljar/scopes.py` (run `scripts/gen_scopes.py`) and the counts `scripts/check_docs.py`
checks. Refetch `analysis/live-authz-metadata.json` at the same time, from
`https://api.skilljar.com/.well-known/oauth-authorization-server`.

Skilljar publishes the v1 document as OpenAPI 3.0.3 YAML and the v2 document as OpenAPI
3.1.0 JSON. Both are served from the same host the API itself runs on, and both are
linked from the vendor's own documentation pages (kept in `docs-html/`), so they are
authoritative rather than best-effort reconstructions.

## The derived file

`skilljar-v1-openapi.json` is a lossless YAML to JSON conversion of `skilljar-v1-openapi.yml`, not
a separate fetch. It exists so tooling needs no YAML parser (`scripts/check_docs.py`).

```
b617bc1abf8e4144e95ff06014ac5e8ac7c638f36ece5311cadccc84925a3a5c  skilljar-v1-openapi.json
```

## What changed when we re-pinned

### 2026-12-22, from the documents of 2026-08-26

**v1:** wording only. No operation, field or type changed.

**v2:** 44 paths to 60, 82 operations to 122. No operation was removed.

- **Paging changed.** Fifteen lists lost the top-level `has_more` and `next_cursor` and now signal
  the next page only through `links.next`. Our v2 lists reported a cut-off list as complete until
  #141 fixed it.
- **`updated_at` became `modified_at`** on groups and on visibility overrides, the last two objects
  that differed. The live API had already changed, so our group tools were leaving the date out.
- **New in v2:** assets, learning paths, published paths with their items, labels, tags and
  visibility, audit events, and a student's domain memberships. We read assets and paths through
  v1 still (#81).
- `POST /v2/students/{id}/anonymize/` documents `X-Confirm-Destructive` as required. We already
  send it.
- Resource responses are declared as `application/vnd.api+json`, where they were `application/json`, and
  119 operations document a 406 for a caller whose `Accept` rules it out. We now ask for both. Sign-in and
  registration responses are still `application/json`.

### Seen on 2026-09-16, before the re-pin

1. **Four new paths** (44 → 48), eight new operations (82 → 90). Nothing was removed.
   - `/v2/assets/`, `/v2/assets/{id}` — the ADR-002 retirement trigger firing, already
     tracked in `TODO.md`; `scripts/check_upstream.py` reports these.
   - `/v2/students/{id}/relationships/domain-memberships/`,
     `/v2/students/{id}/relationships/domain-memberships/{domain_id}` — **not** previously
     recorded anywhere in this repo.

2. **The response media type changed globally**, on every one of the 79 pre-existing
   operations that declare a response body: `application/json` →
   `application/vnd.api+json`. Request bodies are unaffected — all 43 still declare
   `application/json`. Confirmed against the live API, not just the document: an
   unauthenticated `GET /v2/courses/` sent with `Accept: application/json` still answers,
   and answers with `content-type: application/vnd.api+json`. So this is a declaration
   catching up with JSON:API, not a content negotiation the client has to satisfy.

3. **Twenty-six new schemas** (263 → 289), none removed, and eight changed. The new ones
   are the `Asset*` and `DomainMembership*` families backing the new paths, plus
   `FlashcardCard` / `FlashcardConfig`. The eight changed schemas are additive:
   - `ContentItemRequest` / `ContentItemResource` — new `FLASHCARD` content-item type and
     a `flashcard` config property.
   - `LessonAttributes` / `LessonDetailAttributes` / `LessonCreateRequest` /
     `LessonUpdateRequest` — a new `WEB_PACKAGE` lesson type with `web_package_id`,
     `width_px`, `height_px` (the last two three-valued on PATCH).
   - `DomainIdentifier` / `DomainRelationship` — description only, no shape change.

## Captured MCP tool registry

`official-mcp/` is a different kind of artifact: captured 2026-08-26 from an authenticated
session against `https://mcp.skilljar.com/mcp`, and **not re-fetchable** without an
interactive OAuth browser login (FRICTION-001). There is no upstream URL to diff it
against, so its digests are the only integrity record it will ever have. See
`official-mcp/README.md` for what it contains and why.

```
4db4551d767dc10877e376902fcd9459f0f8cf4100469bb5e7453e9741427f70  official-mcp/tool-names.json
643261ab41d5af4324759ede81d57fe9c635260d11a02c80d29c3923bd985f71  official-mcp/registry-list-tools.json
f5a2f58e8dadb2ffb1513d5f427da6edda89744252ce28033cbbe0f242c45ea6  official-mcp/registry-get-delete-tools.json
0ed6f7a8b0fcdb0b0a69c715776ec144c53dc9c2cd3bcbd6ee863ce83df05e19  official-mcp/registry-create-tools.json
e961c93a04c92a32d92a998cb689bf9f2cb72ae53b9a3880ebdf5bc02f46d6a6  official-mcp/registry-update-tools.json
b4f9d2d6b83fbcd30371f91f8b173d5280ae8ad51907d124fcce0d2e5a6be289  official-mcp/registry-people-tools.json
8c47cc42d1ebac44b960c4f363cdbc40d069218167d199ad2b5ce688d4c5c73e  official-mcp/registry-binding-publishing-tools.json
```

## Current pins

<!-- api-review: generated, do not edit -->
| File | Version | Operations | Schemas | Reviewed (UTC) | Source |
|---|---|---:|---:|---|---|
| `skilljar-v1-openapi.yml` | 1.0.0 | 340 | 420 | 2026-12-23 | https://api.skilljar.com/docs/schema.yml |
| `skilljar-v2-openapi.json` | 2.0.0 | 122 | 373 | 2026-12-23 | https://api.skilljar.com/v2/openapi.json |

SHA-256 of the exact bytes here:

```
ef3f3667f2848b6498903373e6e7487ea07f1659b34c4595ba487f07dce83e37  skilljar-v1-openapi.yml
5adbe8af5ad46fe3301dcac3d6f3d7925cee98ed1448c51add34c853addb9337  skilljar-v2-openapi.json
```

SHA-256 ignoring key order, which is the one that shows a real change:

```
8636a5a7b612e716b2c015c67203fdd95f0417690bc7024eb39f77f19fae402a  skilljar-v1-openapi.yml
7bac72840994b43a3f077df0185a1baf38bc6eef5a8d7f0c99dfcbc8ccfe259c  skilljar-v2-openapi.json
```
<!-- /api-review -->

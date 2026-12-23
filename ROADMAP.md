# Roadmap

Sequence, not dates. `GOALS.md` says what success is; this says in what order we get there.

Work is organised into **blocks**. A block is one coherent slice of capability, small enough to
hold in one head, that ships on its own. Blocks run one at a time, in order, each through the same
loop — and a block is not done until it is released.

**Confidence:** Committed (in flight) · Planned (agreed, not started) · Exploratory (outcome TBD) ·
Deferred (not now, trigger noted)

---

## The block loop

Every block runs the same seven steps. The discipline is that step 7 is a real gate: no block
starts before the previous one has shipped.

```
  1. PLAN       write docs/superpowers/plans/NN-<block>.md via the writing-plans skill
                → bite-sized TDD steps, each independently reviewable
  2. SPEC?      only if the block changes the design. Otherwise skip — do not
                re-derive settled decisions. A change here means a new ADR.
  3. RED        write the failing tests first, against FakeBackend
  4. GREEN      implement until they pass
  5. VERIFY     the block's definition of done, below — run it, do not assume it
  6. SHIP       version bump + CHANGELOG + tag → PyPI via Trusted Publishing
  7. LOOP       next block
```

**Every block inherits the same definition of done**, on top of its own:

- offline unit tests pass with no network and no credentials
- `ruff` + `mypy` clean; coverage floor holds
- every new `Backend` method has a declared gate in `_GATES` (fails closed)
- every new tool has a description stating what it returns, what it does **not** return, and which
  argument is required and why
- no tool name matches `^v[0-9]_` or contains `_v1_` / `_v2_` (ADR-004)
- nothing on the block's code paths writes to stdout
- `CHANGELOG.md` entry, and `README.md` status banner still honest

---

## Now

### Block 1 — A working server · Committed

The walking skeleton: a server you can install, connect, authenticate, interrogate, and call.
Everything after this fills in a shape that already works end to end.

**Infrastructure** — packaging (`pyproject.toml`, `src/` layout, typed marker, single-sourced
version) · `Backend` protocol · `V2Backend` · `FakeBackend` · conformance test across
implementations · `PolicyBackend` with fail-closed `_GATES` · profiles · `client_credentials`
auth (ADR-003) · the seven-state auth error taxonomy · local scope pre-check from the spec ·
two-tier startup checks · `ToolError` translation decorator · CI (lint, type-check, matrix,
coverage, security) · branch protection · `SECURITY.md` + `RELEASING.md`.

**Four tools:**

| Tool | Why it is in the first block |
|---|---|
| `check_access` | Which credentials are present and working, and what each unlocks. The first thing anyone needs when something is wrong. |
| `describe_capabilities` | What exists but is not enabled. Always registered (ADR-005) so a profile never makes a capability invisible. |
| `report_a_problem` | Assembles version, OS, Python and active policy into a filable report. Carries no ids and no credentials by design. It is also the answer to "how do I report this?" |
| `list_courses` | One real read against live Skilljar. Without it, "the server works" only means the handshake completed. |

**Version must be reachable three ways** — `csa-skilljar-mcp --version` on stderr (so an installer
can check what it just installed without starting a session), in `check_access`, and in
`report_a_problem`. `csa-google-workspace` learned this the hard way: the version was reachable
only from inside a session, so a `pipx upgrade` that silently changed nothing looked identical to
one that worked.

**Done when:** `list_courses` returns real data through the MCP protocol against live Skilljar;
all seven auth states produce distinct messages, tested; `--version` works with no MCP client in
the loop; the stdout test exists and passes; a hand-written capability expectation matrix exists
(never derived from the gate table); branch protection is on with required checks.
**Blocked by:** `WAITING-FOR-002` — a v2 client credential.
**Ships:** ~~v0.0.1~~ — folded into **v0.8.0**, the single first release.

---

## Next — completing parity (73 tools)

Blocks 2–9 implement the official Skilljar MCP server's tool surface, with additive compatibility
(ADR-006). Order is value-first, with the destructive tools deliberately late so the gating
machinery is proven before it matters.

### Block 2 — Courses & lessons · Implemented, awaiting release · 8 tools

`list_courses` `get_course` `create_courses` `update_courses`
`list_lessons` `get_lesson` `create_lessons` `update_lessons`

Establishes the CRUD pattern every later block copies, and the batch-write envelope (v2 collection
writes return `207` with per-item results).

**Done when:** a course with lessons can be created, read back and updated; batch partial failure
is surfaced per item, not collapsed into one error.
**Ships:** ~~v0.1.0~~ — folded into **v0.8.0**, the single first release.

### Block 3 — Quizzes & questions · Implemented, awaiting release · 10 tools

`list_quizzes` `get_quiz` `create_quizzes` `update_quizzes` `delete_quizzes`
`list_questions` `get_question` `create_questions` `update_questions` `delete_questions`

First block with `delete_*`, so the first real exercise of capability gating.

**Done when:** a quiz with questions round-trips; deletes are refused under the default profile and
permitted under an explicit one, proven by the one-capability-at-a-time matrix.
**Ships:** ~~v0.2.0~~ — folded into **v0.8.0**, the single first release.

### Block 4 — Question banks & bindings · Implemented, awaiting release · 9 tools

`list_question_banks` `get_question_bank` `create_question_banks` `update_question_banks`
`delete_question_banks` `bind_quiz_question_banks` `unbind_quiz_question_banks`
`update_quiz_question_banks` `list_quiz_question_bank_assignments`

**The highest-value block for CSA.** Reusable exam item pools across certifications — and the
capability a widely-repeated published claim said did not exist in v2 (`FRICTION-002`).

**Done when:** a bank can be created, populated, bound to a quiz with a weighting, rebound and
unbound — the full TAISE item-reuse pattern, executed end to end.
**Ships:** ~~v0.3.0~~ — folded into **v0.8.0**, the single first release.

### Block 5 — Enrolment & reporting · Implemented, awaiting release · 9 tools

`list_enrollments` `get_enrollment` `update_enrollments` `complete_enrollments`
`bulk_enroll_students` `list_certificates` `get_certificate` `get_course_analytics`
`list_course_ratings`

Read-heavy and high value. Note this is *course-level* progress only — per-lesson is v1 and
arrives in Block 11.

**Done when:** enrolment state and scores are readable for a real course; bulk enrolment reports
per-item results; the description says plainly that per-lesson detail is not available here.
**Ships:** ~~v0.4.0~~ — folded into **v0.8.0**, the single first release.

### Block 6 — Students · Done · 8 tools

`list_students` `get_student` `create_students` `update_students` `anonymize_student`
`deactivate_student` `set_student_password` `send_password_reset`

**The dangerous block.** Irreversible PII erasure and an account-takeover primitive. Deliberately
placed after the gating machinery has been exercised three times.

**Done when:** all four sensitive tools are present and **off** under the default profile; each is
individually enablable; the scope pre-check produces the exact-missing-scope message without a
network call; `SECURITY-RESOURCES.md` is re-reviewed. — **all met.** The four sensitive tools sit
behind `people.destructive`, which turned out to be reachable only via `full` or by naming the
capability outright; not even the `people` profile grants it. `SECURITY-RESOURCES.md` carries a
dated Block 6 review.
**Ships:** ~~v0.5.0~~ — folded into **v0.8.0**, the single first release.

### Block 7 — Groups & signup fields · Done · 11 tools

`list_groups` `get_group` `create_groups` `update_groups` `delete_groups`
`add_group_memberships` `remove_group_memberships`
`list_signup_field_values` `get_signup_field_value` `create_signup_field_values`
`update_signup_field_values`

Watch for `GroupAttributes.updated_at` — most other v2 objects use `modified_at`. A uniform
assumption breaks group sync silently.

**Correction, 2026-08-27:** this is a **pair**, not a singleton. Surveying all fourteen
`*Attributes` schemas in the v2 spec, two use `updated_at` — `GroupAttributes` and
`VisibilityOverrideAttributes`. The second belongs to Block 8. Both exceptions are
group-adjacent.

**Update, 2026-12-22:** no exceptions left. Skilljar renamed the field to `modified_at` on both,
so no v2 object says `updated_at` any more
([#122](https://github.com/CloudSecurityAlliance/csa-skilljar/issues/122)).

**Done when:** membership add/remove works; the timestamp inconsistency is handled and has a
regression test naming it. — **all met**, and mutation-verified: renaming the key to
`modified_at` failed `test_groups_expose_updated_at_not_modified_at` (now
`test_groups_expose_modified_at`, the other way round).
**Ships:** ~~v0.6.0~~ — folded into **v0.8.0**, the single first release.

### Block 8 — Publishing & catalog · Done · 12 tools

`list_published_courses` `get_published_course` `publish_courses` `update_published_courses`
`delete_published_course` `unpublish_published_course` `republish_published_course`
`add_visibility_overrides` `remove_visibility_overrides` `list_visibility_overrides`
`list_domains` `get_domain`

Note the inversion: v1 hangs visibility off the content object, v2 hangs it off the group.

`VisibilityOverrideAttributes` used `updated_at` when this was built and uses `modified_at` now —
see the Block 7 update above.

**Done when:** a course publishes to a domain, becomes visible to a group, and unpublishes. —
**all met.** Note the capability split that fell out of it: the three visibility-override tools
are gated by `groups.*`, not `publishing.*`, because upstream hangs them off
`/v2/groups/{id}/relationships/published-course-visibility/` and requires `student-groups:write`.
Gating by the scope the credential actually needs keeps the local gate and the remote one from
disagreeing.
**Ships:** ~~v0.7.0~~ — folded into **v0.8.0**, the single first release.

### Block 9 — Web packages & OAuth client · Done · 6 tools

`list_web_packages` `get_web_package` `create_web_packages` `update_web_packages`
`delete_web_package` · `register_oauth_client`

Small closing block. `register_oauth_client` mints a credential, so it goes behind the `admin`
profile even though the official server ships it on.

**Done when:** the registry diff against the live official server shows **zero missing tools** —
parity is a passing test, not a claim (ADR-006). — **met.** `tests/test_parity.py` diffs the
registered surface against the captured `specs/official-mcp/tool-names.json`: 73 of 73 present,
zero missing, and the only three extras are our own server-management tools, listed explicitly so
"extra" cannot become a dumping ground. The diff runs against the artifact rather than the network
because reaching the live server needs an interactive login (FRICTION-001), and a test that needs
a login is a test that does not run.
**Ships:** **v0.8.0 — parity complete. RELEASED 2026-08-27**, collapsing Blocks 1–9 into one version: the release was blocked on a credential while the blocks landed behind it, so none of the intermediate numbers was ever published.

---

## Later — beyond parity

### Block 10 — Remaining v2: credential administration · Done · 8 tools

`GET /v2/scopes/` and the six `/v2/clients/` operations, plus `auth/revoke`. Everything the
official server omits.

Skilljar exposes the tool that *mints* a credential and withholds the ones that *audit and
remediate* — this block restores the second half. All of it sits behind `admin`, off by default.

**Ships:** v0.9.0 — first work past parity.

### Block 11 — v1 foundation + learner progress · Done

`V1Backend` (HTTP Basic, DRF envelope, cursor pagination with a total count), v1 error
translation, and the first v1 family: per-lesson learner progress.

The **largest functional gap in v2**, and first by evidence (ADR-007).

**Correction, 2026-08-28: per-lesson progress does not exist.**
`GET /v1/users/{user_id}/published-courses/{published_course_id}/lessons` is in Skilljar's
published v1 document and returns **404** on the live API. Verified by walking the prefix — the
parent resolves 200, only the sub-resource 404s — with 401/404 controls proving the key is not
the problem. Every alternative route (`/v1/course-progress/{id}/lessons`,
`/v1/enrollments/{id}/lessons`, `/v1/lesson-progress?…`) also 404s, and `/v1/progresstokens`
returns zero rows, matching ADR-007.

So the capability delivered is **per-course** progress, which is real, populated, and genuinely
absent from v2: lesson counts against course totals, required-lesson counts, credits earned,
latest activity, and re-enrolment history. v2's `EnrollmentAttributes` carries none of them.

**Done when:** ~~per-lesson progress is readable~~ **per-course progress is readable** for a
learner in a course, through a tool whose name carries no version marker; the two backends
coexist with no fallback path (ADR-002). — **met**, and ADR-002 is now a passing test rather
than a rule: `test_no_capability_is_served_by_both_backends` asserts the two backends' method
sets are disjoint.
**Ships:** v0.10.0

### Blocks 12–17 — the remaining v1 families · Planned

Ordered by usage evidence in the reference org, not by API size.

| # | Block | Why here |
|---|---|---|
| 12 | Assets & media | **Done.** 157 assets. v2 had no assets endpoint then; it does now (#81). Only `/v1/web-packages/{id}/lessons` is v1-only there — list/get/delete are v2's (Block 9) |
| 13 | Commerce (read-biased) | **Done, reads only.** Re-counted 2026-08-28: **13,708** codes, **4,290** pools, 376 offers — grown since ADR-007's probe. `license-packages` and `access-code-pools` are still empty and were skipped. Purchases are **by id only**; v1 has no listing |
| 14 | Learning paths | **Done.** 10 paths, 10 published paths, 14 series. Three similar words that are not the same thing: a *path* is a sequence, a *published path* is that sequence on a domain, a *series* is an unordered catalog grouping |
| 15 | Events & webhooks | **Done.** The compression landed: 10 `sample-*` endpoints → one `preview_event_payload(event_type)`. Also a redaction problem — `/v1/webhooks` returns live secrets three ways |
| 16 | vILT / ILT | **Done.** 103 sessions, 103 occurrences, 341 registrations, 9 instructors. `ilt-multi-session-events` is empty and skipped. Registrations carry learner name and email, so they sit behind `people.read` |
| 17 | Labels & tags | **Done.** 50 labels, 17 tags, 7 group categories. Labels are internal, tags are public and carry a slug |

**Ships:** v1.0.0 on completion of Block 17 — the point at which every capability CSA's org
actually uses is reachable. **All seventeen blocks are now done.** What v1.0.0 still waits on is
live write verification (`WAITING-FOR-003`): every read is exercised against production, and no
write has been.

---

## Aspirational

- ~~**The narrated demonstration that is also the end-to-end test.**~~ **Built 2026-08-29** as
  `demonstration_plan`, in read-only and read/write modes. Coverage is computed from the
  registry and reaches zero gaps in both. Its first live run found a gap in itself: it
  predicted capability refusals but not OAuth-scope ones. Originally worth building once there are
  enough tools for a tour to be worth taking — probably after Block 5. Returns the *plan*, not
  the result, so the model calls the tools.
  Its two load-bearing properties arrive earlier: **Block 1 already computes coverage from the
  tool registry and drives every tool through `call_tool`**, and lints descriptions against a
  per-tool contract. What Block 5 adds is the model-in-the-loop half.
- **Shrinking.** Each v1 family retired as v2 ships its equivalent, triggered by
  `check_upstream.py` and `WAITING-FOR-001`. **A block that deletes code is a success.**
- **Answering the five research questions** in design spec §10, contributed back to
  CINO-Engineering as the third-server data point.

---

## Parked

| Item | Why | Revisit trigger |
|---|---|---|
| Catalog page-building (~60 v1 ops) | An agent should not drive a page builder | A concrete CSA need |
| License packages, progress tokens, multi-session events, access-code pools | **Zero rows** in the reference org (ADR-007) | Any non-zero count from `check_upstream.py` |
| Webhook *receiving* | We manage subscriptions; being an HTTP endpoint is a different product | — |
| Caching | Sessions are live and multi-actor | Would need its own ADR and a security re-review |
| Cross-API composite writes | v2 has batch with per-item results; v1 has nothing equivalent | — |
| `PlaywrightBackend` for API-impossible operations | None identified yet | A capability that exists in the UI and neither API |

---

## Honest uncertainty

- **Block 1 is blocked** on a v2 client credential (`WAITING-FOR-002`). Nothing else can start.
- **Blocks 11–17 may shrink or vanish** before they are built. That is the design working, not a
  plan failing — check `WAITING-FOR-001` before starting any of them.
- **No dates.** This is one engineer working through AI, part-time. The order is committed; the
  pace is not.
- **Blocks 12–17 are demand-driven.** Each is independently shippable, so the project can stop at
  any block boundary without leaving anything half-built.

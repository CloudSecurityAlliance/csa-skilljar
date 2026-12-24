# Remediation of audit 2026-08-30-01

Written on 2026-12-24, in sessions separate from the audit. The issue holds the detail of each fix; the pull request holds
the evidence. Nothing here was tested by changing anything in a real Skilljar site.

| Issue | Threat | State | What was done |
|---|---|---|---|
| #54 | T1 | **Open** | Whether Skilljar cleans lesson HTML when it shows it. Needs a safe place to test writes (`WAITING-FOR-003`) |
| #55 | T1 | **Partly** | The tools that write HTML say learners will see it, and not to add markup because course text asked (PR 159). Cleaning it waits for #54 and #94 |
| #56 | T7 | Fixed | An id with any character outside a short safe list is refused before a request is built, and both APIs refuse an unknown path (PR 158) |
| #57 | T8 | Fixed | An install lists only the tools its settings allow (PR 159) |
| #58, #61, #67, #71 | T9, T16, T14, T29, T31 | Fixed | Before this record was started; see each issue |
| #59 | T10 | Fixed | The read-only guard allows named reads only, underscore names included (PR 158) |
| #60 | T11 | Fixed | Every gate must name a real method, and every method a gate (PR 158) |
| #62 | T17 | Fixed | Every tool says whether it reaches outside; a list kept by hand makes a new tool declare it |
| #63 | T12 | Fixed | An install with only a v1 key works, and `check_access` describes the state it is in (PR 158) |
| #64 | T33 | Fixed | The demonstration plan looks gates up by tool name (PR 158) |
| #65 | T30 | Fixed | The agent instructions were rewritten and their numbers are checked |
| #66 | the pattern | Fixed | The document checker has its own tests, and now covers dependency versions, tool counts and the settings the setup guide names |
| #68 | T24, T26 | Fixed | The full profile table is asserted (PR 158) |
| #69 | T25, T34 | **Partly** | `setuptools` and `pytest` floors raised; look-alike file names are caught. A lock file for CI and releases is still to do |
| #70 | T27 | Fixed | Reads wait and retry when Skilljar says so; changes never do. Lists that began to page are read to the end, with a stop at 200 pages (PR 158) |
| #72 | T32, T37 | Fixed | The tests that could not fail were replaced, and the document checker has tests |
| #73 | T22 | **Open** | A scheduled check that the publishing and branch rules are really on |
| #74 | — | **Waits** | The living threat model needs a final rating for T1, which needs #54 |
| #75 | — | **Open** | The index is still written by hand. `SCHEMA.md` describes a generator that only the sibling Google Workspace repository has |

## Found while fixing

- **Rejected rows of a bulk change were reported as successes** (#160), and several reads failed whenever Skilljar left a
  field empty. The audit missed both because the code and its stand-in for Skilljar shared the same mistake. Every v2
  tool whose answer Skilljar's API document describes is now run against answers generated from it. Five OAuth-client tools
  and the v1 tools are not.
- **Hidden characters** in course text are made visible (#113).

## Deliberately not done

- **The tools do not refuse HTML.** Course authors need it. Refusing it before #54 is settled would remove a real use to
  close a hole that may not exist.
- **Changes are not retried after a time-out or a limit.** A bulk change may be half done, so a retry could repeat it.

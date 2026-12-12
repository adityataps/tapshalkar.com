# Workspace QA — December 12, 2026

Scope: the chat workspace and current static pages based on `38b09c3`, plus the
new-conversation fix on `codex/website-workspace-qa`. Resilience changes being built
in the parent worktree require a final integration pass after this commit is merged.

## Fixed behavior

The storage operation reuses the active empty conversation or an existing empty
conversation before creating one. The button is disabled in an empty thread. The
storage guard also protects stale handlers and rapid repeated events before React
rerenders. Actual conversations can still start another thread, including while a
response is streaming. Existing twelve-conversation retention remains in effect.

## Verification

| Check | Result |
| --- | --- |
| Frontend unit tests | 12 passing, including repeated requests/history retention and real-turn creation |
| ESLint / TypeScript / static export | Pass |
| Browser suite | 3 passing: rapid creation, chat/trace/preferences/deletion/reload, mobile/timeline |
| Rapid clicks | 30 consecutive calls produce one empty thread; no extra history eviction |
| Reuse from an older conversation | Existing empty thread selected; saved conversation count unchanged |
| New thread during a live response | Partial assistant text retained, excluded from future context; running span closes cancelled |
| Stream animation | Earlier word DOM elements preserved as new words arrive and on completion |
| Trace interaction | Live timing, step inspection, graph correlation, keyboard tab switching pass |
| Graph after cooling | 67 px drag and 47 px spring movement after release |
| Graph tab preservation | Same canvas element; exact rendered image and zoom survive Graph → Trace → Graph |
| Tooltip | Colored node type, label, and description visible on hover |
| Keyboard node inspector | Open/select/close works without page overflow |
| Timeline filtering | Intermediate collapse geometry observed; hidden entries inert; details expansion survives filtering |
| Navigation | About, Timeline, Resume, Writing order and page navigation pass |
| Responsive bounds | No horizontal/vertical workspace page overflow at 1440×768, 1280×720, 390×844, 320×568 |
| Reduced motion | Stream fade and CSS transitions disabled; cancellation UI still works |
| Browser runtime errors | None observed in interaction pass |

Browser coverage is headless Chromium. Paid model responses used local timed SSE
fixtures; no model credits were spent. Timeline tests read real public repository
content through the existing local backend. A temporary read-only API proxy allowed
the isolated QA frontend on port 3011 without changing production CORS configuration.

Desktop, mobile, graph, trace and tooltip screenshots were inspected locally under
`frontend/test-results/` (ignored generated artifacts).

## Integrated follow-up

After the isolated QA commit was applied to the main worktree, the complete browser
suite additionally covers model fallback, cached tool outages, all-model-unavailable
composer behavior, and stopping status polls after admission cooldown. A local actual
Worker/Durable Object test covers RPC authorization, origin signatures, streamed
forwarding and shared admission limits. New backend regressions cover shared budgets,
circuit recovery, wrapped Google errors, authored cache provenance, production bypass
and replay rejection, deadlines, missing prices and historical observation refinement.

IBM Plex Mono is bundled in the export; the browser confirms the font loaded. Native
canvas measurement confirms9px dashes/5px gaps and6px/s reverse evidence flow. Updated
viewport/font checks include390×844 and320×568; streaming/reduced-motion/timeline
checks were repeated after integration. Device Safari/touch/keyboard testing remains
unverified. No production deployment or paid-model test requests were performed.

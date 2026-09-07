# Phase 8 Product UX and Design System

**Status:** FROZEN by Prompt 8.1; applied by Prompt 8.2; final audit passed and Phase 8 frozen by Prompt 8.3

**Last verified:** 2026-09-06

## 1. Purpose and authority

This is the canonical visual and interaction contract for the proven GitHub Issue → PR workflow.
It replaces the earlier through-Phase-5 browser-shell specification. Prompt 8.2 applies this
system across the product; Prompt 8.3 audits the result. Neither prompt may invent a competing
visual language or change server truth, workflow authority, or frozen backend state names.

The browser remains a projection of authenticated durable state. PostgreSQL is canonical, events
only trigger or accelerate refetch, and every status, action, artifact, and external identity shown
must come from validated server data. Motion can explain a real transition; it cannot create one.

## 2. Product character and principles

The product is a serious engineering workbench: graphite surfaces, crisp boundaries, restrained
semantic color, dense evidence, and clear human decision points. It should feel calm under load
and precise during review. It must avoid glossy gradients, glass-card stacks, ornamental glow,
chatbot styling, fake dashboards, decorative agents, celebration that obscures evidence, and
visual novelty without an operational purpose.

Five principles govern every screen:

1. **Truth before spectacle.** Show the durable state, checkpoint, evidence, and uncertainty.
2. **Evidence has hierarchy.** Current state and required action lead; provenance and identifiers
   remain available as secondary detail.
3. **Density follows the task.** Onboarding breathes; execution, terminal, and diff views are
   compact and scannable.
4. **Human authority is visible.** Approval, rejection, publication, and cancellation have explicit
   labels and consequences. Approval never looks like publication.
5. **One system, few primitives.** Reuse tokens and demonstrated patterns before adding CSS or a
   component. A new primitive requires at least two real uses or a unique accessibility behavior.

## 3. Foundation tokens

`apps/web/app/globals.css` is the only CSS token source. `apps/web/lib/design-system.ts` is the
typed lifecycle-presentation source. Tailwind is not installed and must not be introduced merely
for Phase 8. No component may create a competing JavaScript theme or local palette.

### Typography

The sans stack is Inter when locally available, then the system UI stack. No remote font request
is required. The monospace stack is SFMono-Regular, Consolas, Liberation Mono, then monospace.

| Role | Token | Size / behavior | Weight and use |
| --- | --- | --- | --- |
| Display | `--type-display` | `clamp(32px, 5vw, 54px)`, tight leading | 700; dashboard hero only |
| Page title | `--type-title` | `clamp(28px, 4vw, 42px)`, tight leading | 700; one `h1` per page |
| Section heading | `--type-heading` | 18px | 650–700; major region headings |
| Compact heading | `--type-subheading` | 13px | 650–750; panels, cards, controls |
| Body | `--type-body` | 14px / `--leading-body` | 400–550; default prose |
| Metadata | `--type-meta` | 12px | identifiers, timestamps, counts |
| Compact metadata | `--type-compact` | 11px | dense rows only; never long prose |
| Code / terminal / diff | `--type-code` | 12px / `--leading-code` | monospace; preserve alignment |

Use `--tracking-tight` for titles and `--tracking-label` only for short uppercase labels. Button
text uses compact-heading weight at metadata size. Do not use text below 11px. Existing 7–10px
technical labels are debt for Prompt 8.2. Prose wraps normally; IDs and paths use
`overflow-wrap: anywhere`; one-line navigation and compact labels may truncate with a visible title or accessible
name. Code, terminal, and diff content never ellipsize. They scroll or wrap according to their
content contract.

### Spacing

The scale is `4, 8, 12, 16, 24, 32, 48px` through `--space-1` to `--space-7`.

- Page gutters: 32px desktop, 24px laptop, 16px narrow.
- Workspace gutters: 24px desktop/laptop, 14–16px narrow.
- Primary panel padding: 24px comfortable, 16–18px compact.
- Card padding: 16px; dense technical row padding: 8–12px.
- Section gaps: 24–32px; control groups: 8–12px; inline metadata: 4–8px.
- Mobile reductions may move one step down the scale but cannot make targets or code unreadable.

One-off spacing is allowed only for fixed geometry such as a status marker or breakpoint minimum.
Prompt 8.2 replaces arbitrary repeated values as it touches each screen; Prompt 8.1 does not churn
every existing selector.

### Surfaces, borders, radius, and elevation

| Layer | Token / rule | Purpose |
| --- | --- | --- |
| Canvas | `--canvas` | Application background |
| Primary | `--surface-1` | Main workspace and navigation body |
| Secondary | `--surface-2` | Cards, grouped controls, secondary panels |
| Selected | `--surface-3` | Selected navigation/items and hover emphasis |
| Inset | `--surface-inset` | Terminal, output, diff, code, and nested evidence |

Use `--border` for normal separation and `--border-strong` for selection, focus-adjacent emphasis,
or technical containers. Adjacent workspace regions share boundaries instead of becoming nested
cards. Radius is 6px for controls/insets, 8px for cards, and 10px for primary panels. Pills are
reserved for short status or filter chips. `--shadow-raised` is allowed only for a floating dialog,
drawer, or sticky overlay; ordinary cards use borders without shadows. Hover raises contrast by
one surface step. Selection needs background plus border or marker, never color alone.

### Semantic color

| Meaning | Token | Required companion signal |
| --- | --- | --- |
| Neutral / pending | `--text-muted`, `--text-faint` | label plus ring or neutral dot |
| Active / in progress | `--info` or `--accent` | active label plus event/checkpoint text |
| Informational | `--info` | information label or icon |
| Success / approved | `--accent`, `--approved` | “Passed”, “Approved”, or check marker |
| Warning | `--warning` | warning label and explanation |
| Error / failure | `--danger` | alert label and safe failure text |
| Blocked / stale base | `--blocked` | blocked label, warning marker, required action |
| Cancelled | `--cancelled` | cancelled label and stop marker |
| Approval required | `--approval` | person marker and explicit action text |

Contrast must meet WCAG AA for normal text and controls. Color never carries status alone. Do not
reuse success green for active work or warning amber for ordinary selection.

## 4. Density modes

Density belongs to a region, not a user preference toggle in this phase.

| Context | Density | Rules |
| --- | --- | --- |
| Dashboard and connection | Comfortable | 16px+ body copy, larger gaps, one primary action |
| Repository and issue selection | Standard | 40px minimum rows, clear selected state, concise metadata |
| Analysis and planning | Compact | 11–14px hierarchy, 8–16px rows, grouped evidence |
| Execution and timelines | Dense technical | 12px monospace output, persistent stage, collapsible detail |
| Review and publication | Focused technical | diff gets width; decision actions remain visually separate |

Pointer/touch targets are at least 40px for primary actions and 36px for compact desktop controls.
On coarse-pointer or narrow layouts, all interactive targets must be at least 44px. Dense visual
rows may be shorter only when the row itself is not interactive.

## 5. Canonical component inventory

Use current components and CSS patterns as the starting point. Prompt 8.2 may extract a component
only when reuse or accessibility behavior warrants it.

| Pattern | Canonical implementation / contract |
| --- | --- |
| Button | `.primary-button`, `.secondary-button`, `.text-button`; explicit verb, disabled state, visible focus |
| Link/action | `.nav-link`, `.oauth-link`, or text action; links navigate, buttons mutate/refetch |
| Status chip | `.connection-badge`, `.phase-chip`, or a shared successor using semantic tone plus text |
| Panel | `.panel`, `.workspace-panel`; one region, shared boundary, labelled heading |
| Card | existing selection/status cards; use only for a discrete selectable or summarized entity |
| Section heading | `.panel-heading`, `.planning-section-heading`; title plus optional bounded metadata |
| Metadata row | semantic `dl` patterns such as `.analysis-binding`; labels and values remain selectable |
| Empty state | `.empty-state` / `.compact-empty`; says what is absent and the available next action |
| Notice | `.notice`, `.success-notice`, `.error-notice`; use `status` or `alert` by urgency |
| Progress/state | typed lifecycle presentation plus durable checkpoint; no percentage without real measure |
| Code block | monospace inset surface; wraps paths, never executes or renders HTML |
| Terminal/output | `.execution-workspace pre`; read-only, bounded, redaction/truncation disclosed |
| Diff | `.review-workspace pre`; inert exact text, horizontal scroll, keyboard focus |
| Timeline row | semantic ordered list, timestamp/sequence, label, detail, status marker |
| Review actions | approve and reject grouped at the exact-artifact boundary; consequence copy visible |
| Publication actions | separate publish/recover/cancel group; durable external checkpoint visible |
| Repository/issue item | `.selection-card` / `.issue-card`; native button, selected state, bounded metadata |
| Navigation/tab | `.nav-link`; current destination conveyed programmatically and visually |

Warnings, failures, blocked states, and empty states must not be represented by a generic card with
only different color. They need distinct heading text, concise cause, retained evidence, and a safe
next action when one exists.

## 6. Iconography

The repository currently has no icon dependency. Phase 8 freezes a dependency-free icon approach:
a small local `Icon` primitive may use audited inline SVG paths when Prompt 8.2 demonstrates need.
Use a 24px viewBox, 1.5px stroke, round joins/caps, and rendered sizes of 16px inline, 20px in
controls, or 24px in empty states. Do not mix filled and outline families in one context.

Icons reinforce labels; they do not replace ambiguous action text. Icon-only controls are limited
to universally understood compact actions, require an accessible name and 40px target, and need a
tooltip where meaning is not obvious. Status markers are decorative only when adjacent text names
the state. Unicode glyphs currently used in empty states are legacy debt for Prompt 8.2; do not add
more. Decorative icon repetition, product mascots, and animated icons without state meaning are
forbidden.

## 7. Lifecycle presentation contract

`apps/web/lib/design-system.ts` covers every frozen backend state exactly once. Unknown states do
not receive a guessed presentation. The UI may refine copy using a durable checkpoint, but cannot
change the state meaning below.

| Backend state | User label | Tone / marker | Progress and motion | Primary / secondary information |
| --- | --- | --- | --- | --- |
| `CREATED` | Queued | neutral / ring | static | run/base binding / creation metadata |
| `ANALYZING` | Analyzing repository | active / dot | event-driven activity | current analysis / scope and budget |
| `PLANNING` | Planning implementation | active / dot | event-driven activity | plan stage / attempts and tools |
| `IMPLEMENTING` | Implementing in sandbox | active / dot | event-driven activity | isolated change / attempt and paths |
| `VERIFYING` | Verifying implementation | active / dot | event-driven activity | current checks / output evidence |
| `REPAIRING` | Repairing failed checks | warning / warning | event-driven activity | diagnosis / bounded repair metadata |
| `PREPARING_REVIEW` | Preparing review | information / ring | event-driven activity | verified handoff / artifact lineage |
| `WAITING_APPROVAL` | Human approval required | approval / person | static attention | exact diff and decision / provenance |
| `PR_CREATING` | Creating approved pull request | active / branch | event-driven activity | confirmed step / external identifiers |
| `COMPLETED` | Pull request created | success / check | static completion | PR link / branch, commit, summary |
| `FAILED` | Run failed | error / stop | static | safe cause / evidence and recovery |
| `CANCELLED` | Run cancelled | cancelled / stop | static | durable cancellation / last checkpoint |
| `REJECTED` | Artifact rejected | error / stop | static | decision / retained review evidence |
| `BLOCKED_STALE_BASE` | Blocked by stale base | blocked / warning | static | unsafe base change / captured vs observed base |

Queued is never “running.” Active stages never show a fake percentage. `WAITING_APPROVAL` cannot
look completed or published. `PR_CREATING` cannot show a success treatment until a persisted PR
identity accompanies `COMPLETED`. A historical approved decision remains visually distinct from
current publication authority.

## 8. Motion system

Motion tokens are 100ms fast feedback, 180ms normal transition, and 280ms deliberate state change.
Allowed curves are `--ease-standard`, `--ease-enter`, and `--ease-exit`.

- Hover/focus feedback uses 100ms and never moves layout.
- Small content enters may use opacity plus at most 4px translation over 180ms.
- A durable lifecycle change may use 280ms once, after canonical state changes.
- Exit motion must be shorter than entry and must not delay an action or state update.
- Real progress may animate only while the corresponding durable state is active. Event arrivals,
  not timers, advance steps.
- Code, terminal, and diff surfaces do not slide, scale, type out, or auto-scroll unexpectedly.
- `prefers-reduced-motion: reduce` removes nonessential animation and collapses transitions to near
  zero while retaining immediate state markers.

Fake progress timers, perpetual ambient movement, shimmer with no real pending request, pulsing
completed states, delayed buttons, confetti, and motion that hides latency or errors are forbidden.
Prompt 8.1 defines these rules and adds tokens only. Prompt 8.2 owns event-driven implementation.

## 9. Responsive workspace strategy

The workflow remains complete at every width; layout changes, capability does not.

- **Large desktop, 1280px and above:** repository context, primary work, and inspector may remain
  visible together. Diff/execution can claim the primary region; secondary evidence stays bounded.
- **Laptop, 900–1279px:** two primary regions remain adjacent when each meets its minimum width;
  inspector moves below or into a labelled tab. Sticky stage and action bars are allowed.
- **Tablet, 720–899px:** one primary region at a time, with semantic tabs or disclosures for
  context/evidence. Decision actions remain near review content and restore focus when panels close.
- **Narrow, below 720px:** regions stack in workflow order. Navigation stays reachable, actions
  become full-width where useful, and drawers are optional. No desktop three-column squeeze.

Repository lists need 260px, readable prose panels 320px, terminal/code 360px, and side-by-side diff
at least 720px. Below those widths, code and diff use contained horizontal scrolling; the page
itself must not horizontally scroll. Terminal may wrap output but never command identity. Diff
preserves exact line whitespace. Sticky headers/actions must not cover focused content and must
respect safe-area insets. Long IDs, refs, and paths wrap or scroll inside their region.

## 10. Accessibility baseline

- Use one `main` and `h1` per route; headings descend without skipped levels inside regions.
- Use native buttons, links, inputs, lists, details, headings, `dl`, `code`, `pre`, and `time` before
  ARIA. Every region and complementary panel has an accessible name.
- Keyboard order follows visual/workflow order. No positive `tabIndex`. Scrollable code, terminal,
  and diff surfaces use `tabIndex={0}` and an accessible label.
- The shared `:focus-visible` ring applies to links, buttons, form controls, summary, and explicit
  focus targets. Focus is never removed. Dialog/drawer work in 8.2 must trap, restore, and announce
  focus correctly.
- Forms need persistent visible labels, instructions before controls, and errors associated through
  `aria-describedby`/`aria-errormessage`. Disabled controls cannot be the sole explanation.
- Use polite status for routine updates and alerts for failures requiring attention. Do not announce
  every streamed terminal fragment.
- Status combines text with marker/icon and, when needed, shape. Contrast and 200% zoom must retain
  content and actions. Coarse-pointer targets are at least 44px.
- Untrusted repository, issue, terminal, and diff text stays inert. Links are validated and visibly
  distinct from plain text.
- Reduced motion is automatic; no feature or state information depends on animation.

Prompt 8.2 implements missing shared behavior while polishing. Prompt 8.3 performs the final
keyboard, focus, screen-reader, zoom, contrast, reduced-motion, and route-by-route audit.

## 11. Current inventory and Prompt 8.2 debt

The current application has two routes, nine workflow components, one global stylesheet, no
Tailwind configuration, and no icon or motion dependency. It already uses semantic regions,
native controls, live/alert roles, inert preformatted output, durable reconstruction, bounded
content, visible focus, and reduced-motion suppression.

Prompt 8.2 must address these observed inconsistencies systematically:

- replace scattered 7–10px text and arbitrary spacing/radius values with the frozen scales;
- consolidate repeated headings, metadata grids, notices, state blocks, and action groups;
- apply the lifecycle presentation mapping to analysis, review, and publication as well as planning
  and execution;
- replace legacy empty-state glyphs with the frozen local icon treatment;
- normalize selected repository/issue emphasis and other hover/selected/focus treatments;
- establish laptop/tablet region switching instead of relying only on 1100px and 720px stacking;
- normalize button target sizes, disabled explanations, hover/selected/focus treatment, and mobile
  coarse-pointer targets;
- give terminal, diff, and publication evidence deliberate workspace priority;
- update stale Phase 4/5 page labels and copy to represent the proven full workflow;
- add event-driven motion only where it clarifies real request or lifecycle transitions;
- preserve focus and announce changes when responsive regions, disclosures, or recovery states open.

Prompt 8.2 also owns full landing/onboarding, dashboard, issue browser, analysis, planning,
execution, review, publication-success, loading/empty/error/cancelled, and responsive polish.

## 12. Prompt boundaries and do/don't rules

Prompt 8.1 freezes tokens, patterns, lifecycle presentation, motion, responsive strategy,
accessibility expectations, and the debt inventory. Its implementation is limited to token
normalization, shared lifecycle constants, foundational focus/target corrections, and tests.

Prompt 8.2 applies the system across all actual screens, extracts demonstrated shared primitives,
adds purposeful event-driven motion, and repairs responsive and accessibility behavior found while
polishing. It must use real server state and cannot redesign backend contracts.

Prompt 8.3 performs the ruthless visual and accessibility audit, fixes proven residual UI defects,
and supplies final route/state evidence. It does not invent a second design system.

Do use canonical tokens, existing/shared components, deterministic lifecycle mappings, explicit
status language, contained technical overflow, and native semantics. Document a justified
exception beside the selector or component when a token cannot express real geometry.

Do not add one-off palettes, arbitrary animation, fake percentages, fabricated skeleton progress,
HTML rendering for hostile text, ambiguous icon-only actions, hidden failures, success styling for
pending work, nested cards for every grouping, or a new styling/icon/motion dependency without a
demonstrated gap and authorized scope.

## 13. Prompt 8.1 gate

All major screens can now be built and polished from this documented component/state system. The
CSS and typed lifecycle sources agree with the specification. Prompt 8.1 changes no backend,
database, migration, GitHub, orchestration, sandbox, provider, or frozen Phase 1–7 contract.

## 14. Prompt 8.2 application record

Prompt 8.2 applies this unchanged system across the real product. Shared dependency-free icons,
status badges, notices, loading skeletons and lifecycle strips now serve the entry, GitHub source
selection, analysis, planning, execution, review and publication surfaces. All canonical run states
are available through the shared lifecycle strip; technical state identity remains visible.

Repository/issue selections, immutable preparation, analysis metrics/context, plan/tool timelines,
command/attempt evidence, review files, approval, publication checkpoints and PR success use the
frozen type, spacing, surface, status and density rules. Review adds bounded changed-file navigation
and exact before/after disclosures. Publication shows only the five existing durable external
checkpoints and renders success only from a validated persisted PR URL/number.

Motion is limited to canonical-token entry, durable state/component insertion, and disclosure
feedback. Historical output is immediately present and is never replayed as streaming. Loading
skeletons appear only during real requests. The 1280/900/720 strategy is implemented with
three/two/one-region degradation and contained technical overflow. Reduced-motion CSS removes
transforms and all new animations without removing state information.

## 15. Prompt 8.3 final audit record

Prompt 8.3 audited the rendered and source implementation across hierarchy, spacing, typography,
contrast, overflow, loading stability, responsive degradation, keyboard/focus, semantics, zoom and
text scaling resilience, reduced motion, non-color status, labels, runtime logs and network-error
presentation. It corrected faint metadata contrast, narrow-header identity, duplicate loading
announcements, clipped disclosure focus and selection-group semantics without changing the frozen
type, spacing, surface, component, lifecycle, motion or breakpoint systems.

All frontend gates, 14/14 lifecycle coverage, token/static checks and the Phase 8 cross-phase audit
pass. Exact manual coverage and the browser viewport/zoom tooling limitation are recorded in
[PHASE_8_AUDIT.md](PHASE_8_AUDIT.md). Phase 8 is COMPLETE / AUDITED / FROZEN.

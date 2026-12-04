# Spec: session deliverables

Repos that own the code: `thinking-canvas-be` (schema, parsing support, observer, report) and `thinking-canvas-frontend` (tags, chips, report UI, carry-forward). Change the backend contract first, then sync the frontend types.

## Problem

A thinking session should end with things the user takes away and acts on: what clicked, what to do, what to think about next, what is missing. Today, nothing is collected. The Observer writes `session_learnings` at session complete, but it has no ranking, no persisted report and no carry-forward. The user has no way to mark an item as a deliverable.

The value comes in two kinds:

- **Explicit.** The user marks items themselves while thinking.
- **Implicit.** The Observer finds what the user surfaced without marking it, and ranks it by how much attention it needs.

The user acts on the deliverables outside the canvas, then comes back. The next session opens with what is still open.

## Terms

- **Session.** One sitting on a canvas: the user presses Start, then **Done** at the bottom right. This is the existing `sessions` table.
- **North star.** `canvases.original_intent`, one per canvas and fixed after creation. This exists today.
- **Sitting goal.** An optional one-line goal for this session, typed at Start. It is new.
- **Deliverable item.** One tagged or observed item. It has one of five types, listed below.
- **Report.** A frozen record of a session's deliverables, written at Done.
- **Carry-forward.** The open actions and questions from earlier sessions, shown when a session starts.

## Item types

The same five types are used by the user and by the Observer:

| Type | Meaning |
|---|---|
| `takeaway` | something that clicked. It also covers good points, facts and insights. |
| `action` | something to go and do outside the canvas |
| `question` | something to think about in a later session |
| `idea` | something that could be built or tried |
| `gap` | a hole or contradiction in the reasoning |

## Build order

Each stage ships on its own and is useful without the next one.

1. **Tagging.** `#type` tags, chips and `deliverable_items` rows.
2. **Report.** The frozen report at Done with the Direction (no verdict yet), You marked and Loose ends sections, plus carry-forward on Start.
3. **Observer at session end.** The Observer writes ranked items and the direction verdict into the report.
4. **Observer during the session.** With Observer mode on, it suggests items live as ghost nodes.
5. **What is left.** Whatever stages 1 to 4 show is missing. No scope yet.

## Data model

### `deliverable_items` (new, replaces `session_learnings`)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | |
| `canvas_id` | uuid | RLS by canvas ownership, like other canvas tables |
| `session_id` | uuid, nullable | Null when the item was tagged with no active session. It is set when the next session starts. |
| `source` | `user \| observer` | who created the item |
| `type` | `takeaway \| action \| question \| idea \| gap` | |
| `element_type` | `node \| edge \| context_note`, nullable | the main element. Null for an observer item about the whole canvas. |
| `element_id` | uuid, nullable | |
| `related_element_ids` | uuid[] | other elements an observer item spans. Empty for user items. |
| `content` | text | User items: the element's text with the tag removed, re-synced on every save while the session is active. Observer items: the observer's own wording. |
| `status` | `proposed \| open \| done \| dismissed` | see the status flow below |
| `reason` | text, nullable | Observer items: one line on why this matters. On dismiss: the user's optional reason. |
| `rank` | int, nullable | observer items only |
| `scores` | jsonb, nullable | observer items only: `{criticality, urgency, leverage, confidence}` |
| `created_at` | timestamptz | when the user tagged the item or the observer noticed it. The report shows it. |

The item stays in the session in which it was first tagged. Editing the element in a later session does not move it.

**Status flow**

- A user item starts `open`.
- An observer item starts `proposed`. Accept makes it `open`. Dismiss makes it `dismissed`, with an optional reason.
- Ticking an item in carry-forward makes it `done`.
- To count the observer's accepted items, count `source = observer` items whose status is `open` or `done`.

### `session_reports` (new)

There is one row per closed session, written at Done and never updated afterwards.

- `id`, `session_id`, `canvas_id`, `created_at`
- `north_star` and `sitting_goal`: copied as they were at Done
- `direction`: `{verdict: moved_toward | drifted | stalled, evidence: string[], proposed_goal?: string}`, null before stage 3
- `items`: a copy of each item at Done (`id`, `source`, `type`, `content`, `element_type`, `element_id`, `related_element_ids`, `reason`, `rank`, `created_at`)
- `loose_ends`: a copy of the empty nodes at Done

Editing or deleting an element later never changes a report that is already written.

### `sessions`

Add `sitting_goal text null` and `observer_mode boolean default false`. Both are set at Start.

### Migration

`session_learnings` rows map to `deliverable_items` with `source = observer`:

- `question` becomes `question`.
- `contradiction` becomes `gap`.
- `empty_node` rows are dropped, because loose ends are worked out when the report is written.

Drop `session_learnings` once nothing reads it.

## Behaviour

### Stage 1: tagging

1. **Syntax.** `#takeaway`, `#action`, `#question`, `#idea` and `#gap`, in any position. `#` labels an item and `@` calls an agent (`@expander`). Matching ignores case and needs a word boundary, so `#ideas` and `#gapfill` do not match.
2. **Where.** Node text, edge labels and context note text.
3. **When.** Tags are parsed on save, the same hook point as `@expander` detection.
4. **Several tags.** One element can carry several tags, and each tag is its own item. A tag repeated on the same element counts once.
5. **Sync.** On save, the element's items are made to match its tags:
   - A new tag inserts a row.
   - A removed tag deletes its row.
   - Every remaining tag gets its `content` refreshed.

   This runs only while the item's session is active, or while `session_id` is null. Items from closed sessions are left alone.
6. **Delete.** Deleting an element deletes its user items. A report that is already written keeps its copies.
7. **No active session.** The chip still shows and the row gets a null `session_id`. When the next session starts, these rows are given its id.
8. **Chips.**
   - Nodes and context notes show a coloured chip for each type.
   - Edges show the chip on the edge. The tag text is removed from the displayed label and does not count toward the 80-character label limit.
9. **What counts as content.**
   - A node or context note uses its whole text with the tags removed.
   - An edge uses its label with the tags removed. If that is empty, it uses `"<from node> → <to node>"`.

### Stage 2: report and carry-forward

1. **Start.**
   - Start asks for the optional sitting goal and, from stage 4 on, the Observer mode toggle.
   - Start then shows the **carry-forward panel**: every `open` `action` and `question` item on this canvas from earlier sessions, oldest first.
2. **Carry-forward.**
   - Each item has a checkbox. Ticking it sets `done`.
   - A question can also be closed by linking it to the node that answers it. Drawing an edge from the question's element to a node and choosing "answers this" sets `done`.
   - This is where the unused `carry_forward_ids` field gets used.
3. **Done.** Done writes the `session_reports` row and opens the report. The existing `SessionCompleteModal` becomes the report.
4. **Report screens.**
   1. **Direction.** The north star and the sitting goal. From stage 3, it adds the verdict and 2 or 3 lines of evidence. If the sitting goal was blank, the Observer proposes one here, phrased as "it looked like you were trying to…".
   2. **You marked.** Grouped in this order: actions, questions, gaps, ideas, takeaways. Within each group, items follow canvas order (`seq`) and each shows its `created_at`. The AI never re-ranks these.
   3. **Observer found** (from stage 3). Ranked by `rank`. Each item shows its content and reason line, with Accept and Dismiss. Dismiss takes an optional reason. The top 7 are shown, and the rest sit under "more".
   4. **Loose ends.** A footer listing empty nodes.

   Clicking any item pans the canvas to its element and its `related_element_ids`.
5. **Past reports.** The mock `SessionInsightsPanel` becomes the list of past reports for the canvas. The mock `OpenThreadsRail` becomes the carry-forward list, so it stays visible after Start.
6. **No score.** The report shows no count-based score. Internally, track how many `action` and `question` items are closed or picked up in later sessions.

### Stage 3: Observer at session end

1. **Input.** It runs in `session-complete.ts` and reads the whole canvas, the north star, the sitting goal and this session's user items, so it does not repeat what the user already marked.
2. **Output.** `deliverable_items` rows with `source = observer`, `status = proposed`, a `reason`, `scores` and a `rank`. It also writes the `direction` block for the report.
3. **Rubric.**

   | Dimension | Scale | What it asks |
   |---|---|---|
   | Criticality | 1 to 3 | If this is ignored, how much does it hurt the north star or the sitting goal? |
   | Urgency | 1 to 3 | Does it block the user's next step, or can it wait? |
   | Leverage | 1 to 3 | Would resolving it settle several other open items? |
   | Confidence | 0 to 1 | How sure the Observer is that this is real and not noise |

   Rank = (criticality × urgency + leverage) × confidence. These weights are a starting point, to be tuned later from accept and dismiss history. The report shows the reason line, not the numbers.
4. **Direction verdict.** One of `moved_toward`, `drifted` or `stalled`, judged against the sitting goal if there is one and the north star otherwise. Evidence is 2 or 3 concrete lines, e.g. "70% of new nodes were about onboarding. The goal was pricing."
5. **Report timing.** The report is written after the Observer finishes. Until then, the report shows "Observer is still reading…" for its sections.

### Stage 4: Observer during the session

1. **Toggle.** Observer mode is set at Start and lasts for that sitting only. When it is off, the Observer does nothing until Done.
2. **Live suggestions.** The Observer sends ghost nodes with a type chip through the existing ghost pipeline: SSE stream, `structure_start`, then `ghost_chunk`, then `structure_done`. Each one is backed by a `proposed` observer item.
3. **Accept and reject.** These use the existing ghost flow.
   - Accept creates the node and sets its item to `open`.
   - Reject sets the item to `dismissed`, with the optional reason.
4. **At Done.** The Observer adds anything it held back. The report's Observer found screen lists both the live suggestions and the new ones, ranked together. Live suggestions the user already accepted or dismissed show their outcome and need no action.

## Where it lands (to verify while implementing)

- **Backend**
  - Migrations for `deliverable_items`, `session_reports` and the new `sessions` columns, plus the `session_learnings` migration.
  - `types/index.ts` and `.ai/context/FRONTEND-CONTRACT.md`, `DATABASE-SCHEMA.md`.
  - `src/pipeline/session-complete.ts` and `src/agents/observer.ts`.
  - Session start and complete routes: sitting goal, observer mode, carry-forward.
- **Frontend**
  - `src/lib/agent-mentions.ts`, or a sibling `deliverable-tags.ts`, for the parser.
  - `HumanNode.tsx`, the edge components and the context note UI for chips.
  - `use-session-lifecycle.ts` and `session-store.ts`.
  - `SessionCompleteModal` becomes the report.
  - `SessionInsightsPanel` and `OpenThreadsRail` get real data.
- **Writes.** Decide which side syncs `deliverable_items` on save. The frontend writes nodes, edges and notes directly with supabase-js, so the sync could run there, or in a database trigger that parses the text. Settle this in the stage 1 issue.

## Tests

- **Parser:** each type, several tags, repeated tags, case, word boundary (`#ideas` does not match), tags inside edge labels, tag removal for content.
- **Sync:** adding, removing and editing a tag inserts, deletes and refreshes rows. Items from closed sessions are untouched. Deleting an element deletes its items.
- **No active session:** a tagged row has a null `session_id`, which is set at the next Start.
- **Report:** frozen at Done. Editing or deleting an element afterwards does not change it. Grouping and order of You marked.
- **Carry-forward:** only `open` actions and questions from earlier sessions. Ticking sets `done`. Linking an answering node closes a question.
- **Observer:** ranking follows the rubric formula. It does not repeat items the user already tagged. It shows the top 7 with the rest collapsed. The direction verdict is present.
- **Live mode:** accept and reject change the item status. With the toggle off, nothing is suggested.
- After stage 1, run the `canvas-element-check` skill for chips on nodes, edges and notes.

## Out of scope

- Tagging only part of an element's text. To tag part of a node, split it into its own node.
- A score or count shown to the user.
- Export to the thinking-loop. It stays a separate internal tool.
- Changing the north star after canvas creation.
- Stage 5.

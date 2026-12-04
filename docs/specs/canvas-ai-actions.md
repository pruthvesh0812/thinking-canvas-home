# Spec: AI actions on selected nodes

Repos that own the code: `thinking-canvas-be` (contract, classifier, General agent, run flow) and `thinking-canvas-frontend` (hover bar, context-bar commands, action chip, answer displays, AI display popover). Change the backend contract first, then sync the frontend types.

Base branch in both repos: `feature/session-deliverables-2026-11-28T1500`. It holds all recent work; `main` is months behind.

## Problem

The user should be able to point the AI at part of the canvas and say what they want in their own words. Four actions cover what they ask for: answer a question, find gaps, push the thinking forward, and compress. Today an agent can only be started by typing `@expander ...` inside a node or note.

## Terms

- **Target.** The nodes an action works on. Always explicit: `/all`, `@n2`, or the current selection. No target, no run.
- **Action.** One of `ask`, `gaps`, `forward`, `compress`. `writeup` is deferred.
- **Classifier.** A fast model call that guesses the action from the typed text.
- **Action chip.** Shows the chosen action next to the input; the user can change it.
- **Hover bar.** The AI input that opens on a selection.
- **Context bar.** The existing `CanvasContextBar` for notes. It can now also start runs.
- **AI display popover.** One footer popover holding every display toggle and batch size, saved in `localStorage`.

## Actions

| Action | Slash | Mention | Agent | Run lock | Stage |
|---|---|---|---|---|---|
| Ask | `/ask` | `@agent` | General (role `general`, new) | no | 1 |
| Find gaps | `/gaps` | `@stress_tester` | Stress-Tester | yes | 2 |
| Take me forward | `/forward` | `@expander` | Expander | yes | 3 |
| Compress | `/compress` | none | Compress (new) | yes | 4 |
| Write up | none | none | none | none | deferred |

Ask is the General agent planned in the backend's context-engineering story (Slice 7). One agent serves both `@agent` and the Ask action.

## Build plan

**Stage 1 builds Ask plus every shared piece**, so the whole input and display experience can be tested with Ask: both inputs, the classifier and chip, mixed-request chaining, the AI display popover, and both Ask displays. Stages 2 to 4 add the other actions on top. Each stage ships on its own.

Until an action is built, the classifier can still pick it. The chip then reads e.g. "Find gaps · coming later" with a one-click "Ask instead". The slash shows the same message.

---

## Shared: inputs

### Hover bar

1. Opens **expanded but unfocused** as soon as a selection exists, including a single clicked node.
2. Sits at the **bottom-center edge of the selection frame** and follows it while the canvas pans or zooms.
3. **Hides while the selection is dragged**, and reappears when the drag ends.
4. Click it or press **Cmd+K** to focus it. **Esc** or a click on empty canvas closes it.
5. It never takes focus by itself, so selecting a node to move or edit it is unaffected. Double-clicking a node to edit still works.
6. Every submit is an AI request. The target is the current selection.
7. Can be switched off in the AI display popover ("Input: hover bar / context bar / both"). Default: both.

### Context bar

Behaves as today, plus:

1. **Text starting with an action slash or a mention starts a run.** Slashes: `/ask`, `/gaps`, `/forward`, `/compress`. Mentions: `@agent` → Ask, `@stress_tester` → Find gaps, `@expander` → Take me forward. Anything else is saved as a note, as today.
2. **Target**, resolved in order: `/all` → every node; `@n2` → that node; otherwise the current selection.
3. No target: the bar shows "Select nodes, or start with /all", and nothing is saved or run.
4. `/all` + no agent → a note linked to every node (today's behaviour). `/all` + an agent → a run on every node, with the text as the query. No note is written.
5. No classifier in the context bar: the slash or mention already names the action.

There is no Select all button and no Cmd+A. `/all` is the way to target everything.

### Classifier and action chip (hover bar only)

1. On submit, a fast classifier (`models.fast()`, no thinking, structured output) returns `{ action, secondary_action | null }`.
2. The chip shows the result, e.g. "Asking · change". Clicking "change" reruns the same text as another action.
3. A leading slash (`/ask`, `/gaps`, `/forward`, `/compress`) sets the action and skips the classifier.

### Mixed requests

When the text asks for two actions, the main one runs first. The second **starts automatically** once the first one's ghosts have finished streaming. While it waits, a chip reads "Next: Take me forward · cancel"; when done, "Take me forward ✓".

---

## Shared: AI display popover

One footer popover, saved in `localStorage`, with:

| Setting | Options | Default | Stage |
|---|---|---|---|
| Input | hover bar / context bar / both | both | 1 |
| Ask display | side panel / ghost on canvas | ghost on canvas | 1 |
| Gap display | canvas / node markers / side bar | canvas | 2 |
| Forward display | canvas / side bar / both / one at a time | canvas | 3 |
| Gaps per batch | number | 4 | 2 |
| Forward per batch | number | 2 | 3 |

A setting appears once its stage ships.

---

## Stage 1: Ask

### Behaviour

1. **No run lock.** The user can send another question while an answer is streaming; several Ask runs can run side by side, also on the same nodes.
2. **Answer shape.** One node. The agent splits the answer into separate nodes only when it has clearly separate parts, up to **20** nodes. No question node.
3. **Multi-node answers** sit inside one ghost frame titled with the user's question. Each node is accepted or rejected on its own (per-node accept already exists).
4. **Edges** go only to the nodes the answer relies on most, picked by the agent; not to every target node.
5. **One question at a time.** No follow-up thread in v1.

### Two displays (toggle in the popover)

- **Ghost on canvas.** The answer lands **closest to the nodes it relies on**, using the normal ghost edge. Accept/reject as other ghosts.
- **Side panel.** The answer streams into a right panel listing this session's answers. Each answer has "Pin as node" per node and "Pin all". Pinning goes through the normal backend accept, placed as in the canvas display.

### Backend (contract first)

1. **Prompt source.** `agentRunRequestSchema.source` gains `{ type: 'prompt', text }` (trimmed, non-empty, length capped). The text is saved on the run (`agent_runs.request_text`, new nullable column; one migration). The worker reads it from the run row, so it is never re-read from the request.
2. **General agent.** `src/agents/general.ts`, registered in `src/agents/registry.ts`. Output is a ghost structure: 1 to 20 nodes, at most one frame (only when there is more than one node), edges from relied-on target nodes to answer nodes.
3. **No lock for `general`.** The run handler skips `canAgentFire` for `general`, and the run-agent Inngest concurrency key is per run for `general` (so Ask runs never queue behind each other).
4. **Scope.** Ask uses the target as the focus with S1 retrieval. The story's `classify()` (picking S1/S2/S3) is out of this stage.
5. **Classifier route.** `POST /api/agent/classify { canvas_id, text }` → `{ action, secondary_action }`. Owner check like the other routes. Nothing is stored.
6. **`@agent` mention** starts a `general` run from a node or note, like `@expander` does today.

### Frontend

1. Hover bar, context-bar slash/mention commands and target resolution, as above.
2. Action chip, "change", "coming later / Ask instead", and the mixed-request chain chip.
3. AI display popover with the Stage 1 settings.
4. Ask ghost placement near the relied-on nodes; multi-node answers in a ghost frame.
5. Ask side panel with Pin as node / Pin all.
6. Run the `canvas-element-check` skill for the new hover bar, panel and ghosts.

---

## Stage 2: Find gaps (Stress-Tester)

1. **One node per gap** holding the gap and the question it raises.
2. Each gap attaches to **every node it is relevant to** (one or more) within the target.
3. **Dot-ended edges** like the AI-frame hub lines (`FrameHubs.tsx`): dotted while a ghost, solid once accepted. Gaps only.
4. **Batches.** One model call produces up to 12 gaps. The first batch (popover setting, default 4) shows at once. The next batch shows when every node of the current batch is decided, or when the user clicks "Show next (n left)", whichever comes first. Order is the model's order (ranking is deferred).
5. **Three displays:** (A) ghosts on the canvas; (B) a gap marker on each relevant node that unfolds the ghost when clicked; (C) a list in the right side bar where clicking an item pans to its nodes and unfolds it.

## Stage 3: Take me forward (Expander)

1. **One node per suggestion** for now, holding the direction and the question that opens it. (Chains of thought are a later discussion.)
2. A suggestion attaches to **any selected node** where it can move the thinking forward, toward the direction typed in the input, or toward the north star when none is typed. Not limited to frontier nodes, never outside the target.
3. Normal ghost edges (no dot ends).
4. **Batches.** Up to 6 per run; batch size from the popover (default 2); same reveal rule as gaps.
5. Each suggestion carries an **impact** rank and a one-line **why** written to help the user decide whether and when to take it.
6. **Four displays:** canvas only; side bar sorted by impact; both, where clicking a side bar item pans to its ghost; one at a time, showing one suggestion with "next ›".
7. When both gap and forward lists use the side bar, they share **one right side bar** with a Gaps and a Forward section.

## Stage 4: Compress (new agent)

1. The model decides how many nodes preserve the essence of the thinking, its direction and what it implies. The user does not give a number.
2. Output is a **ghost frame of ghost nodes**, placed **beside the selection**, on the side with most free space. The originals are never changed or deleted.
3. Edges among the compressed nodes are decided by the model. No link back to the originals.

---

## Run locks (stages 2 to 4)

The usual `canAgentFire` lock applies. It releases once every **shown** ghost of the run is decided, so unopened batches never block. Running the same action again on the same target replaces any unshown batches.

## Deferred

- Ranking gaps by severity and suggestions by impact for batch order.
- Chains of thought (multi-node forward suggestions).
- `classify()` scope selection for Ask.
- Follow-up threads for Ask.
- Write up.

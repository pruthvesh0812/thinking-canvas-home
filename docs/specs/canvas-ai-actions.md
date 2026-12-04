# Spec: AI actions on selected nodes

Repos that own the code: `thinking-canvas-be` (classifier, agents, run contract) and `thinking-canvas-frontend` (hover bar, context-bar triggers, chips, displays, settings). Change the backend contract first, then sync the frontend types.

Base branch in both repos: `feature/session-deliverables-2026-11-28T1500` (the newest stacked work; `main` is far behind).

## Problem

The user should be able to point the AI at part of the canvas and say what they want in their own words. Four actions cover what they ask for: answer a question, find gaps, push the thinking forward, and compress.

## Terms

- **Target.** The nodes an action works on. There is always one: an action never runs without a target.
- **Action.** One of `ask`, `gaps`, `forward`, `compress`. `writeup` comes later.
- **Classifier.** A fast model call that guesses the action from the typed text.
- **Action chip.** Shows the guessed action. The user can change it.
- **Batch.** The part of a run's results shown at one time.

## Actions

| Action | Slash | Mention | Agent | Run lock |
|---|---|---|---|---|
| Ask | `/ask` | `@agent` | General (role `general`) | no |
| Find gaps | `/gaps` | `@stress_tester` | Stress-Tester | yes |
| Take me forward | `/forward` | `@expander` | Expander | yes |
| Compress | `/compress` | none | Compress (new) | yes |
| Write up | `/writeup` | none | later | deferred |

Ask is the planned General agent, not a second agent.

## Inputs

Both inputs are kept so they can be compared. One may be dropped later.

### Hover bar

1. Opens expanded but unfocused as soon as nodes are selected, a single click included.
2. Sits at the bottom-center edge of the selection frame and follows pan and zoom.
3. Hides while the selection is dragged and comes back when the drag ends.
4. Click it or press Cmd+K to type. Esc or a click on empty canvas closes it.
5. Every submit is an AI request. The classifier picks the action and shows it as the action chip, which the user can change. A slash prefix skips the classifier.

### Context bar

1. Works as today. Text is saved as a note unless it starts with an action slash or an agent mention.
2. A slash or mention starts a run with that action. No classifier runs here.
3. Target, in order: `/all` → every node; `@n2` → that node; otherwise the current selection. No target → the bar says "Select nodes, or start with /all", and nothing is saved or run.
4. `/all` with no agent called writes a note, as today. `/all` with an agent called starts a run on every node, with the text as the query.

### Both inputs

- The typed text is stored on the run record (new source type `prompt`). Nothing is added to the canvas for it.
- **Mixed requests.** If the text asks for two actions, the main one runs first. The second starts on its own when the first has finished streaming. A chip shows "Next: <action> · cancel" while it waits.

## Ask

- No run lock: the user can ask again while an answer streams, and asks run side by side.
- The answer is one node, or up to 20 nodes when it has distinct parts. A multi-node answer sits in one frame titled with the question. Each node is accepted on its own.
- Each answer node has edges only to the nodes it relies on, and lands closest to them.
- Two displays, switched in settings:
  - **Side panel** listing this session's answers, with "Pin as node" per node and "Pin all". Pinning goes through the normal backend accept.
  - **Ghost nodes** on the canvas, accepted or rejected like other ghosts.

## Find gaps

- Each gap is one node holding both the gap and its question.
- It attaches to every node it is relevant to, with dot-ended edges (like AI frame hubs): dotted while a ghost, solid once accepted.
- Up to 12 per run, shown in batches of 4 (configurable).
- Three displays, switched in settings: (A) on the canvas; (B) a marker on each relevant node that unfolds the gap; (C) the right side bar, where clicking a gap pans to it.

## Take me forward

- One node per suggestion. Chains of nodes are discussed later.
- It attaches to the selected nodes where it moves the thinking toward the direction the user typed, or else toward the north star. Normal ghost edges.
- Up to 6 per run, shown in batches of 2 (configurable).
- Each suggestion carries an impact rank and a "why" written to help the user decide.
- Four displays, switched in settings: (1) canvas only; (2) side bar sorted by impact; (3) both, where clicking the side bar pans to the ghost; (4) one at a time on the canvas, with "next".

## Compress

- The LLM picks how many nodes keep the essence, direction and implications. The user does not name a number.
- The result is a ghost frame of ghost nodes beside the selection, never covering it. The LLM decides the edges among them. There are no links back to the originals, and the originals are never changed.

## Batches and run locks

- A run produces all its results at once. The first batch shows straight away. The next batch shows when every node in the current one is decided, or when the user clicks "Show next (n left)".
- A run lock releases once every shown ghost is decided. Running the same action on the same nodes again replaces batches that were never shown.

## Settings

One "AI display" popover in the footer, saved in `localStorage`:

- input: context bar, hover bar, or both
- Ask display: side panel or ghost nodes
- gap display: A, B or C
- forward display: 1 to 4
- gaps per batch (default 4), forward per batch (default 2)

When the gap and forward side bars are both on, they share one right side bar with a Gaps section and a Forward section.

## Deferred

- Ranking gaps by severity and forward suggestions by impact before batching. Until then, results keep the LLM's order.
- Chains of nodes for one forward suggestion.
- Write up.

## Build order

1. **Ask, plus every shared part**: both inputs, the classifier and chip, mixed requests, the prompt source type, the settings popover and the side panel. Other actions show "not built yet" when picked.
2. Find gaps
3. Take me forward
4. Compress
5. Write up (deferred)

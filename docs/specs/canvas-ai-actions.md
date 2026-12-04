# Spec: AI actions from a free-text input

Repos that own the code: `thinking-canvas-be` (classifier, Ask and Compress agents, routing to Stress-Tester and Expander, contract) and `thinking-canvas-frontend` (input bar and pill, chips, answer display, ghost placement). Change the backend contract first, then sync the frontend types.

## Problem

The user should be able to point the AI at part of the canvas and say what they want in their own words, instead of picking from fixed buttons. Four actions cover what they ask for: answer a question, find gaps, push the thinking forward, and compress.

## Terms

- **Target.** What the action works on: the current selection, or the whole canvas when nothing is selected.
- **Action.** One of `ask`, `gaps`, `forward`, `compress`. `writeup` comes later.
- **Classifier.** A fast model call that guesses the action from the typed text.
- **Action chip.** Shows the guessed action next to the input. The user can click it to change the action before running.

## Actions

| Action | Slash | Agent | Output | Run lock |
|---|---|---|---|---|
| Ask | `/ask` | Ask (new) | one answer node per run | no |
| Find gaps | `/gaps` | Stress-Tester | up to 3 context + question pairs, each attached to the node it is about | yes |
| Take me forward | `/forward` | Expander | up to 3 context + question pairs, each attached to a frontier node | yes |
| Compress | `/compress` | Compress (new) | ghost nodes in a new frame | yes |
| Write up | `/writeup` | later | artifact or markdown export | deferred |

## Input

1. **Free text.** The user types what they want. No action buttons.
2. **Target label.** The input shows its target: "N selected" or "Whole canvas" when nothing is selected.
3. **Classifier.** On submit, the classifier picks the action. The result shows as the action chip, which the user can change.
4. **Slash prefixes.** `/ask`, `/gaps`, `/forward`, `/compress` set the action and skip the classifier.
5. **Mixed requests.** If the text asks for two actions, run only the main one and offer the second as a one-click chip.

## Two UI variants

Both are built and tested against each other.

- **Context bar.** A fixed bar.
- **Floating pill.** Appears above the selection and follows pan and zoom. Opens with Cmd+K. Closes on Esc or a click on empty canvas.

A toggle in the footer switches between them. The choice persists in `localStorage`.

## Ask

- The answer is one node. No question node is created.
- It gets edges only to the 1 to 3 most relevant nodes in the target, chosen by the agent.
- No run lock: the user can ask again while an answer is streaming.
- Two answer displays are built and tested against each other:
  - **Side panel** with a "Pin as node" button.
  - **Ghost node** on the canvas, accepted or dismissed like other ghosts.

## Find gaps and Take me forward

- Each result is a context + question pair, as the agents produce today.
- Each pair attaches to a specific node: a gap to the node it is about, a forward suggestion to a frontier node.
- At most 3 pairs per run.

## Compress

- Output size is about 1/3 of the target's node count, unless the user's text names a number.
- Results are ghost nodes inside a separate frame. Original nodes are never deleted or changed.

## Build order

Each stage ships on its own.

1. Ask
2. Find gaps
3. Take me forward
4. Compress
5. Write up (deferred)

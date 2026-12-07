# Spec: write-ups (AI actions stage 5)

Repos that own the code: `thinking-canvas-be` (tables, Writer agent, write-up runs, classifier) and `thinking-canvas-frontend` (inputs, Write-ups side bar, editor, exports). Change the backend contract first, then sync the frontend types.

Tracking: stage 5 ("Write up") of pruthvesh0812/thinking-canvas-home#3. The AI actions spec (`docs/specs/canvas-ai-actions.md`) reserved `/writeup` and deferred it. This spec fills that stage.

Base branch in both repos: the AI actions (Ask) branch, `feature/ai-actions-ask-2026-12-05T1129`, or `main` once it has merged. Write-ups reuse its inputs, classifier, action chip and side-panel pattern.

## Problem

The user thinks with the AI on the canvas, and the result stays on the canvas. There is no way to take it away as a document: a summary, a decision record, a plan or a brief to share or act on. The user wants to point at part of the canvas, say what document they want, read it in a side bar as formatted text, change it, and export it as Markdown, PDF or Word.

## Terms

- **Write-up.** A document the AI writes from a target on the canvas, following the user's brief. It is stored as Markdown. The user may call it an artifact. The UI says "Write-up".
- **Brief.** What the user typed: what the write-up should be about and what kind of document it is ("a one-page summary of the pricing decision for my cofounder"). It is the run's `prompt` text.
- **Version.** One saved text of a write-up. A write-up has one or more versions. Versions are never changed after they are saved.
- **Writer.** The new agent that writes and revises write-ups.

## Inputs

Write-up is a fifth action on the same inputs as Ask. Nothing new is added to the hover bar or the context bar.

| Action | Slash | Mention | Agent | Run lock |
|---|---|---|---|---|
| Write up | `/writeup` | none | Writer (new) | no |

- **Hover bar.** The classifier can now return `writeup`. The chip reads "Writing up · change". `/writeup` at the start skips the classifier.
- **Context bar.** `/writeup` starts a write-up run. The target rules are the same as for the other actions: `/all` → every node; `@n2` → that node; otherwise the current selection. No target → "Select nodes, or start with /all".
- **Mixed requests.** These work as they do today. For example, "find the gaps, then write it up" runs gaps first and the write-up second.
- **Brief.** The brief may be empty after the slash (`/writeup` alone). The Writer then writes a neutral summary of the target.

### Classifier

Add `writeup` to `AI_ACTIONS`. The prompt must tell `writeup` and `compress` apart:

- `writeup`: a document to read, keep or share outside the canvas. Examples: "write this up", "make a doc", "draft a PRD", "turn this into a report", "summarise this into something I can send".
- `compress`: fewer nodes on the canvas. Examples: "boil this down", "condense these".
- A bare "summarise this" stays `compress`. It becomes `writeup` only when the text names a document, a reader or an export.

## What the Writer sees

The brief decides what the write-up says. The context decides what it may draw on.

| Input | Included |
|---|---|
| Target nodes | Every target node, human and AI, at full text, with all of its notes. They are never cut to a title. |
| Frames | A selected frame brings in all of its nodes as targets. A target node inside a frame brings in the frame title and the frame's other nodes as context. |
| Edges | Edges between target nodes, with labels. Edges from a target node to a node outside the target, where the outside node is shown at title tier. |
| Canvas notes | `canvas_intent`: the title, the north star and the canvas-wide notes. |
| Negative constraints | Included as hard rules, as for the other agents. |
| `/all` | Every live node is a target. |

- Set-aside nodes are left out unless they are selected directly.
- **Budget.** If the targets at full text do not fit the Writer's context budget, the run is refused before it starts: "This is too much for one write-up. Select part of the canvas." There is no silent cutting.
- **Sources.** The write-up stores the ids of the nodes it was built from (`source_node_ids`). The text does not cite `n4`-style labels, because they mean nothing in an exported file.

## The Writer agent

- New agent, role `writer`, on the main model rather than the fast one. The system prompt is a constant, as for every agent.
- **Output.** Plain Markdown streamed as text, not a ghost structure. It must start with one `# Title` line.
- **Allowed Markdown.** Headings `#` to `###`, paragraphs, bold, italic, inline code, code blocks, bullet and numbered lists, block quotes, tables, links and horizontal rules. No raw HTML and no images. The editor and the exports support exactly this set.
- **Faithfulness.** It writes from the canvas. It never states a decision, number or conclusion the canvas does not hold. When the brief asks for something the canvas does not cover, it says so in the text ("Not yet decided on the canvas: …") instead of inventing it. General knowledge is used only where the brief asks for it.
- **Length.** It follows the brief. The hard cap is `MAX_WRITEUP_CHARS` (proposed: 40,000). Past it, the backend stops the stream and saves the text with a "cut short" flag.

## Runs

### Writing a new write-up

1. The run request carries `action: writeup` (or the Writer agent), the target ids and `source: { type: 'prompt', text }`.
2. The backend creates the `writeups` row at run start, so the side bar can show it at once with the status "Writing…".
3. Markdown streams to the frontend as text chunks over the existing run stream. This is a new event kind next to the ghost-structure events. The backend contract names it.
4. When the stream ends, the backend saves version 1 (`made_by: ai`, `instruction` = the brief) and sets the title from the `# Title` line. If there is no such line, the title is the brief, cut to 80 characters.
5. **Failure mid-stream.** The partial text stays in the side bar, marked "Failed: <reason> · Retry". It is not saved as a version. Retry reruns the same request.

### Revising a write-up

1. Under the write-up, a box takes an instruction ("shorter", "add a risks section", "rewrite it for an investor").
2. The run request carries `source: { type: 'writeup', writeup_id, text }`.
3. The Writer gets the current version's full text, the instruction, and the context rebuilt from `source_node_ids` as they read now. Deleted nodes are dropped. It returns the whole new document, not a diff.
4. The result is saved as the next version (`made_by: ai`, `instruction` = the text).

### Locks

- There is no run lock. Several write-ups can stream side by side, and the user can keep working on the canvas.
- Per write-up: while a revision streams, that write-up's Revise box and Edit button are disabled. Other write-ups are unaffected.

## Write-ups side bar

A right side bar titled **Write-ups**, with its own tab on the right edge next to the Answers tab. Only one right panel is open at a time: opening one closes the other.

### List view

- Every write-up on this canvas, newest first: the title, the date, the session it was made in and the number of versions.
- A new write-up run opens the side bar on that write-up.
- Delete is in a row menu, with a confirm. It is a soft delete (`deleted_at`).

### Document view

- **Header:** a back arrow to the list, the title, the version picker ("v3 of 3 ▾"), Edit, Export ▾ and a menu (Delete).
- **Body:** the Markdown rendered as rich text. Text streams in live while it is written.
- **"Built from 7 nodes":** hovering it highlights those nodes on the canvas. Clicking it pans to them.
- **Revise box** under the body.
- **Width:** opens at 480px. "Expand" widens it to about 60% of the window for reading. It never covers the hover bar.

### Versions

- The picker lists each version with who made it (AI or You), the instruction and the time.
- Picking an old version shows it read-only, with **Restore**. Restore saves a copy of it as the newest version.
- Export always uses the version on screen.

### Direct editing

- **Edit** turns the body into a rich-text editor (Tiptap) that reads and writes Markdown, limited to the allowed set.
- **Save** writes a new version (`made_by: user`, `instruction` null). **Cancel** discards the changes. Leaving with unsaved changes asks first.
- Edits never change an old version. A Revise after an edit works on the edited version.

## Export

All export happens in the browser, from the version on screen. The file name is the title as a slug plus the date, for example `pricing-decision-2026-12-07`.

| Export | How |
|---|---|
| Copy Markdown | Copies the Markdown to the clipboard. |
| Download .md | Saves the Markdown as a file. |
| PDF | Opens a print view with only the rendered write-up and a clean print stylesheet, then the browser's print dialog ("Save as PDF"). |
| Word (.docx) | Built with the `docx` package from the parsed Markdown: headings, lists, bold, italic, code, quotes, tables and links. The package is loaded only on first use. |

## Rendering safety

- The view uses `react-markdown` with `remark-gfm` and no raw HTML. The `.docx` export parses the same Markdown tree, so what you see is what you export.
- Links allow `http`, `https` and `mailto` only. They open in a new tab with `rel="noopener noreferrer"`.

## Session report and carry-forward

- The session report gains a **Write-ups** section: the write-ups created or revised in that session. Each one opens in the side bar.
- Carry-forward on Start lists the last session's write-ups, with a link to each.

## Data model

### `writeups` (new)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | |
| `canvas_id` | uuid | RLS by canvas ownership, like the other canvas tables |
| `session_id` | uuid, nullable | the session it was first made in |
| `title` | text | from the `# Title` line; updated with each new version |
| `scope` | `selection \| all` | |
| `source_node_ids` | uuid[] | the targets, after frames are expanded |
| `status` | `writing \| ready \| failed` | `ready` once version 1 is saved |
| `created_at`, `updated_at` | timestamptz | |
| `deleted_at` | timestamptz, nullable | soft delete |

### `writeup_versions` (new)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | |
| `writeup_id` | uuid | |
| `version` | int | 1, 2, 3… unique per write-up |
| `content_md` | text | at most `MAX_WRITEUP_CHARS` |
| `made_by` | `ai \| user` | |
| `instruction` | text, nullable | the brief for v1, the revise text for an AI revision, null for an edit or a restore |
| `run_id` | uuid, nullable | the agent run for AI versions |
| `cut_short` | boolean | the stream hit the cap |
| `created_at` | timestamptz | |

- The backend writes AI versions. The frontend writes user versions (edits and restores) straight to Supabase, as it does for nodes. Versions are insert-only.
- A write-up's title follows its newest version. A user edit that changes the `# Title` line changes the title.

## Out of scope

- Pinning a write-up to the canvas as a node or a document card.
- Sharing a write-up by link.
- Images, diagrams or charts inside a write-up.
- Templates ("PRD", "decision record") as named presets. The brief covers this for now.
- Writing from a whole session rather than a target.

## Build plan

One ticket per sub-session, built in this order. Backend first.

**thinking-canvas-be**

1. `writeups` and `writeup_versions` tables, RLS, types, and contract sections in `FRONTEND-CONTRACT.md`.
2. Writer agent, `writeup` in the run request and the classifier, target assembly (frames, notes, canvas notes, `/all`, budget refusal), the streamed Markdown event, and saving version 1.
3. Revise run (`source.type: 'writeup'`) that saves the next version.

**thinking-canvas-frontend**

4. Sync the types. `/writeup` in the context bar, the `writeup` chip in the hover bar, and starting the run.
5. Write-ups side bar: the list view, and the document view with streaming rendered Markdown, "Built from N nodes", Expand, and loading from Supabase on reload.
6. Export: copy, `.md`, PDF print view, `.docx`.
7. Revise box, the version picker, Restore.
8. Direct editing with Tiptap, saving user versions.
9. The Write-ups section in the session report, and the carry-forward links.

## Open questions

- `/all` on a big canvas is refused when it is over budget. Should it fall back to the most recent session's nodes instead?
- Should `@writer` be a mention, like `@agent`?
- Is 40,000 characters the right cap?

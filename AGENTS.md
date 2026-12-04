# thinking-canvas-home

Home Repo for ThinkingCanvas. Start agent sessions here. It holds the skills
and standards shared across the repos below, and points at each one. Code
stays in its own repo.

## Working across repos

- Before touching a repo, read its `CLAUDE.md`. It does not load automatically
  from here.
- To get a repo's own skills (for example the backend's `update-ai-context`),
  add it to the session with `/add-dir <path>`, or start with
  `claude --add-dir ../thinking-canvas-be --add-dir ../thinking-canvas-frontend`.
  The file access granted in `.claude/settings.json` does not load skills.
- Coding standards: `CODING_STANDARDS.md` here holds the rules both canvas
  repos share. Each repo's own `CODING_STANDARDS.md` holds its stack-specific
  rules. Read both before writing or reviewing code in a repo.
- The API contract spans both canvas repos. The backend's
  `.ai/context/FRONTEND-CONTRACT.md` and `types/index.ts` are the authority.
  The frontend's `.ai/context/API-CONTRACT.md` and `types/index.ts` mirror
  them. Change the backend first, then sync the frontend with its
  `.ai/skills/sync-contract-types.md`.
- Plan features that span repos here. Branch, commit and open pull requests in
  the repo that owns the code.
- For parallel work, create one git worktree per feature inside that repo.
- File each issue in the tracker of the repo it belongs to.

## Other agents

This file is the single source of instructions. `CLAUDE.md` only imports it,
so add new rules here. Shared skills are found in `.agents/skills/`; the
home-grown ones there are symlinks to their real folders in `.claude/skills/`.
When you add a skill to `.claude/skills/`, link it:
`ln -s ../../.claude/skills/<name> .agents/skills/<name>`.

Claude Code gets access to the other repos from `.claude/settings.json`. Other
agents need it granted: start Codex with
`codex --add-dir ../thinking-canvas-be --add-dir ../thinking-canvas-frontend --add-dir ../thinking-loop`,
or add those folders to the Antigravity workspace. The hooks in
`.claude/settings.json` run only in Claude Code, so other agents must run the
`branch-tracker` skill themselves after branch work.

## Shared skills

- `code-alignment`: after a commit that changes logic, update the feature's
  alignment doc and run a short comprehension check.
- `stepping-stones`: walk a flow's real code one function at a time.
- `canvas-element-check`: after adding or changing a canvas element, test in
  the browser that it is created, dragged, selected, typed on, deleted and
  survives a reload.
- `branch-tracker`: keep the Branch tracker Google Sheet in step with every
  branch in the three repos. Hooks queue branch events; the skill syncs them.

## Other Repos

- thinking-canvas-be (ThinkingCanvas API: Hono backend that runs the AI agent
  pipeline and streams ghost structures): ~/Desktop/thinking-canvas-be. Clone
  from https://github.com/pruthvesh0812/thinking-canvas-be.git if missing.
  Read its CLAUDE.md first.
- thinking-canvas-frontend (ThinkingCanvas Web: Next.js canvas UI on React Flow
  and Zustand): ~/Desktop/thinking-canvas-frontend. Clone from
  https://github.com/pruthvesh0812/thinking-canvas-frontend.git if missing.
  Read its CLAUDE.md first.
- thinking-loop (personal build, think, learn notes log; not a codebase):
  ~/Desktop/thinking-loop. Clone from
  https://github.com/pruthvesh0812/thinking-loop.git if missing. Read its
  CLAUDE.md first: commit straight to main, never branch.

## Agent skills

### Issue tracker

Code issues live in the owning repo's GitHub Issues (backend, frontend, thinking-loop); this home repo's GitHub Issues hold cross-repo tracking issues that reference them. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-label vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

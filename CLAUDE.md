# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A fork of [cursor/plugins](https://github.com/cursor/plugins), used as our team's plugin marketplace and customization base. Each top-level directory is a standalone agent plugin with its own `.cursor-plugin/plugin.json` manifest (see the plugin table in README.md). The plugin we actively modify is `pstack/` (the largest; GitLab forge support lives on the `feat/gitlab-forge-support` branch).

## Branch model (do not violate)

- Upstream (`cursor/plugins`) and this fork's **`main`** are upstream-mirror branches. **Never commit to `main`** — keeping it clean is what makes upstream sync conflict-free.
- **`master`** is our integration/working branch. Cut feature branches from `master`; PRs target `master`.
- Sync flow: periodically sync `main` from upstream (GitHub "Sync fork", or fetch upstream), then `git checkout master && git merge main`.
- `feat/gitlab-forge-support` holds the GitLab forge adaptation for pstack (4 commits, pushed); merge it into `master` after review. It was cut from an earlier `main` — expect a trivial merge if `main` has moved.

## Commands

```bash
node scripts/validate-plugins.mjs            # Ajv-validate every plugin manifest (run after manifest edits)
node scripts/check-pstack-docs.mjs           # pstack README/guide vs tree: links, counts, model names; exits 1 on drift
node scripts/generate-pstack-harness-trees.mjs  # REGENERATE harness/pstack after ANY change under pstack/
node --test pstack/skills/poteto-mode/scripts/gitlab-watch-mr/*.test.mjs   # GitLab watcher tests (node, zero deps)
cd pstack/skills/poteto-mode/scripts && bun test                          # GitHub watch-pr tests (requires bun)
```

## The harness copy trap

`.claude-plugin/marketplace.json` serves the Claude Code install of pstack from `./harness/pstack/claude-code` — a **generated copy**, not the source. Editing `pstack/` alone changes nothing for installed plugins: always run `node scripts/generate-pstack-harness-trees.mjs` afterwards and commit the regenerated tree (upstream CI fails while it is stale).

## Repo conventions

- Dual marketplace manifests at root: `.claude-plugin/marketplace.json` (Claude Code) and `.cursor-plugin/marketplace.json` (Cursor). A new plugin needs an entry in both, its own directory with `.cursor-plugin/plugin.json`, and must pass `scripts/check-new-plugin-pr.mjs`.
- `check-pstack-docs.mjs` enforces that pstack's README/guide claims match the actual tree (skill counts, playbook lists, relative links, model names). Adding a playbook or skill to pstack means updating those docs in the same change.

## GitLab forge support (fork addition, see pstack/README.md → "GitLab (this fork)")

- Runtime: `pstack/skills/poteto-mode/scripts/gitlab-watch-mr/` (REST v4 via curl, token by stdin header, never argv) + tri-forge resolution in the five delivery playbooks (gh / origin / GitLab).
- Env: `GITLAB_HOST`, `GITLAB_TOKEN` (PAT; `read_api` for status-only, `api` to comment/merge). Self-signed TLS: `--insecure` / `--cacert` for curl, `NODE_EXTRA_CA_CERTS=~/certs/gitlab-ca.pem` for the MCP server (re-extract when the server cert renews).
- **Token hygiene**: tokens live only in shell env (`~/.bashrc`) or chmod-600 files. `.mcp.json` uses the `${GITLAB_TOKEN}` placeholder and stays committable. Never put a token in CLAUDE.md, any `.md`, or a committed file.
- MCP channel (ad-hoc ops only): `mcp-gitlab` from `@zereight/mcp-gitlab` (stdio; the archived `@modelcontextprotocol/server-gitlab` returned empty tool schemas and was dropped). The watcher and delivery actions always stay on the CLI.

## Upstream sync caution

The fork-local pstack edits are deliberately additive (GitLab is a third resolution branch; GitHub/Origin wording untouched) to keep upstream merges small. When `main` moves and conflicts appear in the five delivery playbooks, resolve by keeping both sides — never drop the GitLab branches while folding upstream changes.

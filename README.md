# tool-loop-codex

Portable bundle of local Codex loop-runner tooling, thesis/document automation scripts, and reusable skills so the setup can be moved to another machine.

## Contents

- `docs/codex-loop-runner/`
  - reusable loop-runner package
  - prompt compiler
  - schema and tests
- `scripts/`
  - DOCX/PDF helper scripts used for thesis polishing and review workflows
- `skills/`
  - local Codex skills copied from the current machine for reuse elsewhere

## Suggested setup on another machine

1. Clone this repo.
2. Copy `skills/` into your Codex home skills directory if needed.
3. Run loop-runner from `docs/codex-loop-runner/scripts/loop_runner.py`.
4. Run helper scripts from `scripts/` as needed.

## Notes

- This repo intentionally excludes generated thesis artifacts, backups, temp files, and large local outputs.
- The current branch is intended to be pushed to `git@github.com:kietng04/tool-loop-codex.git`.

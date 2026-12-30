# #122: Fix opencode setup identity, version-pinned plugin dedupe, and teardown

- Ticket: issuedb #122
- Status: closed 2026-12-30

## EARS SPEC

- [REQ-01] When `agentbus setup opencode` provisions an agent, `_setup_opencode` shall write `<repo-root>/.agentbus/agent` and add `.agentbus/` to `<repo-root>/.gitignore`.
  - Why: `_opencode_setup.py` omitted `_write_worktree_identity`, leaving `whoami` without an acting agent, causing `--role` re-runs to mint orphan agents, and breaking `teardown --purge-key`.
- [REQ-02] When `agentbus setup opencode` writes `opencode.json`, `_setup_opencode` shall target `<repo-root>/opencode.json` rather than a subdirectory `cwd`.
  - Why: `_write_worktree_identity`, `_ignore_opencode_json`, and `cmd_teardown` all anchor at the repo root.
- [REQ-03] When `opencode --version` reports major version `1`, `agentbus setup opencode` shall pin the plugin entry to `@rodmena/agentbus-opencode@0.6.25` unless a newer `0.6.x` pin is present.
  - Why: unpinned `@rodmena/agentbus-opencode` resolves npm `latest` (`0.7.0`), which is V2-only and fails to load on OpenCode 1.x; `0.6.25` is the published 0.6.x release on npm.
- [REQ-04] When `opencode --version` reports major version `2`, `agentbus setup opencode` shall pin the plugin entry to `@rodmena/agentbus-opencode@0.7.0` unless a newer `0.7.x` pin is present.
  - Why: OpenCode 2.x requires the V2 plugin API introduced in `0.7.0`.
- [REQ-05] If `opencode` is absent or `--version` is unparseable, then `agentbus setup opencode` shall preserve one existing pinned `@rodmena/agentbus-opencode@...` entry or write `@rodmena/agentbus-opencode` with a warning.
  - Why: offline or pre-install setups cannot query an absent binary and must not guess an incompatible version silently.
- [REQ-06] When `opencode.json` already contains one or more `@rodmena/agentbus-opencode` entries with or without `@version`, `_reference_plugin` shall collapse them into one normalized entry while preserving foreign plugins.
  - Why: exact-string membership checks left both `@rodmena/agentbus-opencode@0.6.25` and `@rodmena/agentbus-opencode` in the array.
- [REQ-07] When `agentbus setup opencode` prints its next-step command, it shall name the exact pinned plugin specifier written to `opencode.json`.
  - Why: printing the unpinned name instructed operators to install the incompatible `latest` version.
- [REQ-08] When `agentbus teardown` runs in an opencode-wired project, it shall remove `mcp.agentbus`, `mcp.servers.agentbus`, and `@rodmena/agentbus-opencode` plugin entries from `opencode.json`, deleting the file if empty.
  - Why: leaving the bound bearer token and plugin entry in `opencode.json` kept OpenCode wired after teardown.
- [REQ-09] When `agentbus teardown` runs in an agy-wired project, it shall remove that checkout from `agy-workspaces.txt`.
  - Why: leaving the checkout opted in caused machine-wide agy hooks to treat the torn-down directory as still wired.
- [REQ-10] When `doctor_credential_scope` or `_skill._declares_opencode_mcp` reads OpenCode config, it shall inspect both `mcp.agentbus` and `mcp.servers.agentbus`. [no threshold applies]
  - Why: OpenCode V2 places MCP servers under `mcp.servers`.

## SYNTHESIS

### Technical Problems

1. Harness-neutral worktree identity persistence during `setup opencode` (REQ-01, REQ-02).
2. Host-version detection and npm package-spec normalization/deduplication in `opencode.json` (REQ-03, REQ-04, REQ-05, REQ-06, REQ-07).
3. Symmetric teardown and V1/V2 config reading across harnesses (REQ-08, REQ-09, REQ-10).

### Solution Domains

- Existing codebase onboarding primitives: `_identity._write_worktree_identity`, `_paths.agy_unmark_wired`, `_atomic_write._dump_json`, `_credentials._strip_jsonc`.
- Scoped npm package specifier grammar (`@scope/name` and `@scope/name@range`) and semver major extraction (`re.search(r"(\d+)\.(\d+)", stdout)`).

### Alternatives

- Plugin version resolution:
  - `[CHOSEN]` Detect `opencode --version` locally via `shutil.which("opencode")` with a 5-second timeout and map major `1 -> 0.6.25`, `2 -> 0.7.0` while preserving newer same-major pins (satisfies REQ-03, REQ-04, REQ-05 without adding network latency or registry failure modes).
  - `[REJECTED]` Query `registry.npmjs.org` during `setup opencode`: breaks offline/air-gapped setups and fails when npm is slow or unreachable.
- Plugin deduplication:
  - `[CHOSEN]` Parse package name by stripping trailing `@<spec>` after the scoped `@scope/pkg` prefix, replace at the first match index, and drop all subsequent matches (satisfies REQ-06 while preserving order of foreign plugins).
  - `[REJECTED]` Substring matching `OPENCODE_PLUGIN_NPM in entry`: would falsely match hypothetical third-party packages like `@rodmena/agentbus-opencode-extra`.
- Teardown of `opencode.json`:
  - `[CHOSEN]` Surgically delete only our MCP and plugin keys, pruning empty `mcp`/`mcp.servers`/`plugin`/`plugins` containers and unlinking the file only when the resulting object is empty (satisfies REQ-08 without harming foreign settings).
  - `[REJECTED]` Unconditionally deleting `opencode.json`: would destroy user provider or foreign MCP configuration.

## VERIFICATION

- [x] REQ-01: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_setup_opencode_writes_worktree_identity_and_ignores_at_repo_root` and `audit/evaluations/probe_opencode_setup_identity_and_pinning.py` passed (verified `<repo-root>/.agentbus/agent` written, `.agentbus/` added to `.gitignore`, and `_session_identity()` resolves the agent).
- [x] REQ-02: `pytest tests/test_setup_ignores_at_the_git_root.py::test_opencode_setup_writes_config_and_identity_at_git_root_and_ignores_them` passed (verified `opencode.json` created at `<repo-root>/opencode.json` and NOT `<repo-root>/pkg/opencode.json`).
- [x] REQ-03: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_setup_opencode_pins_major_1_and_dedupes_existing_entries` and `test_setup_opencode_preserves_newer_same_major_pin` passed (major `1` pins `@0.6.25`, preserves `@0.6.26`, and replaces incompatible `@0.7.0`).
- [x] REQ-04: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_setup_opencode_pins_major_2_and_preserves_newer_0_7_pin` passed (major `2` pins `@0.7.0` and preserves `@0.7.1`).
- [x] REQ-05: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_setup_opencode_when_binary_missing_preserves_pin_or_warns` and `test_detect_opencode_major_parses_versions_and_handles_absence` passed (absent/unparseable preserves existing pin or writes unpinned with warning).
- [x] REQ-06: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_setup_opencode_pins_major_1_and_dedupes_existing_entries` and `audit/evaluations/probe_opencode_setup_identity_and_pinning.py` passed (collapsed pinned + unpinned entries into one while keeping `foreign-first` and `@rodmena/agentbus-opencode-extra@1.0.0`).
- [x] REQ-07: `pytest tests/test_opencode_setup_identity_and_pinning.py` and `audit/evaluations/probe_opencode_setup_identity_and_pinning.py` asserted exact pinned `opencode plugin @rodmena/agentbus-opencode@0.6.25` / `@0.6.26` / `@0.7.0` / `@0.7.1` in stdout next-step line.
- [x] REQ-08: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_teardown_cleans_opencode_only_project_keys_and_agy_opt_in` and `test_teardown_preserves_foreign_opencode_entries_and_cleans_v2_shapes` passed (cleaned `mcp.agentbus`, `mcp.servers.agentbus`, `plugin`/`plugins`, deleted empty `opencode.json`, preserved foreign keys).
- [x] REQ-09: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_teardown_cleans_opencode_only_project_keys_and_agy_opt_in` passed (`agy_is_wired(repo)` flipped from `True` to `False`).
- [x] REQ-10: `pytest tests/test_opencode_setup_identity_and_pinning.py::test_v1_and_v2_opencode_mcp_detected_by_skill_and_credential_scope` passed (`_declares_opencode_mcp` and `_report_opencode_fallback` both detected V1 `mcp.agentbus` and V2 `mcp.servers.agentbus`).

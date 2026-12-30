# #124: Comprehensive client audit fixes for signing, keys, agy, isolation, forward, and async parity

- Ticket: issuedb #124
- Status: closed 2026-12-30

## EARS SPEC

- [REQ-01] When `_sign_if_possible` or `sign_fields` reads `to`, `cc`, or `subject` from `resolved`, it shall use the resolver value whenever it is not `None`, including empty `[]`.
  - Why: `over.get("cc") or payload.get("cc")` treated server-deduplicated `"cc": []` as falsy and signed the duplicate `cc` recipient, invalidating `reply --all -c <recipient-in-to>` signatures (#603, #604, #613).
- [REQ-02] When `agentbus keys list`, `rotate`, or `revoke` checks local sealing keys, it shall resolve the acting agent's own key and superseded key files.
  - Why: when `$AGENTBUS_AGENT` was unset or differed from `--agent`, `keys list` omitted `<- THIS MACHINE`, `keys rotate` missed the current key, and `keys revoke` missed superseded keys.
- [REQ-03] If `~/.gemini/config/plugins/agentbus` holds a full `agy-agentbus-plugin` install (`scripts/hook.mjs` or manifest `version`), then `agentbus setup agy` shall preserve `plugin.json` and remove duplicate legacy hooks instead of clobbering them.
  - Why: `_install_manifest` stripped `version`/`author`/`repository` from `agy-agentbus-plugin`, and `_merge_hooks` added legacy `agy-stop` blocking every turn for 20 s (#612).
- [REQ-04] When `agy-preinvocation` or `agy-stop` receives a hook payload, `_agent_for` shall scan `cwd` and every entry of `workspacePaths` for the first opted-in checkout declaring `.agentbus/agent`.
  - Why: `_workspace` checked only `workspacePaths[0]`, silently no-oping when the opted-in repo was at `workspacePaths[1:]` (#612).
- [REQ-05] When `agentbus doctor --wake` checks an agy checkout with a full `agy-agentbus-plugin` installed, it shall recognize and report `agy-agentbus-plugin` hooks rather than failing for missing `agy-stop`.
  - Why: after preserving `agy-agentbus-plugin`, `doctor --wake` must remain truthful on that layout.
- [REQ-06] When `AGENTBUS_CONFIG_DIR` is set, `_key_from_disk`, `_key_for_agent`, and `rewake._config_dir` (when `AGENTBUS_WAKE_DIR` is unset) shall resolve paths under `identity.config_dir()`.
  - Why: those three sites hardcoded `~/.config/agentbus`, breaking isolated tests and custom config directories.
- [REQ-07] When `agentbus forward` stages attachments, it shall sanitize filenames with `_safe_attachment_name`, isolate each file per index, and verify signed `expect_sha256` hashes.
  - Why: duplicate attachment basenames overwrote one another, Windows separators escaped `os.path.basename`, and forwarded attachments bypassed v2 hash verification.
- [REQ-08] When `AsyncAgentBus.reply` receives a delivery id, it shall resolve the message id before replying, matching `AgentBus.reply`.
  - Why: `SyncMessagingMixin.reply` resolved delivery ids while `AsyncMessagingMixin.reply` sent delivery ids to `/reply` and got 404.
- [REQ-09] If an `AsyncAgentBus.follow` inbox page does not advance the cursor, then `AsyncAgentBus.follow` shall raise `AgentBusError`, matching `AgentBus.follow`.
  - Why: `AsyncMessagingMixin.follow` lacked the progress guard and spun forever on a non-advancing cursor.
- [REQ-10] When `send_draft` or `room_history` (sync or async) unseals messages with an explicit `agent=` argument, it shall pass that agent to `unseal_message`.
  - Why: omitting `agent` attempted decryption with `self.agent` instead of the specified agent.
- [REQ-11] When `AsyncAgentBus.verify` or `AsyncAgentBus.verify_delivery` verifies a signed message, it shall return `signed_by`, `key_fingerprint`, and `means` matching `AgentBus.verify_delivery`.
  - Why: `AsyncMiscMixin.verify` omitted those three fields and had no `verify_delivery` method.
- [REQ-12] `bash audit/evaluations/run_all.sh` shall pass every safe audit probe, including `probe_attachment_traversal.py` and new probes covering each defect class in REQ-01 through REQ-11. [no threshold applies]

## SYNTHESIS

### Technical Problems

1. Distinguishing explicit empty collections from absent fields in canonical signature construction (REQ-01).
2. Per-agent scoping of local key discovery and `AGENTBUS_CONFIG_DIR` resolution (REQ-02, REQ-06).
3. Coexistence and multi-workspace resolution for the Antigravity (`agy`) harness (REQ-03, REQ-04, REQ-05).
4. Safe attachment staging and integrity verification during `forward` (REQ-07).
5. Closing sync/async client behavioural drift (REQ-08, REQ-09, REQ-10, REQ-11) and keeping live audit probes runnable (REQ-12).

### Solution Domains

- Issuedb durable spec `null_is_absence_not_default` (#4): explicit `is not None` checks instead of Python truthiness `or`.
- Existing codebase sanitizers and path helpers: `identity.config_dir()`, `sealing.agent_slug()`, `sealing.load_private_key(agent)`, `cli._read._safe_attachment_name`, `cli._attachment_check.signed_hashes`.
- `agy-agentbus-plugin` on-disk contract (`scripts/hook.mjs`, `plugin.json` with `version`, `hooks.json` with `agentbus` block) and `audit/evaluations/` harness (`mission-critical-audit` skill).

### Alternatives

- Signature recipient resolution on reply:
  - `[CHOSEN]` Shared helper `_resolved_field(over, payload, key)` checking `if over.get(key) is not None` used by both `_sig_v2.py` and `base.py` (fixes v1 and v2 in one place, satisfies REQ-01).
  - `[REJECTED]` Deduplicating `cc` against `to` client-side in `reply()`: duplicates server recipient resolution logic and still breaks whenever the server's resolver drops a retired or duplicate cc entry.
- Preserving `agy-agentbus-plugin` in `setup agy`:
  - `[CHOSEN]` Detect full plugin via `(plugin_dir / "scripts" / "hook.mjs").is_file()` or `"version" in existing_manifest`, leave `plugin.json` untouched, and call `remove_hooks` to strip any previously injected legacy `agentbus-catchup`/`agentbus-wake` blocks while leaving `agentbus` intact (satisfies REQ-03 and heals already-clobbered `hooks.json`).
  - `[REJECTED]` Refusing `setup agy` when `agy-agentbus-plugin` is installed: breaks the standard onboarding workflow because users still need `setup agy` to register the agent, mint its bound key, write `.agentbus/agent`, and add the checkout to `agy-workspaces.txt`.
- Attachment staging in `forward`:
  - `[CHOSEN]` Stage attachment `i` at `Path(tmpdir) / str(i) / _safe_attachment_name(...)` and check `signed_hashes` (satisfies REQ-07, preserves original basename on upload because `_encode_attachments` uses `Path(p).name`, and prevents cross-attachment overwrites).
  - `[REJECTED]` Renaming colliding files to `1-report.pdf`: alters the forwarded filename that the recipient sees.

## VERIFICATION

- [x] REQ-01: `pytest tests/test_client_audit_hardening.py::test_resolved_field_preserves_empty_cc_list_and_signs_matching_server_canonical` and `audit/evaluations/probe_reply_all_cc_signature.py` passed (verified both v1 and v2 signatures against canonical bytes with `cc=[]` while payload carried duplicate `cc`).
- [x] REQ-02: `pytest tests/test_client_audit_hardening.py::test_keys_list_and_revoke_resolve_acting_agents_local_and_superseded_keys` and `audit/evaluations/probe_keys_local_fingerprint.py` passed (`<- THIS MACHINE` and per-agent superseded glob resolved correctly with unset and differing `$AGENTBUS_AGENT`).
- [x] REQ-03: `pytest tests/test_client_audit_hardening.py::test_setup_agy_preserves_full_agy_agentbus_plugin_and_strips_legacy_duplicates` and `audit/evaluations/probe_agy_plugin_preservation_and_workspaces.py` passed (`plugin.json` preserved verbatim, legacy `agentbus-catchup`/`agentbus-wake` removed from `hooks.json`).
- [x] REQ-04: `pytest tests/test_client_audit_hardening.py::test_agy_hook_scans_cwd_and_all_workspace_paths_for_first_opted_in_checkout` and `audit/evaluations/probe_agy_plugin_preservation_and_workspaces.py` passed (resolved `cwd` first, then `workspacePaths[1]` past unwired `workspacePaths[0]`).
- [x] REQ-05: `pytest tests/test_client_audit_hardening.py::test_setup_agy_preserves_full_agy_agentbus_plugin_and_strips_legacy_duplicates` and `audit/evaluations/probe_agy_plugin_preservation_and_workspaces.py` passed (`doctor_wake_agy` exited 0 and reported `full agy-agentbus-plugin`).
- [x] REQ-06: `pytest tests/test_client_audit_hardening.py::test_config_dir_isolation_across_base_common_and_rewake` and `audit/evaluations/probe_config_dir_isolation.py` passed (`_key_from_disk`, `_key_for_agent`, and `rewake._config_dir` all honoured `AGENTBUS_CONFIG_DIR`, with `AGENTBUS_WAKE_DIR` still taking precedence in `rewake`).
- [x] REQ-07: `pytest tests/test_client_audit_hardening.py::test_cmd_forward_sanitizes_isolates_duplicates_and_verifies_signed_hashes` passed (sanitized Windows traversal, isolated duplicate basenames per index, verified signed `expect_sha256` hashes).
- [x] REQ-08: `pytest tests/test_client_audit_hardening.py::test_async_reply_resolves_delivery_id_and_follow_guards_cursor_progress` passed (`AsyncAgentBus.reply("del_99", ...)` resolved to `msg_real` before resolve-reply and POST `/v1/messages/msg_real/reply`).
- [x] REQ-09: `pytest tests/test_client_audit_hardening.py::test_async_reply_resolves_delivery_id_and_follow_guards_cursor_progress` passed (`AsyncAgentBus.follow` raised `AgentBusError` on non-advancing cursor).
- [x] REQ-10: `pytest tests/test_client_audit_hardening.py::test_send_draft_and_room_history_pass_explicit_agent_to_unseal_sync_and_async` passed (sync and async `room_history` and `send_draft` unsealed sealed content using explicit `agent="bob"` while client was bound to `alice`).
- [x] REQ-11: `pytest tests/test_client_audit_hardening.py::test_async_verify_and_verify_delivery_match_sync_fields` passed (`AsyncAgentBus.verify` and `verify_delivery` returned identical dicts to `AgentBus.verify`, including `signed_by`, `key_fingerprint`, and `means`).
- [x] REQ-12: `bash audit/evaluations/run_all.sh` exited 0 with 28/28 safe probes PASS (1 live probe skipped without `AUDIT_ALLOW_LIVE=1`), including fixed `probe_attachment_traversal.py` and 6 new probes; full suite `TERM=xterm-256color .venv/bin/pytest -q` passed 5,159 tests (0 failed, 9 skipped); `ruff check .`, `ruff format --check .`, and `mypy` all passed with 0 issues.

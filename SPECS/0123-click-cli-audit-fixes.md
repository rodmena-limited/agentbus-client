# #123: Click CLI audit fixes for option shadowing, mutual exclusion, help, and verbs

- Ticket: issuedb #123
- Status: closed 2026-12-30

## EARS SPEC

- [REQ-01] When `--agent NAME` precedes `qr`, `attachment`, or `send-batch`, the CLI shall preserve `NAME` in `args.agent` instead of overwriting it with `None`.
  - Why: those three verbs declared local `--agent` with destination `agent`, clobbering the root `--agent` value in `namespace_for`.
- [REQ-02] If an invalid agent name is passed to `--agent` on `qr`, `attachment`, or `send-batch`, then the CLI shall exit 2 before running the handler.
  - Why: those three verbs omitted `_check_agent_name`, accepting traversal strings such as `../operator` past Click parsing.
- [REQ-03] When `--json` follows `identity`, `invite`, `device-id`, `qr`, `attachment`, or `send-batch`, the CLI shall set `args.json` to `True`.
  - Why: `identity` and `invite` already branched on `args.json`, and all six verbs rejected post-verb `--json`.
- [REQ-04] If `agentbus attachment` receives both `--all` and `-i`/`--index` on the command line, then the CLI shall print a usage error and exit 2.
  - Why: the Click migration dropped the mutual-exclusion check, so `-i 2 --all` silently ignored `-i 2` and wrote every attachment.
- [REQ-05] When `agentbus help --help` or `agentbus help -h` runs, the CLI shall print help to stdout and exit 0.
  - Why: `HelpCommand` disabled Click help handling and passed `--help` into the unknown-verb error path with exit 2.
- [REQ-06] If `agentbus help <group> <unknown>` or `agentbus <group> <unknown>` runs with a typo of a subcommand, then the CLI shall suggest the close subcommand and exit 2.
  - Why: `HelpCommand` searched top-level verbs instead of the group's children, and `VerbGroup` omitted close-match suggestions.
- [REQ-07] When `agentbus ack --json` succeeds, `cmd_ack` shall write a JSON object listing the acknowledged delivery ids to stdout.
  - Why: `ack` exposed `--json` via `common=True` while always printing plain text lines.
- [REQ-08] When `agentbus refresh-skill` runs with `--base-url` or `$AGENTBUS_BASE_URL` and no `--agent`, `cmd_refresh_skill` shall fetch from that configured base URL.
  - Why: `cmd_refresh_skill` hardcoded the production URL unless `--agent` was also passed.
- [REQ-09] When `agentbus watch --daemon` runs with `--base-url` or `--api-key`, `_start_daemon` shall forward `--base-url` in argv and pass `--api-key` via child environment.
  - Why: `_daemon_argv` dropped `--base-url`, causing daemonized watchers against custom URLs to connect to production, while putting secrets in argv leaks via `ps`.
- [REQ-10] If `agentbus show` reads a delivery marked `sealed_unreadable`, then `cmd_show` shall print the unreadable notice instead of raw age ciphertext. [no threshold applies]
  - Why: `_threads.py` already printed `(sealed — cannot read on this machine: ...)` while `_read.py` dumped raw armor.

## SYNTHESIS

### Technical Problems

1. Root-to-subcommand option merging and validation in the Click-to-Namespace adapter (`cli/_app.py`) (REQ-01, REQ-02, REQ-03).
2. Command-line source-aware mutual exclusion when an option has a falsy non-None default like `index=0` (REQ-04).
3. Nested group help and typo suggestion dispatch in `HelpCommand` and `VerbGroup` (REQ-05, REQ-06).
4. Per-verb CLI handler contract gaps (`ack`, `refresh-skill`, `watch --daemon`, `show`) (REQ-07, REQ-08, REQ-09, REQ-10).

### Solution Domains

- Click 8.1+ `Context.get_parameter_source(name) == ParameterSource.COMMANDLINE` (Click public API, available since Click 8.0) for distinguishing explicit `-i 0` from default `0`.
- Existing `Verb(..., common=True)` pattern in `cli/_app.py` and `suggest()` in `cli/_parser.py`.
- Existing `_threads.py` `sealed_unreadable` rendering pattern and `_parser._base_url` helper.

### Alternatives

- Enforcing `attachment --all` vs `-i`:
  - `[CHOSEN]` Check `ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE` inside `Verb.parse_args` for `exclusive` groups, and declare `exclusive=[("all", "index")]` on `attachment` (catches both `-i 0 --all` and `-i 2 --all`, satisfies REQ-04).
  - `[REJECTED]` Changing `-i` default to `None` and checking truthiness: breaks every direct test and caller expecting `args.index == 0`.
- Fixing `--agent` clobber on `qr`, `attachment`, `send-batch`:
  - `[CHOSEN]` Switch them to `common=True` (using `sub_agent` + `_check_agent_name` + `sub_json`) AND guard `namespace_for` against a subcommand `None` overwriting a root `agent` (satisfies REQ-01, REQ-02, REQ-03 and prevents recurrence on future verbs).
  - `[REJECTED]` Patching only `namespace_for` without `common=True`: would still omit `_check_agent_name` and post-verb `--json`.
- Forwarding `--api-key` to `watch --daemon`:
  - `[CHOSEN]` Pass `--base-url` in `_daemon_argv` and inject `AGENTBUS_API_KEY` into the child process `env` dict when `args.api_key` is set (satisfies REQ-09 without exposing secrets in `ps`).
  - `[REJECTED]` Adding `--api-key` to `_daemon_argv`: exposes bearer tokens to every local user via `/proc/<pid>/cmdline`.

## VERIFICATION

- [x] REQ-01: `pytest tests/test_click_cli_audit_fixes.py::test_global_agent_is_not_clobbered_by_qr_send_batch_or_attachment`, `tests/test_cli_parses_exactly_like_0_9_94.py`, and `audit/evaluations/probe_click_cli_audit.py` passed (`ns.agent == "alice"` for all three verbs).
- [x] REQ-02: `pytest tests/test_click_cli_audit_fixes.py::test_invalid_agent_name_rejected_before_handler` and `audit/evaluations/probe_click_cli_audit.py` passed (exit 2 with `agent names use only` error before handler invocation).
- [x] REQ-03: `pytest tests/test_click_cli_audit_fixes.py::test_post_verb_json_sets_args_json`, `tests/test_cli_parses_exactly_like_0_9_94.py`, and `audit/evaluations/probe_click_cli_audit.py` passed (`ns.json is True` for all six verbs).
- [x] REQ-04: `pytest tests/test_click_cli_audit_fixes.py::test_attachment_all_and_index_mutually_exclusive`, `test_attachment_all_alone_is_allowed`, and `audit/evaluations/probe_click_cli_audit.py` passed (exit 2 for `--all -i 0`, `--all -i 2`, `--index 1 --all`; `--all` alone succeeds).
- [x] REQ-05: `pytest tests/test_click_cli_audit_fixes.py::test_help_flag_under_help_prints_help_and_exits_zero` and `audit/evaluations/probe_click_cli_audit.py` passed (exit 0 with `Usage:` on stdout for `help --help`, `help -h`, `help keys --help`).
- [x] REQ-06: `pytest tests/test_click_cli_audit_fixes.py::test_group_subcommand_typos_suggest_group_children` and `audit/evaluations/probe_click_cli_audit.py` passed (exit 2 suggesting `keys list` for both `help keys listt` and `keys listt`).
- [x] REQ-07: `pytest tests/test_click_cli_audit_fixes.py::test_cmd_ack_emits_json_when_requested` and `tests/test_round2_read_verbs.py::test_ack_json_flag_emits_json_confirmation` passed (stdout JSON `{"acked": [...]}`).
- [x] REQ-08: `pytest tests/test_click_cli_audit_fixes.py::test_cmd_refresh_skill_honours_base_url_flag_and_env_without_agent` passed (both `--base-url` and `$AGENTBUS_BASE_URL` forwarded with `agent=None`).
- [x] REQ-09: `pytest tests/test_click_cli_audit_fixes.py::test_watch_daemon_forwards_base_url_in_argv_and_api_key_in_env` passed (`--base-url` precedes `watch` in argv; `--api-key` absent from argv and injected into child env `AGENTBUS_API_KEY`).
- [x] REQ-10: `pytest tests/test_click_cli_audit_fixes.py::test_cmd_show_renders_sealed_unreadable_notice_not_ciphertext` passed (printed `(sealed — cannot read on this machine: ...)` and omitted `BEGIN AGE ENCRYPTED FILE`).

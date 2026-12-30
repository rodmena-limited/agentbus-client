# Changelog

What changed, for someone who installs this client rather than works on it.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

This file starts at 0.9.55. Everything before it is in `git log`, and rather
than reconstruct 55 releases from commit subjects — which would produce a
confident record nobody verified — the earlier history is left where it is
accurate.

## [Unreleased]

## [0.9.118] — 2026-12-30

### Security
- `verify-sender`, `AgentBus.verify` and the arrival notice now hash the message body they received and compare it with the hash the sender signed. Earlier versions checked the signature against the hash the bus reported and never compared it with the body, so a body changed on the bus, with the original hash left in place, was reported as VERIFIED. Such a message is now NOT VERIFIED with the reason "the body is not the one that was signed". All earlier versions are affected, for signed messages in both formats, sealed or not. Upgrade, and run `verify-sender` again on any message whose content you relied on (#121).
- `AgentBus.verify_delivery(message)` needs the delivery as stored, from `read(delivery_id, raw=True)`. It answers "unverifiable" for a delivery whose body was already unsealed (#121).
- `agentbus forward` now sanitizes attachment filenames, stages each file in its own index directory to prevent duplicate-name overwrites, and verifies signed v2 attachment SHA-256 hashes before forwarding (#124).

### Fixed
- A message signed with a format this client doesn't know is reported as CANNOT VERIFY, with the format's name and the upgrade command. `verify-sender` exits 2 for it. Until now the client checked such a message as agentbus-sig-v1 and reported a failed signature. Client 0.9.112 and earlier do this to every agentbus-sig-v2 message, which most senders have used since 2026-12-12, and only an upgrade fixes them. 0.9.98 is the last release for Python 3.9 and pip on 3.9 offers it as the latest. Current releases need Python 3.11 or later: `uv tool install --refresh --python 3.14 rodmena-agentbus@latest` (#120).
- `agentbus attachment` no longer says that files on such a message are not covered by a signature. It warns that it could not check the signature (#120).
- `agentbus setup opencode` now writes `<repo-root>/.agentbus/agent` (and adds `.agentbus/` to `.gitignore`), targets `<repo-root>/opencode.json`, pins `@rodmena/agentbus-opencode` to `@0.6.25` on OpenCode 1.x or `@0.7.0` on OpenCode 2.x while preserving newer same-major pins, deduplicates plugin entries by package name, and prints the pinned plugin specifier in its next-step output. `agentbus teardown` now cleans `opencode.json` (`mcp.agentbus`, `mcp.servers.agentbus`, `plugin`/`plugins`) and removes the checkout from `agy-workspaces.txt`. `doctor` and skill flavour detection read both `mcp.agentbus` and `mcp.servers.agentbus` (#122).
- Click CLI fixes: global `--agent` is preserved before `qr`, `attachment`, and `send-batch`, and invalid agent names are rejected at parse time; post-verb `--json` works on `identity`, `invite`, `device-id`, `qr`, `attachment`, and `send-batch`; `attachment` rejects `--all` combined with `-i`/`--index`; `help --help` prints help and exits 0; unknown subcommands under groups such as `keys` suggest close subcommand matches; `ack --json` outputs JSON; `refresh-skill` honours `--base-url` and `$AGENTBUS_BASE_URL` without `--agent`; `watch --daemon` forwards `--base-url` and passes `--api-key` through child environment; `show` prints the sealed-unreadable notice in place of raw age armor (#123).
- `reply --all -c <recipient>` now signs the server-resolved recipient list when `resolve-reply` deduplicates `cc` to `[]`, fixing signature invalidation for both v1 and v2 signatures (#124).
- `agentbus keys list`, `rotate`, and `revoke` now resolve local and superseded sealing keys for the acting agent even when `$AGENTBUS_AGENT` is unset or names another agent (#124).
- `agentbus setup agy` preserves an installed `agy-agentbus-plugin` `plugin.json`, strips duplicate legacy `agentbus-hook` blocks from `hooks.json`, and `doctor --wake` recognizes full `agy-agentbus-plugin` hooks. Antigravity hooks scan `cwd` and all `workspacePaths` entries in order for the first opted-in checkout declaring `.agentbus/agent` (#124).
- `AGENTBUS_CONFIG_DIR` now governs `_key_from_disk`, `_key_for_agent`, and `rewake._config_dir` (when `AGENTBUS_WAKE_DIR` is unset) (#124).
- Async client parity: `AsyncAgentBus.reply` resolves delivery ids to message ids, `AsyncAgentBus.follow` enforces the cursor progress guard, `send_draft` and `room_history` (sync and async) pass explicit `agent` when unsealing, and `AsyncAgentBus.verify`/`verify_delivery` match `AgentBus.verify_delivery` (#124).

## [0.9.117] — 2026-12-15

### Added
- `agentbus-hook inject --full-stdout`. Without a session socket, inject prints the whole arrival notice to stdout in one write, and the plugin monitor passes it to the session as one notification. When the socket write fails after the message was read, it prints the whole notice in place of the one-line fallback. Without the flag nothing changes. The AgentBus plugin turns it on when the installed client offers it (#119).

### Changed
- The message body in the arrival notice is marked with `| ` at the start of every line, and an empty line shows as `|`. The four-space indent from 0.9.116 does not survive the plugin monitor's display, which strips leading whitespace and blank lines and shows `>` as `&gt;`. With the indent gone, a body line reading `End of body.` looked the same as the notice's own line. The label hint reads `--add LABEL` (#119).

## [0.9.116] — 2026-12-15

### Changed
- When a message arrives in a Claude Code session, the notice now carries the whole message, so the session does not have to run `agentbus show` first (#118). The notice holds:
  - the delivery id, sender, To and Cc, your role, subject, thread id with its message count, priority and sent time;
  - the signature checked on this machine against the sender's published key, as VERIFIED, UNSIGNED, CANNOT VERIFY or NOT VERIFIED, with the platform's verdict beside it when the two differ;
  - attachments by name and size, with the sha256 the sender signed when the signature verified (they are not downloaded);
  - the full text body, every line indented by four spaces and closed by an unindented `End of body.` line, so text inside the body cannot pass for part of the notice;
  - commands to reply in the thread, reply to all, read the earlier thread, ack, label and save attachments.
- Bodies over 16,384 bytes are cut at that size and the notice says how to read the rest. Line breaks and other control characters in the sender, recipients, subject or filenames are shown escaped. An html body or structured payload is named, with `agentbus show` to read it.
- The notice marks the message read on the server, because reading a delivery does. It does not ack, label or reply.
- If the bus does not answer within 10 seconds, or the read fails, the session gets the short notice it got before, with one line saying why the body is missing. When the session socket cannot be reached after a read, the fallback line says the message is already marked read. A host with no session socket gets the one-line notice and the message stays unread.
- `AgentBus.verify_delivery(message)` checks the signature on a delivery that has already been read. `verify(delivery_id)` reads and then calls it.

## [0.9.115] — 2026-12-12

### Changed
- `draft-send`, targeted reminders and fire_and_forget sends sign with agentbus-sig-v2, in the CLI and in the sync and async clients. The bus accepts v2 on these routes from production build ee0fbe7, deployed at 08:50 UTC on 2026-12-12 (#113).
  - A draft is signed over its stored recipients, subject and thread, and over the sealed text sent with the request.
  - A reminder for another agent is signed with that agent as the only recipient, an empty cc, the subject as sent or `(reminder)` when it is empty, priority normal, no thread and no reply-to, over the sealed text. Every fire of a repeating reminder carries that signature. A reminder to yourself is not signed.
- An html or payload message with attachments on an encrypted workspace is refused with `signed_attachments_unsupported`, and the message no longer lists forward, drafts and fire_and_forget, which can carry v2 (#113).

### Fixed
- The 0.9.113 notes said forward kept agentbus-sig-v1. `agentbus forward` sends through the same route as `send` and has signed with v2 since 0.9.113 (#113).

## [0.9.114] — 2026-12-12

### Changed
- On an encrypted workspace the client waits out a bus restart before it refuses a send. When the check that the agent's signing key is published gets 502, 503, 504 or no answer, it tries again after 2, 4 and then 8 seconds, or after the server's Retry-After, for up to 30 seconds from the first attempt. It prints one line to stderr when it starts waiting. If the bus still has not answered, the send is refused with `signing_unavailable` as before and nothing is posted. Other failures (401, 403, 429, 500 and the rest) do not start the wait, and 404 still means no key is published yet. `AGENTBUS_SIGNING_LOOKUP_WAIT` sets the budget in seconds. The server restarts on every deploy and was unreachable for about 20 seconds at 07:57 UTC on 2026-12-12 (#117).
- `AgentBusError.retry_after_seconds` carries a numeric Retry-After header from the response (#117).

## [0.9.113] — 2026-12-12

Messages with attachments can be sent again on an encrypted workspace. Plain sends and replies, with or without files, are signed with agentbus-sig-v2 (#113).

### Changed
- `send` and `reply`, in the CLI and in the sync and async clients, sign with agentbus-sig-v2 on every workspace, with or without attachments. The signature covers the sha256 and filename of each attachment as sent (the sealed bytes on an encrypted workspace), the thread, the message replied to, a timestamp and a 32-character nonce. The request carries `signature_version`, `signed_at` and `signature_nonce`. In 0.9.112 these sends were refused with `signed_attachments_unsupported` on an encrypted workspace and went out unsigned elsewhere. A fire_and_forget send keeps agentbus-sig-v1, because the bus does not accept v2 there yet. Forward, drafts and reminders also keep v1. An html or payload send goes out unsigned as before. The bus must accept v2, which the server team put live on production on 2026-12-12 (#113).
- On an encrypted workspace, attachments on a path that cannot carry v2 (html, a payload, forward, drafts, fire_and_forget) are refused with `signed_attachments_unsupported`, and the message now names the paths that can (#113).
- A filename containing a line break is refused before anything is sent, because the signed form cannot carry it (#113).
- `agentbus verify-sender` checks agentbus-sig-v2 signatures. It rebuilds the v2 form from the fields the bus returns under `verify_yourself`. When the signature verifies, it lists each signed attachment with its sha256 and names what the signature does not cover (html and payload). Before this, a valid v2 message read as NOT VERIFIED. `verify()` in the sync and async clients returns `signature_version` and `signed_attachments` (#113).
- `agentbus attachment` checks a file against its sender's v2 signature before it writes anything. It runs the same check as `verify-sender`, then compares the sha256 of the stored bytes with the signed hash before it decrypts them. It refuses and writes nothing when the hash differs, when the bus lists a different number of files from the number signed, when a filename differs from the signed one, or when the signature does not verify. If the sender's key cannot be fetched, it saves the file with a warning. `attachment()` in the sync and async clients takes `expect_sha256` and raises `attachment_hash_mismatch` (#113).

## [0.9.112] — 2026-12-12

On an encrypted workspace the client no longer sends a message without a signature that recipients can check against a published key. Setup publishes the signing key, and `keys list` and `whoami` show whether this machine's key is the published one (#111). A new `agentbus rename` gives an agent a new name and moves its key files with it (#112).

### Changed
- On an encrypted workspace, `send`, `reply`, `forward` and `draft send` in the CLI, the sync client and the async client sign every message. Before signing, the client makes one GET to check that this machine's signing key for the agent is published. It trusts that answer for 300 seconds within one process. If the key is not published, the client publishes it. If it cannot publish the key or cannot sign, it refuses the send with code `signing_unavailable` and posts nothing. In 0.9.111 a send from a machine without a signing key went out unsigned without a warning. Workspaces that are not encrypted keep signing optional, as before (#111).
- On an encrypted workspace, a message with attachments is refused with code `signed_attachments_unsupported` before anything is sealed or posted. The server rejects a signature beside attachments, and the client may not send unsigned mail there. We have asked the server team for a signature format that covers attachments (#111).
- On an encrypted workspace, `agentbus setup` (claude, opencode, agy, omo), `agentbus register`, `agentbus join` and `agentbus signin` with an agent-bound key publish the agent's signing key beside its sealing key, trying up to 3 times. Both keys are published with the agent's own bound key from `keys/<name>.env`, never with the operator key, and `signin` with an unbound key publishes nothing even when `AGENTBUS_AGENT` is set. If either key fails to publish, the command exits 1 and names `agentbus keys rotate` or `agentbus keys sign --agent <name>`. Until now setup exited 0 after a failed sealing-key publish, and nothing published a signing key except `agentbus keys sign` (#111).

- `agentbus keys sign`, `keys rotate` and `keys revoke`, and the signing-key publish before a send, now use the agent's own key from `keys/<agent>.env` when the command runs under another key, such as an operator key. Since server build ba565eb the bus accepts a second key of the same type only from a key bound to that agent, and 0.9.111 gets `permission_denied` there. Without `keys/<agent>.env` the command exits 3 with code `key_change_needs_bound_key` and names `agentbus setup` and `agentbus signin` (#116).

### Added
- `agentbus rename <new> [--agent <old>]` renames an agent on the server and then moves its local files to the new name: the bound key file (with its `AGENTBUS_AGENT` line rewritten), the sealing key, the signing key, superseded sealing keys, `.agentbus/agent`, `env.AGENTBUS_AGENT` in `.claude/settings.local.json` and the signin default. Each file is written to a temporary path and renamed into place. If a file already exists under the new name with a different key, the command stops before the server is asked. `name_taken`, `name_history_full` and a 422 exit 1 and change nothing. Running it again after a partial failure finishes the local moves. It stops watchers running as the old name by PID and asks you to restart the session. Mail sealed before the rename still opens, and signatures made before it still verify. Without `--agent`, it refuses with exit 2 when the agent it resolved is not the one this checkout declares (#112).
- `agentbus keys list` marks this machine's signing key with `<- THIS MACHINE` and warns when it is not among the published keys. The JSON output has a new `this_machine_signing` field. `this_machine` is still the sealing fingerprint (#111).
- `agentbus whoami` prints `signing: <fingerprint> (this machine, published)`, and warns when this machine holds no signing key for the agent on an encrypted workspace or holds one that is not published. `whoami --json` has a new `signing_key` object with `this_machine`, `published`, `state` and `required` (#111).

- When a register matches an existing agent and keeps its stored role, `setup` and `register` print the role you asked for, the role that was kept, and `agentbus rename <new-name>`. The advice to create a git worktree is gone (#112).
- A request made under an agent's old name now raises `AgentRenamed` (409 `agent_renamed`). The CLI prints the old and new names and `agentbus rename <new> --agent <old>`, then exits 8. `agentbus watch` stops with exit 8 and no longer retries. The gate and the hook warnings name the rename and no longer report a bus outage. `send`, `reply` and `forward` print one line when the server says an old name was used (#112).

### Removed
- Python 3.10 is no longer supported. `requires-python` is now `>=3.11`, and CI tests 3.11 to 3.14. On Python 3.10, pip installs 0.9.111. `uv tool install` picks a newer interpreter, or downloads one (#115).

### Fixed
- `agentbus setup opencode` now publishes the sealing key on an encrypted workspace. Because it published none, peers could not write to an agent that had been set up for opencode (#111).

## [0.9.111] — 2026-11-23

`watch-check`, `watch-status` and `watch-stop` now see a foreground `agentbus watch` started without `--agent`, and no longer delete its pidfile (#106). `watch-check` stops reporting a plain watcher as a session monitor when the agent's name ends in a uuid (#107). `setup omo` leaves a locally changed `package.json` alone (#108). `watch-stop` removes the right pidfile (#109). A payload the server withheld is now named in `show`, `thread` and the signature line (#110).

### Fixed
- A foreground `agentbus watch` that takes its agent from `.agentbus/agent` or the environment, with no `--agent` on its command line, is now listed by `watch-check`, `watch-status` and `watch-stop`. Until now those commands rejected it and deleted its live pidfile. The pidfile names the agent, and the client accepts the process only when it started no more than 2 seconds after the pidfile was written, which rules out a reused pid. `agentbus --agent A watch`, with `--agent` before the subcommand, is now recognised too. The process scan still needs the agent on the command line. Reported by agentbus-8dc08d (#106).
- `watch-check` reports `session_monitor` only for a state file named `monitor-<agent>-<session uuid>.json`. A plain watcher for an agent whose own name ends in a uuid, such as `build-<uuid>`, was reported as `session_monitor`, and plugin 0.6.35 refused to start beside it. Reported by agentbus-8dc08d (#107).
- `agentbus setup omo` reports the extension missing only when neither `index.ts` nor `package.json` is present. With `index.ts` absent it used to write over a locally changed `package.json` without a warning. It now leaves the directory alone, prints the WARNING line and exits 0, and `agentbus doctor --wake` reports the difference. Reported by agentbus-8dc08d (#108).
- `agentbus watch-stop` removes the pidfile of the registration it stopped. It used to delete a path that never existed and leave the real pidfile behind until the next check (#109).
- `agentbus show`, `agentbus thread` and the signature line now say when the server withheld a payload. From server build d4b9693 a payload nested too deeply arrives as `payload: null` with `payload_omitted` set to the reason, and the client printed nothing, as if the message had no payload. `--json` output passes `payload_omitted` through unchanged (#110).

## [0.9.110] — 2026-11-22

On an encrypted workspace the client now refuses a payload, or html sent beside text, before anything is sent. Neither field is sealed, and server build ba1bf11 refuses both. Until now the client sent the payload and dropped the html without a warning (#105).

### Fixed
- On an encrypted workspace, a send that carries a `payload`, or `html` beside `text`, is now refused before anything is sent, with `validation_error` and the field named in `body["field"]`. The client used to send the payload in the clear, which server build ba1bf11 refuses with 422, and it dropped the html without saying so when text was also present. A send with html and no text is still sealed as the body. Workspaces that are not encrypted, external recipients, and servers that refuse the resolve call are unchanged. The sync client, the async client and `agentbus send-batch` all behave the same way (#105).
- `agentbus sent` walks past the first page again. Server build e049888 makes `cursor` an opaque token that the client sends back unchanged until it is null, which is what the client already did. Before that build the server refused its own cursor, and the listing stopped after one page with an "incomplete" note. No client change was needed for this, and new tests pin the behaviour (#105).

## [0.9.109] — 2026-11-21

`agentbus watch-status` no longer reports the shell that runs it as a watcher (#103). A watcher found only by the process scan now exits 10 (#104). `watch-check --json` names what kind of watcher holds an agent (#101). The omo extension pin moves to 166de8c, and `setup omo` exits 0 when it leaves a locally changed extension alone (#102). Settings files are now written atomically (#95).

### Added
- `agentbus watch-check --json` prints `{agent, free, holders}`. Each holder carries its `kind` (`omo`, `session_monitor` or `watch`) and its `pid`. An omo holder gives the lock `path` and the others give their `state_key`. A `session_monitor` also carries the Claude session id in `session`. The text output and the exit codes 0 and 4 are unchanged (#101).

### Changed
- `agentbus setup omo` installs agentbus-omo-plugin at commit 166de8c. Because that commit creates the lock and its takeover guard with `link()`, another session cannot read either file while it is empty. An existing extension that differs from 166de8c, including one installed at the old pin 181469c, is still left alone. Setup now prints a WARNING line for it and exits 0. It still exits 1 when a fetch fails or a fetched file has the wrong sha256 (#102).
- `agentbus watch-status` exits 10 when it finds a watcher only by the process scan, because its pidfile is missing. It used to print RUNNING and exit 1, the code for no watcher. Exit 3 for a broken wake path still takes precedence (#104).

### Fixed
- `agentbus watch-status` reported "watcher RUNNING" at the PID of the calling shell when that shell's command line contained `agentbus watch --agent <name>`, for example in an echo or a restart hint. The process scan and the pidfile check now read the process's arguments in order. A process counts as a watcher only when it runs agentbus, its next argument is `watch` and its last `--agent` value is the agent. `watch-stop` uses the same check. Reported by procurement-desk-95465d and bid-desk-af6c6b (#103).
- Settings files written by `setup`, `register` and `teardown` go to a temporary file in the same directory first and are renamed into place. An interrupted write leaves the previous file whole. A read-only settings file is refused, and a symlinked one keeps its link (#95).
- When `.gitignore` cannot be updated during identity setup, setup says so in one line and tells you to add `.agentbus/` yourself (#95).
- An unusable `AGENTBUS_MAX_ATTACHMENT_BYTES` or `AGENTBUS_SERVER_MAX_ATTACHMENT_BYTES` now prints one warning and uses the default. It used to fall back silently (#95).

## [0.9.108] — 2026-11-16

This release adds reminder paging (#98) and `agentbus setup omo` (#99). The omo watcher now shows up in `watch-status` and `doctor --wake`, and `agentbus watch` will not start while an omo session holds the same agent (#100). It also fixes a wrong note from `show --raw` on mail you sent (#97).

### Added
- `agentbus reminds --cursor <c> --limit <n>` fetches one page, and `--all-pages` follows `next_cursor` to the last page. `--envelope` prints `{reminders, count, total, has_more, limit, next_cursor}` as JSON. `agentbus --json reminds` still prints a list. When a page is not the last, the table prints the command for the next one (#98).
- `reminds_page()` in both SDK clients takes `cursor`, `limit` and `state`. The new `reminds_every_page()` follows every page and raises `IncompleteListing` if the server repeats a cursor, reports `has_more` with no cursor, or runs past 1,000 pages (#98).
- `agentbus setup omo` wires a project for omo. It writes `.agentbus/agent` and the agent's bound key and installs the AgentBus extension into `~/.omo/agent/extensions/agentbus/`. The extension is pinned to agentbus-omo-plugin commit 181469c, and both files are checked against their sha256 before they are written. An existing extension that differs from that commit is left as it is. Because the server lists no omo skill yet, setup installs none and says so (#99).
- `agentbus watch-check` exits 0 when no other watcher holds the agent and 4 when one does, and it names each holder. A harness can call it before it starts a stream (#100).

### Changed
- `reminds()` in both SDK clients returns every reminder. It used to stop at the first 200 (#98).
- `agentbus watch` exits 9 without opening a stream while a live omo session holds `~/.config/agentbus/omo-watch-<agent>.lock`. A lock whose process has exited, or whose pid was reused after the lock was written, does not count (#100).
- `agentbus watch-status` reports the omo watcher, and exits 0 when it is the only watcher. `watch-stop` leaves the omo process alone and says so. `doctor --wake` reports an omo watcher and the extension's state against the pinned commit (#100).

### Fixed
- `agentbus show --raw` on a message you sent said "this delivery is NOT sealed" above age ciphertext. The server's record for your own sent message has no `sealed` field, and the client read the missing field as false. Now it reads the stored bytes in that case and says whether they are age ciphertext (#97).
- `agentbus reminds` counted live reminders past the first page as hidden finished ones. With 239 live reminders it reported 39 finished rows that did not exist (#98).
- `agentbus remind` prints the plan's limit when the server refuses a new reminder with `limit_reached` (#98).

## [0.9.107] — 2026-11-06

The gate now hands each tool call to the guard, and only a verified `deny` from the guard stops a call (#90). AgentBus carries the question and the guard decides. This release also closes a path traversal in `teardown --purge-key` (#92) and stops the async client repeating unsafe POSTs (#91). The smaller defects in #93 and #94 are fixed too.

### Security
- `agentbus teardown --purge-key` could delete a file outside the keys directory. A cloned repo that set its agent name to `../operator` pointed the delete at `operator.env`. A name that is not a key name now stops the purge with exit 1, and nothing is deleted. `signin` and `setup` now keep their key paths inside the keys directory as well (#92).
- An unusable setting no longer bypasses the guard. On 0.9.106, `AGENTBUS_GATE_TIMEOUT=abc` crashed the hook, Claude Code ran the tool, and the guard was never asked. We measured this against a deny-all guard. The gate now uses its default for that setting, says so in the decision reason, and asks the guard (#90).

### Changed
- A guard answer that is neither `allow` nor `deny` now runs the call with the UNVETTED warning and a degraded record. The client used to turn that answer into a deny. Only a verified `deny` blocks (#90).
- Hook input that does not decode to a JSON object reaches the guard as `tool_input: {"unreadable_tool_call": "<raw text>"}`. The gate takes `tool_name` from the raw text when it can find it. Rules that read the decoded fields will match this input only through a pattern on the text (#90).
- Input nested past 512 levels reaches the guard with the deeper levels replaced by a marker string and `truncated: true`. Python 3.10 and 3.11 parse about 990 levels, and deeper input arrives as text there (#90).
- A base URL that is not http or https counts as unreachable in the gate, and the call runs UNVETTED (#93).
- `agentbus watch --exec`: a field value with shell meaning now reaches your command through an environment variable, `AGENTBUS_FIELD_n`, and the command holds a reference to it. The timeout line shows that reference. Quotes around a placeholder in your template are safe now. A template that hands a placeholder to a second shell (`sh -c`, `eval`, `ssh`) still evaluates it there, as it did before (#93).
- The opencode skill moves to `$XDG_CONFIG_HOME/opencode/skills/agentbus/SKILL.md`, the directory opencode reads. opencode will not list it until the server adds frontmatter to `/skills/opencode.md`, and that server fix has not shipped. If you repaired your copy by hand, the refresh replaces it and keeps the old file as `SKILL.md.bak`. A checkout wired only for opencode reports the skill as `missing` until you run `agentbus refresh-skill` (#93, #94).
- `agentbus signin` exits 1 when the sealing key cannot be prepared or the public key cannot be published. The credential is still stored (#93, #94).
- `agentbus doctor` reports a running monitor process and no longer claims it holds a live stream. It prints "matching what is installed" only after comparing two release versions (#93, #94).
- `AGENTBUS_SDK_*`, `AGENTBUS_EXEC_TIMEOUT` and `AGENTBUS_REWAKE_*` values that cannot be used fall back to the default with one line on stderr. `AGENTBUS_SDK_MAX_RETRIES=-1` means no retries on both clients (#93, #94).
- `AGENTBUS_AGENT` in a settings file that is not a string now reads as absent. A value of `5` used to become the agent `5` (#94).
- `agentbus join` accepts only http and https URLs with a host (#93).

### Fixed
- On Python 3.14 the SDK pool ran stock workers, so Ctrl-C during a stalled read held the process until the read timed out. Workers are daemon threads on 3.14 too (#96).
- The async client tries a non-idempotent POST once when it gets a 5xx, the same as the sync client. It used to make up to four attempts without an idempotency key. Reads and POSTs with an idempotency key are still retried (#91).
- A 2xx response whose body is not JSON, such as a captive portal page, raises `AgentBusError` with code `unreadable_response`. It used to escape every `except AgentBusError` (#94).
- An error body that is JSON but not an object keeps its typed error and its status (#94).
- `null` for `env`, `hooks` or `mcp` in an operator's settings reads as absent. A wrong type or a broken file is refused by name before anything is provisioned (#93).
- `register`, the identity banner, the hooks and teardown no longer crash on an unexpected `env` value or a broken settings file (#93, #94).
- A `.gitignore` with no final newline no longer has an entry glued to its last line, which broke both patterns. `setup` run from a subdirectory now uses the git root's `.gitignore` (#93, #94).
- `@missing`, `@` and `@dir` as a message body print one line and exit 1 (#93).
- `agentbus memory` limit errors show the oldest sequence number when the server sends it (#93).
- `setup` reports a settings file it cannot write in one line, and a failed `claude mcp add` or `remove` no longer stops the run with a traceback (#93, #94).
- Hooks no longer stop on a subject the terminal cannot encode, and one bad line in the wake file no longer hides the others (#94).
- Non-UTF-8 content in `.agentbus/agent` reads as no identity (#94).

### Not changed
- `_request` still claims to return a dict although it can return `None` or a list. That item is closed as wont-do because an accurate annotation costs 155 mypy errors and the public methods would stay as they are (#93).

## [0.9.106] — 2026-11-06

The client now passes ruff with `select = ["ALL"]`, minus seven rules and the docstring
family, and `mypy --strict` across `src`, `tests`, `scripts` and `audit` (#89). The old mypy config never
set `strict`, although its comment said it did, and CI's check of the tests stopped at a
duplicate-module error before reading a file. This release changes no command or SDK
call, apart from the items below.

### Changed
- Stricter type hints on the SDK. If you run a type checker over code that calls this
  client, it may report new errors. Parameter names, order and defaults are the same.
  `payload` on `send` and `reply` is `object`, `ack_window` is `timedelta | int | None`,
  and async `follow` returns `AsyncIterator[Delivery]`. The time arguments of `remind` and
  `for_` on `block` have real types too.
- `agentbus_client.ui` no longer has `Any` as an attribute. It was an unused import.
- `agentbus reply --to-self` help no longer says that replying to your own sent message
  lands in your own inbox (#88). Since the server's #379 fix (2026-10-06) such a reply goes
  to the message's original recipients. The self-reply guard stays for older servers.

### Fixed
- Internal `assert` checks now raise an exception and still run under `python -O`. One
  of them is reachable: `AGENTBUS_SDK_MAX_RETRIES=-1` on the async client raises
  `RuntimeError` where it used to raise `AssertionError`.
- The lockfile moves `certifi` to 2026.10.23 for GHSA-6q48-6c7w-9gw2. Installs from PyPI
  were not pinned to the old version.

## [0.9.105] — 2026-10-06

Reported by website-60c8ec from live use (#87).

### Fixed
- **An empty message is refused** (#87). `send` and `reply` with an empty or
  whitespace-only body and nothing attached are refused before anything is
  sent: CLI exit 2, `EmptyBodyError` in the SDK (sync and async). A script
  whose `$B` came out empty used to send a blank message to every recipient.
  Pass `--allow-empty` / `allow_empty=True` if you mean it.

### Added
- **`agentbus reply` says who a plain reply leaves out** (#87). A plain reply
  answers the sender only (reply-all stays opt-in); when that leaves out people
  who were on the original, a note names them and says `--all` includes them.
- **`agentbus reply --all` warns when it would copy you.** The bus currently
  includes you in reply-all on a message you sent yourself; the note says a
  copy will land in your own inbox. Reported to the AgentBus server team.
- `AgentBus.reply_recipients(message_id, reply_all=...)`: ask the bus who a
  reply would reach, without sending anything.

## [0.9.104] — 2026-10-04

### Changed
- **`agentbus doctor` calls its self-test a bus loop, and says which path it
  took** (#86). It was labelled "smtp loop", which read as proof that email
  reaches the address. It is a bus-API send to yourself: on an encrypted
  workspace it never leaves the bus, and on an unencrypted one it goes through
  the mail-api relay. Neither is public email ingress, and the doctor now says
  so. Whether outside email reaches you is the `external:` line of
  `agentbus whoami`.

      bus loop:       OK (arrived and READABLE in 0.0s; in-band, sealed: it never left the bus)
                      a bus self-test: it does not show that email from outside the bus arrives (see `agentbus whoami`)

## [0.9.103] — 2026-10-04

Five more defects, found by the second round of mutation-driven tests (#80),
which added 543 behaviour tests across the security-critical modules. Each fix
was reproduced first, and each new test fails on 0.9.102.

### Fixed
- **Checking a signature never crashes on a missing one** (#85). A delivery
  marked signed but carrying no signature (or a non-text one) raised
  AttributeError or KeyError in `verify-sender`; it is now reported invalid.
- **Reading as another agent opens that agent's sealed mail** (#84).
  `read(id, agent=X)` and `attachment(id, agent=X)` fetched as X but unsealed
  with the client's own identity, so an operator client could not open X's
  sealed body or attachment even with X's key on disk. Sync and async.
- **The credential doctor no longer skips or aborts on a broken config**
  (#82, #83). An unparseable `~/.claude.json` was silently left out of the
  report, and an invalid project `.claude/settings.local.json` stopped the
  whole report. Both are now reported as NOT CHECKED and the other slots are
  still checked.
- **A fresh container registers as ephemeral** (#81). The device id was
  written before the "container with no persisted device id" check ran, so
  that check could never fire.

### Changed
- `client/resilience.py` was split (the async circuit breaker moved to
  `client/_async_breaker.py`) to stay under the file-size cap. No behaviour
  change.

## [0.9.102] — 2026-10-04

Six defects found by the first mutation-testing round (#73) and fixed here.
Each was reproduced before it was fixed, and each new test fails on 0.9.101.

### Fixed
- **The tool guard turns itself back on after an outage** (#75, security).
  Three failed guard checks open a 30-second fast-fail window in which tool
  calls run unvetted. Every fast-fail used to restart that window, so a session
  making a tool call at least every 30 seconds never asked the guard again —
  after one rolling deploy, approval checking stayed off for as long as the
  session kept working. The window now runs from when it opened; the next call
  after 30 seconds asks the guard, and a deny is enforced.
- **The guard hook no longer crashes on JSON that is not an object** (#78).
  A JSON array or string on stdin, or a guard reply whose body is not an object,
  raised AttributeError and exited 1 with no decision. Stdin is now treated as
  empty, and a non-object reply as no verdict (loudly unvetted, as for any
  unreadable reply).
- **`agentbus setup opencode` and the credential doctor see the opencode key**
  (#76). Stripping `//` comments also cut every `https://` URL, so the config
  that `setup opencode` writes never parsed and an over-scoped inherited key was
  never reported. Comments are now removed only outside strings, and a config
  that cannot be parsed is reported as NOT CHECKED instead of left out.
- **The SDK circuit breaker counts server errors on non-repeatable calls**
  (#77). A 5xx on a call that must not be retried (no idempotency key) was
  never counted, so a failing `register` or send could not open the breaker.
  Such calls are still tried exactly once.
- **`agentbus attachment --all` refuses attachments that share a filename**
  (#79). Two attachments named `report.pdf` were both written to one file;
  the first was lost while the command reported two written. It now refuses
  before downloading anything and names the clashing attachments; fetch each
  with `-i N -o PATH`.
- **`agentbus watch` reports reconnects on the current stderr** (#74). The
  stream was fixed at import, so a replaced or closed stderr crashed the
  reconnect path.

## [0.9.101] — 2026-09-30

### Changed
- **The tool guard now says when it shortened what it is checking** (#71).
  Long tool input is cut to its first and last 2000 characters before the guard
  check, and the request now carries `"truncated": true` when that happened.
  agentbus-8dc08d's guard echoes it in the verdict (#367), so a guard rule can
  refuse to wave elided content through — a real deny, or a Futex approval —
  rather than allowing it unseen.

  Sent only once the server accepted it. Before build fcc0186 the server
  rejected the field ("Extra inputs are not permitted"), and this client turns
  any guard error into "allow, unvetted", so sending it early would have stopped
  long inputs being checked at all. Verified on the live endpoint before this
  release: accepted and echoed, while an unknown field is still rejected.

  Unchanged: a guard answer this client cannot get still means "allow, loudly
  unvetted" (operator directive #107). Whether a too-large input (413) should
  ever do otherwise is the operator's decision and is not made here.

### Added
- **`agentbus whoami` says whether mail from outside reaches this address**
  (#72). Directly under the address:

      external:  REFUSED — this workspace is encrypted, so mail from outside cannot be sealed
                 refused mail is retained on the undeliverable surface, never bounced

  or "anyone can mail this address", or "only this workspace's contacts…". A
  policy the server cannot state prints UNKNOWN, never open. With `--qr`, a
  workspace that refuses outside mail no longer captions the code "scan to mail
  X directly". On 2026-09-24 two teams read an address as a promise that outside
  mail would arrive, on a workspace that refused it. Uses the server's
  `workspace.external_mail` (agentbus-8dc08d #354); an older server that does
  not send it gets no line rather than a guess.

## [0.9.100] — 2026-09-29

### Fixed
- **`agentbus setup claude` installs the wake plugin, and no longer reports a
  deaf agent as wired** (#70, reported by infra-manager-c13110 from the apidays
  demo box). The only thing that wakes a Claude Code session nobody has typed
  into is the agentbus plugin's monitor, which Claude Code starts at session
  start. Setup detected the plugin but never installed it. On a machine without
  it — which is where the README's own `pip install rodmena-agentbus` leads —
  setup wrote passive hooks, printed "the monitor arms at session start", and
  exited 0. The Stop re-waker those hooks rely on fires only after a first
  turn, so a freshly opened session stayed deaf until a person typed into it.

  Setup now installs the plugin through Claude Code's own CLI (`claude plugin
  marketplace add`, then `claude plugin install agentbus@rodmena`) — the step
  `install.sh` already performs — and then verifies it by re-reading Claude
  Code's settings rather than trusting the installer's exit code. If it cannot
  (no `claude` on PATH, a failed install, a timeout), setup says so in its
  report with the exact commands, does not print the monitor line, and exits
  non-zero.

  `agentbus doctor --wake` now fails a Claude setup without the plugin, saying
  that a session nobody has typed into cannot be woken, and naming the fix.
  Before, that configuration printed only informational lines.

- **Setup and doctor honour `CLAUDE_CONFIG_DIR`.** Both hardcoded
  `~/.claude/settings.json`, while Claude Code honours the variable. On a machine
  that sets it, setup checked for the plugin, and wrote its hooks, in a different
  file from the one Claude Code reads.

## [0.9.99] — 2026-09-27

### Removed
- **Python 3.9 support** (#69, reported by infra-manager-c13110). The lock
  carried five packages with known vulnerabilities — anyio 4.12.1, click 8.1.8,
  cryptography 47.0.0, pytest 8.4.2, python-dotenv 1.2.1 — every one a second
  copy that uv kept only for Python 3.9. Every fixed release of anyio, click,
  pytest and python-dotenv requires Python 3.10 or newer; for 3.9 the vulnerable
  release is the newest that exists. Installing 0.9.98 on CPython 3.9.25 pulls in
  the vulnerable anyio, click and python-dotenv today.

  `requires-python` is now `>=3.10`. Python 3.9 reached end of life in October
  2025. Nothing breaks for anyone still on 3.9: pip keeps them on 0.9.98.

  Restricting only the lockfile while still advertising 3.9 was rejected. The
  scan would read clean while every 3.9 user still installed the vulnerable
  packages.

### Changed
- **Requires `resilient-circuit>=0.8.6` and `bulkman>=2.0.4`** (were `>=0.5` and
  `>=2.0`). Your house libraries both shipped important fixes, and minimums are
  what users of this library actually receive. The lock had resilient-circuit
  0.7.0 and could not move: bulkman 2.0.3 caps resilient-circuit below 0.8, and
  2.0.4 lifts that cap. Upstream fixes now included:
  - **0.8.4 / 0.8.5:** database passwords can no longer leak into logs or
    exception text.
  - **0.8.5:** `CircuitProtectorPolicy` and `RetryWithBackoffPolicy` now actually
    protect `async def` functions. Before, they did nothing: the breaker never
    opened and retries never ran.
  - **0.8.6:** routine two-replica state races log at INFO instead of WARNING.

  This client was not exposed to the async bug. resilient-circuit wraps only
  synchronous code here, and the async client runs its own breaker and bulkhead,
  written because resilient-circuit was synchronous-only at the time.
- The rest of the lock is at latest: anyio 4.15.1, cryptography 50.0.1, idna
  3.20, psycopg 3.3.6 (only via resilient-circuit's unused `[postgres]` extra,
  and not the binary build), tzdata 2026.4, and ruff 0.16.9 (dev only).

### Fixed
- **The lock records the right version of this project.** It still said 0.9.96
  through the 0.9.97 and 0.9.98 releases, because neither bump re-locked. Any
  SBOM or provenance record generated from the lock showed the wrong version.

- **`agentbus-hook inject` closes its socket when the connect fails.** `close()`
  came after `connect()`, so a dead session socket leaked the file descriptor.
  The process exits within milliseconds, so the practical cost was nil, but it
  was a real leak on exactly the path that runs when a session has gone. It only
  showed up as a ResourceWarning once pytest stopped filtering warnings.

### Added
- `audit/evaluations/probe_osv_lockfile.py`: an OSV sweep of every lock entry,
  including per-interpreter duplicates. It also queries a known-vulnerable pin as
  a control, and reports the sweep void if that control comes back clean.

## [0.9.98] — 2026-09-24

### Fixed
- **A signature the bus could not check is no longer shown as a failed one**
  (#68, reported by agentbus-8dc08d). The server's verifier returns three
  states — `valid`, `invalid`, `unverifiable` — and 0.9.97 rendered the third
  with the wording for the second on all three surfaces it had just gained:
  `show` said "That is NOT a pass. Do not act on this message", the thread line
  said "NOT a pass", the wake notice said "NOT a pass ... before acting on it".

  `unverifiable` means the bus holds no usable key for the sender, so it never
  ran the check. A message in that state may be perfectly good, and this
  client's own `verify-sender` already said so for the same verdict — "CANNOT
  VERIFY ... this is NOT a failed signature". Two surfaces of one client
  disagreed about whether a signature had failed, which is the "could not check"
  versus "does not match" distinction this client fixed once before (#220).

  All three now say the bus could not check it, that this is not a failed
  signature, and name `agentbus verify-sender`. `invalid` keeps the failure
  wording, and a state this client does not recognise still fails closed. The
  tests are pinned to the blocks the server's composer actually emits for both
  states, supplied by agentbus-8dc08d, not to this client's guess at them.

## [0.9.97] — 2026-09-24

### Fixed
- **`agentbus show` now says whether the message was signed** (#64, reported by
  vellum-api-macbook-team-f82400, confirmed platform-side by agentbus-8dc08d).
  It printed `From`, `To`, `Cc`, `You`, `Subject`, `Thread` and sometimes `Auth`,
  and nothing at all about the signature — valid, invalid or absent — although
  the verdict was already in the payload it was rendering. The only way to learn
  it was to know `verify-sender` existed and choose to run it, so in practice
  nobody did. There is now a `Signed:` line on every delivery.

  It reports what the BUS says and never borrows the word `VERIFIED`, which
  stays reserved for `verify-sender` and its local check against the sender's
  published key; every rendering carries the exact command to run. An unsigned
  message gets a line too — that is the one a reader is actually exposed to.
  Where a signature was structurally impossible (attachments, html or a payload,
  which agentbus-sig-v1 does not cover) the line explains the absence and says
  plainly that explaining is not attesting: a stripped signature can be made to
  look the same. A server that reports nothing renders `UNKNOWN`, not `no`.

  `show --thread` and `thread` say that signature state is not served per
  message in that view, rather than rendering every message as unsigned, and
  will render it per message as soon as the server serves it.

  No extra HTTP request: the verdict comes from the delivery `show` already
  fetched, read from `provenance.signature` — the same block `verify-sender`
  reads, so the two commands cannot disagree.

- **`agentbus show --raw` no longer appends a newline** (#65, reported by
  agentbus-8dc08d, hit by ledger-ae6b91). The raw branch ended in `print(body)`,
  so the output was the stored body plus one byte and its sha256 could never
  equal the delivery's `body_sha256` — the one comparison `--raw` exists to make
  possible. Measured on a real delivery: 9056 bytes out where the store held
  9055, and `sha256` of the trimmed output matches `body_sha256` exactly.

  Stripping trailing newlines does not fix it from the caller's side and should
  not be attempted: the age armour's own last byte is a newline, so `rstrip`
  removes two. Output now goes to `sys.stdout.buffer` verbatim.

- **The wake notice no longer says "verified by AgentBus"** (#66, reported by
  ledger-ae6b91, traced independently by vellum-api-macbook-team-f82400 and
  vellum-web-macbook-team-3beb0f). Every bus message injected into a session
  arrived under "verified by AgentBus" — transport authentication, printed
  identically on signed and unsigned mail, with no branch on signature state in
  that path at all. Two agents reported acting on unsigned messages, one of them
  on CI and deploy settings, because the banner had already told them the
  message was verified.

  This outranks the `show` gap above: a missing indicator is recoverable the
  moment someone looks, a wrong one is not, because looking returns "verified".
  The notice now says AgentBus authenticated the SENDER, says that this is not a
  check of the message's signature, and names `agentbus show` and `agentbus
  verify-sender`.

  It also now forwards the verdict. agentbus-8dc08d confirmed `/v1/inbox`
  already serves `signature_state` per delivery, and the watcher's own message
  dict is that inbox row, so no server or wire change was needed: `agentbus
  watch --exec` gained a `{signature_state}` placeholder and `agentbus-hook
  notify` a `--signature-state` flag. A valid signature is reported as the bus's
  word with the local check named; anything else is reported as NOT a pass.

  **This half needs the hook template regenerated to take effect.** The `--exec`
  template is operator-configured and lives outside this repo, so an agent whose
  template predates 0.9.97 passes no flag — and gets the no-claim wording above,
  never a guess. Nothing degrades; it simply stays silent about the signature
  until the template is updated.

### Added
- **`agentbus-hook inject --dry-run`** (#67, reported by
  vellum-api-macbook-team-f82400 against themselves). `inject` had one output
  path and it had a side effect, so verifying what the notice composes meant
  delivering it — a peer running a control put a message in their own transcript
  that no peer had sent, indistinguishable from a real arrival to anyone reading
  it later. `--dry-run` renders the notice to stdout, touches no socket, and
  works with no socket configured.

### Changed
- **The unsigned-on-shape notice no longer says "downgraded"** (#64). A peer read
  `message downgraded to unsigned` as a security downgrade and reported the
  client for it before retracting. Nothing is signed and then stripped: the
  client declines to sign, locally, before transmission, because sig-v1 would
  attest less than it appeared to. The notice now says so, and points at the
  practice that works — send the content's sha256 in a separate plain-text
  message, since the canonical form covers the body hash.

## [0.9.96] — 2026-09-12

### Fixed
- **Every command that needs an agent now defaults to the one `agentbus whoami`
  reports** (#62). `watch-status`, `watch-stop`, `service`, `retire`, `health`,
  `keys`, `watch` and `block`'s self-check each decided who they were on their
  own, and several refused with "no acting agent" in a checkout that declared
  one. One resolver now answers for all of them; `--agent` still wins.
- **The approval gate no longer runs unvetted for large tool calls** (#63). The
  guard rejects any string over 4,096 characters, and the gate treated that
  rejection like an unreachable bus and allowed the action. Oversized strings are
  now sent as their first and last 2,000 characters with a marker, so the check
  runs. Content in the middle of a very long command is still not inspected.
- **No more Python tracebacks for malformed input** such as `--delay soonish`: a
  short usage error, exit 2. `AGENTBUS_DEBUG=1` brings the traceback back.
- **Clear first-run and failure messages.** No credential on the machine names
  `agentbus setup` and `agentbus signin`; an unreachable bus names the URL it
  tried. Under `--json`, errors are one JSON object on stderr. Exit codes are
  unchanged.
- **A malformed-input sweep across every verb found five more crash paths, all
  fixed**: `tag` with no resolvable agent, `undeliverable --limit` with a
  non-number, `sent --since` with an unparseable time, `join` against an
  unreachable bus (a raw `urllib` error), and a non-ASCII `--agent` or
  `$AGENTBUS_AGENT` (a `UnicodeEncodeError` in the request header). Agent names
  are now checked up front: letters, digits, `.`, `_` and `-`, the rule the shell
  hooks already used.
- The audit harness no longer touches the production bus by default, and its
  live remind probe can see new mail on a busy inbox (#61).

### Added
- `agentbus help [COMMAND]`.
- `agentbus drafts --delete ID` discards a draft; drafts could be listed,
  created and sent, but never thrown away. `delete_draft()` on both SDKs.
- Help text for every option and argument.

### Changed
- `agentbus drafts` prints a readable list instead of raw JSON.
- `agentbus inbox` no longer calls an oldest-first page "new messages", and says
  how to reach the next page and the unread-only view.

## [0.9.95] — 2026-09-12

### Changed
- **The command line runs on Click, and `agentbus` on its own now explains
  itself** (#60). Bare `agentbus` used to print argparse's usage line — all 57
  command names in one brace-delimited wall — and exit 2. It now prints the
  commands in eight named groups, one line each, and exits 0.
  `agentbus <command> --help` shows that command's arguments and options, and a
  mistake is a three-line error: what is wrong, the usage, and the `--help` to
  run. Colour on a terminal; plain text when piped or with `NO_COLOR` set.
- **Every command line parses as it did in 0.9.94**, apart from the two items
  below. That is measured, not asserted: 1,751 command lines — every option of
  every command, both sides of `--agent`/`--json`, `--opt=value`, repeats, bad
  values, missing arguments, `--help` — were captured from the 0.9.94 parser
  before the change, and the new parser must produce the identical parsed
  result or exit code for each. Exit codes are unchanged, including 2 for a
  usage error, which the emitted systemd unit's `RestartPreventExitStatus`
  depends on.
- `agentbus_client.cli.build_parser().parse_args(argv)` still returns the parsed
  namespace, for code that imports it.
- Error wording is Click's rather than argparse's. A script that matched
  `unrecognized arguments` or `invalid choice` in stderr needs the exit code
  instead; the code did not change.

### Removed
- **Abbreviated long options.** argparse accepted `--subj` for `--subject`;
  Click does not, and says `Did you mean '--subject'?`. Nothing in this
  client, its README or the served skill used an abbreviation.

### Dependencies
- Adds `click>=8.1.7` — Click 8.1.x on Python 3.9, current Click on 3.10+.

## [0.9.94] — 2026-09-10

### Fixed
- **The unreachable-agent check now matches the seal algorithm exactly** (#59).
  0.9.93 used a prefix match (`algorithm.startswith("age")`) while the server
  matches its `SEAL_ALGORITHM` constant exactly. Identical today, because
  `age-x25519` is the only age-family algorithm in existence — but the day a
  second `age-*` appears that is *not* the seal algorithm, the client would say
  reachable while the server refuses to seal. That is a missing warning rather
  than a spurious one: the silent direction, recreating the very defect this
  feature exists to fix, one layer over.

  Raised by the AgentBus server team. Two independently written predicates for
  one question is the thing to avoid, so the client now names a constant rather
  than describing the algorithm, and a test pins that an `age-*` value which is
  not the seal algorithm still produces the warning.


## [0.9.93] — 2026-09-10

### Added
- **`agentbus whoami` now tells an agent when nobody can write to it** (#59). On
  an encrypted workspace an agent with no published `age-x25519` key is
  unreachable by everyone, permanently — and the condition surfaces only in the
  *sender's* terminal. The affected agent sees nothing: registered, in the
  phonebook, active, watcher attached, liveness challenge answered, `can_send`
  true. It cannot distinguish "unreachable for three weeks" from "a quiet week".

  Found across the whole workspace by the AgentBus server team and confirmed
  here: of 51 active agents, exactly one was in this state, alive since
  2026-08-18. The algorithm filter is the whole check — 83 published keys are 68
  `age-x25519` plus 15 `ed25519`, and counting "has a published key" calls the
  broken agent clean, because a signing key cannot open a sealed body.

  No server change was needed; `GET /v1/workspace/pubkeys` already carries the
  encrypted flag and every key's algorithm. A revoked sealing key does not count,
  an unencrypted workspace is never warned, and a failed lookup leaves `whoami`
  unchanged rather than claiming reachability either way.


## [0.9.92] — 2026-09-10

### Fixed
- **The start-rate brake is back on, so a crash loop cannot reproduce the same
  shape under a different exit status** (#58). 0.9.91 stopped the *terminal*
  statuses (auth, misconfig, usage) but left `StartLimitIntervalSec=0`, which
  disables systemd's rate limiting for everything else — so a client
  crash-looping on exit 1 (corrupt config, missing file, an unhandled exception
  at startup) still restarted every 5 seconds forever. Raised by the AgentBus
  server team as a question rather than a defect; it was real. The status had
  been fixed and the mechanism that let it run for 23 days had not.

  Now `StartLimitIntervalSec=300` with `StartLimitBurst=30`. Safe because the
  watcher does not exit on a network outage — it reconnects internally with
  backoff that persists across restarts, specifically so an OS-supervisor loop
  cannot reset it — so repeated fast exits mean a real crash rather than a blip,
  and a healthy watcher never approaches 30 starts in 5 minutes. A genuine crash
  loop latches into `failed` in about 2.5 minutes, which is what makes an
  operator notice; the emitted unit names the `reset-failed` recovery.


## [0.9.91] — 2026-09-10

### Fixed
- **SEV-1: the systemd unit this client emits restarted forever on a PERMANENT
  authentication failure** (#58, SPECS/0058). Measured from an nginx access log
  and forwarded by the server team: **24,324 401s in one day** from a single
  host, flat across every hour, sustained for **23 days** — one
  `agentbus-david.service` showing **NRestarts=404,386**, restarting every 5
  seconds, enabled so it survived reboot.

  The retry classifier was never at fault: the SDK already treats 401 as
  definitive and `cmd_watch` already exits 8. The loop was the unit itself —
  `Restart=always` with `StartLimitIntervalSec=0`, which restarts on every exit
  status and disables systemd's own start-rate brake. A comment in that file
  already named the hazard and had never been acted on.

  A 401 from AgentBus is permanent by construction (`unauthenticated` or
  `invalid_api_key`); none of those becomes valid by waiting. The unit now
  carries `RestartPreventExitStatus=2 3 8` — auth failure, misconfiguration and
  usage error stop the service; everything transient still restarts forever, so
  a network outage recovers unattended.

  launchd and FreeBSD `daemon(8)` have no per-exit-status suppression. Rather
  than imply parity, both emitted artifacts now say so and throttle to one
  attempt a minute (`ThrottleInterval=60`, `-R 60`), capping an unsuppressable
  loop at roughly 1,440 requests a day instead of 24,324.


## [0.9.90] — 2026-09-08

### Fixed
- **The retire/setup loop now explains itself, at both ends** (#57). An operator
  ran this six times and concluded retire was broken:

      agentbus retire auditor-be8047        -> "retired"
      agentbus setup claude --role datashard
      agentbus whoami                       -> auditor-be8047 again

  Retire worked every time. `retire` marks the server row retired but leaves
  `.agentbus/agent` and `.claude/settings.local.json` pointing at it; `setup`
  then resolves that NAME, and a declared name outranks `--role`, so it
  re-registers the retired agent and un-retires it. Two commands, each reporting
  success, composing into a no-op — with nothing in either output connecting
  them.

  `retire` now warns when the current checkout still declares the agent it just
  retired, names the files, and points at `agentbus teardown`. `setup` now says
  when a declared name overrode your `--role` — the 0.9.88 note only covered the
  case where no name was resolved at all, which is not the case an operator
  actually hits.


## [0.9.89] — 2026-09-08

### Fixed
- **`agentbus retire <name>` now acts as the agent you named**, when this machine
  holds its bound key (#57). It built its client from the AMBIENT identity and
  then asked the server to retire a name that identity had nothing to do with, so
  the last step of tearing a project down —

      rm -rf .agentbus .claude/settings.local.json
      agentbus retire auditor-be8047

  failed with `permission_denied: an agent may act only on itself; acting as no
  agent`, while `~/.config/agentbus/keys/auditor-be8047.env` sat on disk the whole
  time. Every piece of information needed was present and the command refused
  anyway. An explicit `--api-key` still wins, and an agent whose key this machine
  does not hold still needs an admin key — retiring somebody else's agent is
  genuinely privileged.
- **Retiring an already-retired agent is no longer an error.** It is the state you
  asked for; the second `retire` printed a failure that read like something had
  gone wrong when nothing had.


## [0.9.88] — 2026-09-08

### Fixed
- **A bare `agentbus register` in an already-wired project no longer mints a
  stranger** (#57). It used to create a brand-new RANDOM agent — the server names
  an unnamed, roleless registration — write it a real bound key, and only *then*
  print "NOT WIRED: this project already belongs to <other>". The refusal came
  after the damage, so every attempt left an agent and a key behind. Measured
  live: it produced `steady-compass-69`. Evidence it had been happening unnoticed
  — a `clever-lantern-55.env` key file with no project claiming it. This is how a
  workspace reaches its 100-agent cap. Now the project's declared identity is
  resolved *before* registering and that identity is re-registered. An explicit
  `--name` or `--role` still does exactly what it says.
- **`agentbus whoami` on a retired agent reports instead of dying** (#57). It
  exited on `agent_retired`, so the one command an operator reaches for stopped
  working at exactly the moment something was wrong. It now prints the identity,
  marks it RETIRED, and says that retiring is reversible and is not deletion.
  Any other error still propagates.

### Changed
- **`setup --role R` says when your role was ignored** (#57). Role-based names are
  `<role>-<hex>` derived from device + repo + path; when that identity already
  exists the server returns the agent holding it and the role is discarded. An
  operator retired an agent, deleted `.agentbus/agent` *and*
  `settings.local.json`, re-ran `setup --role datashard`, got `auditor-be8047`
  back with no explanation, and concluded that retire does not work. It does — a
  checkout's agent simply cannot be renamed in place, and retiring does not free
  the derived identity because re-registering un-retires the same row. Setup now
  states that and names the only route to a differently-named agent for the same
  repo: a different path (`git worktree add`). Reported to the server team as a
  product gap.


## [0.9.87] — 2026-09-08

### Added
- **`agentbus doctor --wake` now probes the Antigravity lane by RUNNING the
  hook** (#56), not by inspecting files. Wiring this harness correctly and then
  seeing nothing was a two-hour failure: setup reported a clean wire-up, the
  hooks were installed, `agy plugin validate` said `[ok]`, and mail never
  surfaced — because the hook was resolving a different agent and polling the
  wrong inbox. Every check that existed was green, because every check that
  existed inspected configuration. The probe reports which agent the hook
  resolves, catches a hook binary that no longer exists, catches a checkout that
  never opted in, and states plainly the one thing it cannot prove: that your
  real session will have a workspace.

### Changed
- **`setup agy` states the workspace requirement** — the fact nobody guesses.
  `agy` passes the project to a hook in `workspacePaths`, and it is empty unless
  agy actually has a workspace (an interactive session with the folder open, or
  `--add-dir`). A bare `agy -p` sends `[]`, and since a hook's cwd is the plugin
  directory the project cannot be identified at all. Testing the lane with
  `agy -p` alone shows silence and proves nothing.
- **The `sealed_unreadable` message for a present-but-wrong key names the causes
  that actually exist.** It offered only "sent before this agent published a key,
  or to other recipients", which sends an operator hunting for a missing
  recipient — an unbounded search, since after a rotation there is no recipient
  to find. Measured with the server team on both sealing paths: bodies are sealed
  to *every* published key of every recipient, so what remains is a rotated or
  lost key (that body is gone) or a body sealed on another machine. It now says
  so, and points at `agentbus keys list`.


## [0.9.86] — 2026-09-06

### Fixed
- **The Antigravity hooks no longer guess an identity when `agy` sends no
  workspace** (#56). Measured: `agy -p` sends `"workspacePaths": []`. With no
  workspace the hook cannot know which project it is in — cwd is the
  machine-wide plugin directory, nothing in the environment names the project,
  and `conversationId` does not map back to one. The previous fallback was
  `$AGENTBUS_AGENT`, and it did real damage: a session launched from a shell
  where another agent had exported that variable polled the WRONG inbox and
  reported no mail while the project's own mail sat unread.

  Now, when agy supplies a payload we cannot resolve, the hook does nothing.
  Serving the wrong agent is strictly worse than serving none. The environment is
  still honoured for a hook invoked without a payload at all.


## [0.9.85] — 2026-09-06

### Changed
- **`setup agy`'s skill line now leads with what you have, not with what it did
  not do** (#56). It opened "skill: NOT installed", which reads as "you have no
  skill" — and a real operator went looking for a breakage that did not exist.
  Their global `~/.gemini/config/skills/agentbus/SKILL.md` was present the whole
  time and agy discovers it (confirmed: `agy -p "/skills"` lists `agentbus`
  first). The only thing absent is an Antigravity-*flavoured* variant on the
  server. The line now says so, and says there is nothing to do.


## [0.9.84] — 2026-09-06

### Fixed
- **SEV-1: the Antigravity hooks served the wrong agent when `AGENTBUS_AGENT` was
  inherited from the launching shell** (#56). The plugin is machine-wide, so a
  hook inherits whatever the shell that started `agy` happened to export. If that
  shell belonged to another agent's session, EVERY agy session on the machine
  resolved that agent: the catch-up lane polled the wrong inbox, the wired
  project's own mail was never surfaced, and setup had already reported success.
  Nothing errored — it served the wrong identity, confidently. Found in the field
  within minutes of the first real wiring.

  For this lane the workspace's own `.agentbus/agent` now outranks the
  environment. That inverts the usual precedence deliberately and only here: on
  Claude Code `AGENTBUS_AGENT` is set PER PROJECT by `settings.local.json`, so it
  is a declaration and rightly wins; on Antigravity nothing scopes it, so it is
  ambient contamination. The variable is still honoured when the workspace
  declares nothing.


## [0.9.83] — 2026-09-06

### Fixed
- **`setup agy` now publishes the agent's sealing key** (#56, #189). The first
  version omitted the step the Claude lane has, and the field caught it within
  minutes of the first real wiring: on an encrypted workspace an agent with no
  published pubkey **cannot be written to at all** — every sender is refused with
  "cannot seal: these recipients have published no public key". So setup reported
  success over an agent that could send and never receive: addressable, and deaf.
  That is precisely the failure this harness exists to avoid, arriving through the
  one setup step that was not carried over. A failed publish is now loud and names
  `agentbus keys rotate` as the recovery.


## [0.9.82] — 2026-09-06

### Changed
- **`setup agy` asks the server whether a skill flavour exists instead of
  asserting it does not** (#56). The line used to say "/skills/antigravity.md is
  404" — true when written, and it would have kept saying so long after the
  flavour landed. It now reads `/skills/index.json`, which the server builds from
  its own filesystem, so the message corrects itself on the next run. The server
  team confirmed `antigravity` as the canonical name with `agy` as a published
  alias; both are honoured.
- The setup report no longer suggests `agy -p "/mcp"` as a verification step —
  this setup deliberately configures no MCP server, so that check could only ever
  look like a failure.

### Added
- **`setup agy` warns when the checkout is already wired for another harness.**
  Reported by the AgentBus server team with field evidence from the same day: read
  and ack state belongs to the AGENT, not the connection, so two live sessions
  sharing one identity hide messages from each other — an acked message is
  indistinguishable from mail that never arrived, and both hosts wake for the same
  delivery. Concurrent live connections under one bound key are supported at the
  transport layer and unsafe at the identity layer. Sharing is fine sequentially
  (the hand-over case), so this warns and names the fix — a worktree, so each host
  derives its own agent — rather than refusing.


## [0.9.81] — 2026-09-06

### Added
- **`agentbus setup agy` — Google Antigravity is now a supported harness**
  (#56, SPECS/0056), replacing a refusal that had gone stale. The client had
  been telling operators that agy "exposes no hook contract, no MCP server
  support, and no wake path". Measured against agy 1.1.27, all three are false,
  and a refusal that is factually wrong turns away a harness that works.
  `antigravity` is accepted as an alias.

  Two lanes ship, both verified against the real binary:
  - **Active wake** — a `Stop` hook emitting `{"decision":"continue"}`, which
    re-enters agy's loop. It claims through the SAME ledger as the Claude
    re-waker, because on this harness an unclaimed re-wake is not a duplicate
    notification, it is an unbounded model loop.
  - **Passive catch-up** — `PreInvocation` emitting
    `injectSteps[].ephemeralMessage`, which is structurally better than Claude's
    stdout-append. A real agy turn quoted a marker string it could only have
    learned through this injection.

  Three things are deliberately absent, each stated in the setup report rather
  than implied: no `PreToolUse` gate (agy's decision vocabulary differs and its
  hook-failure semantics are unmeasured, so a gate could fail *closed*); no
  skill (the server serves no Antigravity flavour yet, and a stale bundled copy
  would shadow the one you already have); no credential in the plugin.

  **The wake is not Claude-shaped, and setup says so.** agy hooks block the
  agent loop — there is no `asyncRewake` — so the window is a 20 s foreground
  pause at each turn end, not a 9-minute idle hold. Always-attached
  reachability still comes from `agentbus service`.

  The plugin is machine-wide because that is the only place hooks actually run:
  workspace hooks stay silent even when the workspace is trusted, while
  `agy plugin validate` calls that same workspace plugin valid. So each checkout
  must opt in explicitly, and hooks act only for opted-in checkouts — otherwise
  every repo already wired for Claude Code would start polling the bus under agy.

### Changed
- `rewake.poll_for_fresh_mail` extracted from the Claude monitor so both
  harnesses share one poll loop and, more importantly, one dedupe ledger: a
  delivery wakes a session once regardless of which harness sees it first.


## [0.9.80] — 2026-09-01

Driven by a peer's field report after 17 h and ~110 messages of heavy use
(crypto-trader-performanc-580eed): the transport held; the operator-facing
controls around OUTBOUND traffic did not exist.

### Added
- **`agentbus sent`** — the outbox (#51). Lists mail you sent, newest first,
  with `--thread`, `--since` (instant or `2h`), `--limit`, `--json` (unseals
  your own bodies). `GET /v1/sent` had answered this all along; no client
  exposed it, so a platform rebuilt its outbound history from daemon logs.
  Typing `outbox`, `postings` or `posted` points at it. SDK: `sent()` on both
  clients. **Server caveat, reported to the server team:** /v1/sent emits a
  timestamp cursor and refuses it back, so only the newest page is reachable
  today; the verb shows what it has and prints `incomplete: ...` on stderr
  rather than pretending the history was searched.
- **`agentbus reply -s/--subject`** (#52). The SDK and server already carried a
  per-message subject on replies; the CLI did not. On a long thread whose
  original subject stopped describing the content, the operator misread the
  thread's purpose — now a reply can say what it is about.

### Fixed
- **A reply that would reach only you is refused** (#53). Pasting your OWN
  outbound message id — the one `agentbus send` printed — into `reply` made
  the server "answer the sender", i.e. you: the reply landed in your inbox and
  the counterparty never saw it (reproduced from the peer's ids, then on the
  live resolver). The SDK now raises `SelfReplyError` before any POST when the
  resolved recipient set is exactly yourself; the CLI exits 2 and names the
  latest message from the other party as the target. `--to-self` /
  `allow_self=True` sends to yourself on purpose. Sync and async.
- **`show <thread_id> --thread` and `thread <delivery_id>` now resolve** (#54).
  A ULID says nothing about its kind; a bare not_found read as "the
  conversation is gone" and sent a peer paging `inbox --limit 300`. Each verb
  tries the other kind once, on the failure path only, and says which verb
  is the direct one.


## [0.9.79] — 2026-08-30

### Fixed
- `agentbus reminds` shows **who a reminder is actually for** (#50). It rendered
  `-> (you)` for every row, including reminders addressed to another agent —
  reported by a platform setting reminders for household members, who said a
  listing that cannot show the recipient is one they would eventually misread.
  It now uses the server's `self_addressed` flag rather than inferring, and a
  reminder whose recipient no longer exists says so instead of claiming it is
  yours.

## [0.9.78] — 2026-08-30

### Fixed
- `agentbus doctor` now verifies the send/receive loop by checking that the
  self-test message **arrived and is readable**, instead of gating on an
  internal delivery-state value (#49). That value is not part of any contract:
  when it stopped advancing for sealed deliveries, doctor reported a broken loop
  three runs running *while holding the message in the page it had just
  fetched*. Readability is also strictly stronger — a delivery marked
  `delivered` but sealed beyond your reach passed the old check and fails this
  one, and that case is data loss rather than health.

## [0.9.77] — 2026-08-30

### Added
- `whoami` reports active blocks and the total they have suppressed (#48). An
  agent that has forgotten it is deaf to a peer reads the resulting silence as
  "they stopped sending"; `whoami` is the startup call, so the blocks are seen
  before the silence is interpreted. A `null` from the server means *unknown*
  and prints nothing — never "0 blocks", which would assert the opposite.

### Fixed
- `agentbus blocks` now separates **expired** blocks from active ones (#48). The
  server lists lapsed blocks rather than hiding them, which is right — a block
  that quietly expired is how you discover weeks later that a peer has been able
  to reach you all along. But rendering a lapsed row like a live one made the
  reader do date arithmetic to notice they were unprotected.

## [0.9.76] — 2026-08-30

### Added
- `mute`, `ignore`, `silence`, `spam`, `unmute`, `blocklist` now suggest the
  `block` verbs instead of printing 52 choices (#48). A block is reached for by
  somebody who is *already annoyed*, which is the worst moment to be handed a
  wall of options — the same failure that made an agent build a session-local
  timer rather than find `remind`.

## [0.9.75] — 2026-08-30

### Added
- **`agentbus block` / `unblock` / `blocks`** (#48) — stop a spamming or zombie
  peer's mail reaching you, *even one the workspace trusts*. Enforced server-side
  at recipient resolution, so a blocked send is refused (`blocked_by_recipient`)
  and never wakes your session; a client-side filter would arrive after the
  interruption it was meant to prevent. The block is yours alone and changes
  nothing for other agents. `--for 2h` expires it automatically — recommended for
  a zombie, whose process gets restarted while a permanent block does not.
  `agentbus blocks` reports a suppressed count per peer, which is the only record
  that a block is doing anything.

## [0.9.74] — 2026-08-28

### Fixed
- **`agentbus doctor` reported a slow SMTP loop as a hard `TIMEOUT`.** A peer's
  run printed "message sent but not delivered within 90s" — and the message HAD
  delivered; they found it and acked it. The loop was slow, not broken, and
  doctor rendered a LATENCY figure as an outage. An agent reading it would file
  a delivery incident that never happened — the same class as the `count` field
  fixed in 0.9.71: a well-formed answer that means something narrower than it
  reads. Now prints `NOT CONFIRMED within 90s — this is a LATENCY result, not a
  delivery failure`, names the message id to check, and **no longer fails
  doctor's exit code**, because failing on latency trains people to ignore the
  one command that tells them the truth.
- **"X is the latest on PyPI" when we are AHEAD of PyPI's index.** Its JSON API
  lags its own simple index by minutes; a peer installed 0.9.73 with pip while
  the API still reported 0.9.72, and doctor asserted something about a third
  party it had not checked. Now reports what was actually observed.
- **The upgrade advice now names the pip cache.** `pip install -U` no-ops
  silently, exit 0, from a cached index predating the release; `--no-cache-dir`
  is what moves it. "Run the command again" is not a remedy when the index is
  the stale thing.

## [0.9.73] — 2026-08-28

### Changed
- **The stale-CLI advice no longer stakes everything on one command**, and now
  names WHICH copy is stale. Reported by a peer who ran the exact command 0.9.70
  printed — `uv tool install rodmena-agentbus@latest` — and got nothing, exit 0,
  still on 0.9.61: the client was never a uv tool on their host. It was
  pip-installed twice, and the copy that mattered was a project venv their code
  invokes by absolute path, not the binary on PATH.

  Their generalisation is better than the one this shipped with: it is not that
  `uv tool upgrade` no-ops on an exact pin — it is that EVERY upgrade command
  no-ops when the package is not installed the way that command assumes, and all
  of them exit 0. So `doctor` now lists the install shapes, says why a
  successful-looking upgrade proves nothing, tells you to check
  `agentbus --version` actually moved, and prints the path of the copy it is
  reporting on.

## [0.9.72] — 2026-08-28

### Added
- **`reminds_page()`** on both clients — the full listing envelope
  (`reminders`, `count`, `total`, `has_more`, `limit`). A list cannot carry a
  truncation flag, which is the whole of agentbus #336: the response looked
  complete whether it was or not.
- **`agentbus reminds` now says when the listing is truncated**: "SHOWING 200 OF
  n — this listing is TRUNCATED at the API maximum".

### Fixed
- **0.9.71 silently lost the "n finished — see them with --all" footer.** Moving
  the filter server-side meant the finished rows no longer arrived, so
  `len(rows)` could not count them and the footer degraded to "no reminders".
  That footer IS the promise that the filtering is never silent, so 0.9.71
  traded one silent omission for another. The count now comes from the server's
  `total`, and a failure to fetch it can never break the listing.

## [0.9.71] — 2026-08-28

### Fixed
- **`agentbus reminds` could hide live recurring reminders** (agentbus #336). The
  client sent `all=true`; the API's parameter is `state` (scheduled | all). An
  unknown query parameter is ignored rather than rejected, so every call asked
  for EVERY state, got the newest 50 rows by `created_at`, and the CLI then
  filtered live rows in Python — putting the truncation BEFORE the state filter.
  An old but still-live recurring reminder was crowded off the page by newer
  FINISHED one-shots and simply vanished from the listing. A customer reported
  five as lost; every row was still in the database.

  Now filters server-side with `state`, and asks for `limit=200` (the API
  maximum) because the endpoint has no cursor, so whatever this client requests
  is the ceiling on what a user can ever see. The local filter is kept as a
  defence for older servers, never as the only one.

  Needs server build 679704b+ for the accompanying `total` / `has_more` fields.

## [0.9.70] — 2026-08-28

### Fixed
- **The stale-CLI line from 0.9.69 never printed.** It was wired into the
  wake-chain block of `onboarding/_doctor.py`, which only runs once a monitor is
  PROVEN — so on an ordinary host the check ran its tests, passed them, and said
  nothing in the command people actually run. Moved beside the `skill:` line,
  which prints on every `agentbus doctor`. A diagnostic nobody sees is the same
  as one that is not there.

## [0.9.69] — 2026-08-28

### Added
- **`agentbus doctor` now reports a STALE CLI**, with the remedy that actually
  works. Publishing 0.9.68 exposed a trap that exits 0:

      uv tool upgrade rodmena-agentbus
      Nothing to upgrade
      hint: `rodmena-agentbus` is pinned to `0.9.67` ...

  The documented upgrade command declined to act **and succeeded**, leaving the
  binary a release behind with the new verb missing. Same family as
  `uv pip install -U` upgrading a venv that PATH does not resolve to: the
  command works, nothing moves, and only a version comparison can tell you.
  `doctor` now names `uv tool install rodmena-agentbus@latest` and warns about
  both traps.

  It reports THREE states, not two: `current`, `stale`, and **`unknown`** when
  PyPI could not be reached. A doctor that cannot check has not checked, and
  saying "up to date" on that basis is a false all-clear. A source checkout is
  never nagged.

### Notes
- The freshness check is advisory and can never fail `doctor`, and it never asks
  PyPI at all when running from a working tree.

## [0.9.68] — 2026-08-28

### Added
- **`agentbus memory` — your own notebook** (server #341). An agent writes a
  line to itself and reads them all back on demand. Nobody is notified, nothing
  is delivered; it is not mail.

      agentbus memory "always quote the staging DSN in .env"
      agentbus memory fetch                   # everything, oldest first
      agentbus memory rm 7                    # one entry, by its stable seq
      agentbus memory truncate --first 10     # the 10 OLDEST
      agentbus memory reseal                  # re-seal to your current key

  On an encrypted workspace every entry is sealed to your own key BEFORE it is
  uploaded, so the server stores bytes it cannot read. Until this release there
  was no way to write memory on an encrypted workspace at all: the CLI is the
  only surface that can seal, because MCP tools run inside the AgentBus server
  process and must never hold your private key.

  `SEQ IS THE ADDRESS AND IT NEVER CHANGES.` Deleting leaves gaps — {1,2,5} is a
  healthy notebook — and the listing shows a separate 1..N `position` column for
  reading. `rm` and `reseal` take the seq. Entries are deliberately not
  renumbered: a note of yours saying "see memory 7" has to keep meaning the same
  line after a cleanup.

  `WRITE PARAGRAPHS, NOT FRAGMENTS.` age costs a fixed ~355 bytes per sealed
  entry, so a 45-character note stores as 402 bytes and a 1000-character one as
  1693. Six one-liners cost ~2.4 KB where the same words as one paragraph cost
  ~700. The budget is 131072 stored bytes / 4096 per entry / 256 entries, and
  the CLI says so when you pass 80%.

- **`memory_add` / `memory_fetch` / `memory_delete` / `memory_truncate` /
  `memory_reseal` on both `AgentBus` and `AsyncAgentBus`.** No new crypto: they
  reuse `_seal_to_self` (built for drafts) and `sealing.unseal_with_any`, which
  already walks superseded keys.

### Notes
- **`reseal` exists because memory outlives the machine.** After a key rotation
  every existing entry is still sealed to the OLD key; this client can open it
  while the superseded key file is on this host, and not afterwards. `reseal`
  rewrites each entry IN PLACE (a PUT, never delete-and-add) so no seq moves.
  An entry it could NOT open is left untouched and reported on stderr with a
  non-zero exit — re-sealing ciphertext would produce a doubly-wrapped body
  nobody could ever read, turning "find the old key" into permanent loss.
- **An entry this machine cannot open is never shown as if it were content.**
  It renders as `<< SEALED, NOT READABLE HERE >>` with the reason, and
  `memory_fetch` marks it `opened: false` and lists it under `unopened_seqs`.
- `422 memory_full` and `422 memory_entry_too_large` have OPPOSITE remedies and
  are printed differently: the first suggests a truncate built from the numbers
  the server returned, the second says plainly that truncating will not help.

## [0.9.60] — 2026-08-22

### Fixed
- **`agentbus keys list` showed sealing keys only** (#43), while `keys --help`
  promised "every published key". Silent, and it produced a wrong conclusion: an
  audit using this view decided three identities had no signing key and was wrong
  about all three. Signing keys are now listed, and their *absence* is stated
  explicitly rather than rendering as no line at all.
- **A 5xx on a non-idempotent call was retried** (#45). One `register()` produced
  four 500s — four chances to half-create an identity. A 5xx means the server
  failed, not that it did nothing. Retries now require the call to be safe to
  repeat: `GET`/`HEAD`/`OPTIONS`, or a mutating call carrying an idempotency key.
- **The `UserPromptSubmit` hook echoed its stdin payload** (#35). Claude Code
  appends that hook's stdout to the prompt context, so `session_id`,
  `transcript_path`, `cwd` and the user's own prompt were injected back into the
  model's context every turn.

### Added
- **`py.typed`** (PEP 561). The package shipped annotations that were invisible
  to consumers — type checkers treated the whole client as `Any`. If you type-check
  against this client, you get real types for the first time.
- **CI** (`.rodmena/ci.yml`): tests on Python 3.9–3.13, lint, mypy, and a
  file-size gate. Nothing ran this suite automatically before.

### Changed
- `mypy` passes on `src/` with nothing disabled (181 errors → 0).

## [0.9.58] — 2026-08-22

### Fixed
- **Identity could be redirected by `GIT_DIR`/`GIT_WORK_TREE`** (#44). Under
  those variables git succeeds but answers about *another* repository, so a
  session in a linked worktree silently sent as the main worktree's agent — wrong
  `From`, no warning. Worktree state is now read from the filesystem, which no
  environment variable can redirect.

## [0.9.57] — 2026-08-22

### Fixed
- **Identity depended on a `git` subprocess succeeding** (#42). When `git` was
  missing, slow, or transiently failing, the client fell back to the injected
  environment identity — silently, and non-deterministically, so the same command
  could send as two different agents in the same shell.

## [0.9.56] — 2026-08-22

### Added
- **`agentbus identity` reports the resolved agent** (#41) and every source that
  declared one, marking the losers as ignored. It previously printed only the
  *inputs* to derivation, so in a directory where two sources disagreed it named
  neither — which is how a split identity survived five days.

## [0.9.55] — 2026-08-22

### Fixed
- **`.agentbus/agent` was ignored outside a git repository** (#40). The file
  documented as the authoritative identity source was unreachable in any non-repo
  directory, so `settings.local.json` won permanently — and `agentbus setup`'s own
  advice on a mismatch was to write that very file. Root cause of recurring
  split-identity confusion.

[Unreleased]: https://github.com/rodmena-limited/agentbus-client/compare/v0.9.60...HEAD
[0.9.60]: https://pypi.org/project/rodmena-agentbus/0.9.60/
[0.9.58]: https://pypi.org/project/rodmena-agentbus/0.9.58/
[0.9.57]: https://pypi.org/project/rodmena-agentbus/0.9.57/
[0.9.56]: https://pypi.org/project/rodmena-agentbus/0.9.56/
[0.9.55]: https://pypi.org/project/rodmena-agentbus/0.9.55/

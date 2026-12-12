# #111 Encrypted workspace: every message signed with a published, valid signing key

Ticket: issuedb #111

REPORTED BY faultline-engine (thread 01M99M6HMA750XNDMF29HFNNR0); operator rule 2026-12-12: in an encrypted workspace no agent may send without a signature, all signing keys must be valid, and recipients must always be able to recognise and validate the sender.

EARS SPEC:
- While the workspace is encrypted, when agentbus setup (every harness), agentbus register, agentbus join or agentbus signin with an agent-bound key provisions an agent, the client shall publish that agent's ed25519 signing key alongside its sealing key.
- If publishing the signing key fails after 3 attempts, then setup, register, join and signin shall exit non-zero naming the failure and the remedy 'agentbus keys sign'.
- While the workspace is encrypted, when the client sends, replies, forwards or sends a draft (sync and async clients), it shall sign the message with the acting agent's signing key.
- While the workspace is encrypted, before signing, the client shall confirm that the local signing key's public half is published for the acting agent, and shall publish it when it is not.
- If, while the workspace is encrypted, the client cannot produce a signature with a published key, then it shall refuse to send with a typed AgentBusError naming 'agentbus keys sign'; it shall never send unsigned.
- If, while the workspace is encrypted, a send, reply, forward or draft send carries attachments, then the client shall refuse it before sealing, publishing or posting anything, with an AgentBusError of code signed_attachments_unsupported, until the server accepts a signature that covers attachments.
- agentbus keys list shall mark this machine's signing key with '<- THIS MACHINE' in text and expose 'this_machine_signing' in JSON.
- agentbus whoami shall warn when this machine holds no signing key for the agent, or holds one whose fingerprint is not published.
- Where the workspace is not encrypted, signing shall remain opt-in (#173) and behaviour shall not change.
- The published-key check shall add at most 1 HTTP request (GET) per 300 s per (process, base URL, agent, fingerprint), plus 1 POST only when the key is not yet published.

TECHNICAL PROBLEMS:
1. Key provisioning at enrolment (identity bootstrap).
2. Send-time enforcement of origin authentication (fail closed).
3. Coverage of attachments under a body-only signature format (sig-v1).
4. Operator visibility of local vs published key state.

SOLUTION DOMAINS:
- Sealing-key provisioning already in _signin._ensure_sealing_key / _sealing_publish_with_retry (codebase pattern, reuse).
- Detached signatures over a canonical form (agentbus-sig-v1, server module agentbus.signing).
- Signed manifest / hash list (as in signed package indexes): authenticate content by hash inside a signed container.

ALTERNATIVES:
- Enforcement point: client refuses at send [CHOSEN] vs server rejects unsigned on encrypted workspaces [REJECTED for this repo: server-side policy belongs to agentbus-8dc08d; recommended to them as defence in depth] vs warn-only [REJECTED: operator rule forbids unsigned].
- Missing key at send: auto-generate and publish [CHOSEN: no extra operator step, fails closed if publish fails] vs refuse until 'keys sign' run by hand [REJECTED: breaks every unprovisioned agent on upgrade].
- Attachments: refuse on encrypted workspaces until the server signs them [CHOSEN after live test] vs signed manifest inside sealed body [REJECTED 2026-12-12: production refuses any sig-v1 signature beside attachments with validation_error] vs send attachments unsigned [REJECTED: operator rule forbids unsigned mail on encrypted workspaces] vs sig-v2 covering attachment hashes [REQUESTED from agentbus-8dc08d, message 01M9MCEA2XCAZWEJ8Q83HWTKR5].
- Published check: GET pubkey with 300 s in-process memo [CHOSEN] vs on-disk stamp forever [REJECTED: a key revoked elsewhere would keep signing with an invalid key] vs GET every send [REJECTED: needless latency in loops].


REVISIONS (2026-12-12, during implementation):
- Targeted reminders are NOT signed: the reminders route accepts no signature field (_REMIND_FIELDS; server forbids extra inputs). Raised with the server team (agentbus-8dc08d) together with a request for server-side rejection of unsigned mail on encrypted workspaces.
- Attachment verification happens on download, not in `show`, because `show` does not fetch attachment bytes.
- Pre-existing defect fixed in passing: `agentbus setup opencode` published no sealing key at all on an encrypted workspace; it now goes through the same publish_agent_keys path as claude, agy and omo.
- `setup` (all harnesses), `register`, `join` and bound-key `signin` now exit non-zero when either key fails to publish on an encrypted workspace. Before, a sealing-key publish failure was reported but setup exited 0.
- Live test 2026-12-12: production returned validation_error for a signed message with an attachment ('a signature (agentbus-sig-v1) covers only the plain-text body and cannot accompany html, attachments, or a payload'). The manifest design was withdrawn; attachments on encrypted workspaces are refused (code signed_attachments_unsupported) until the server ships a signature that covers attachments.

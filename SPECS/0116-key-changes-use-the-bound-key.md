# 0116 Key changes use the agent's bound key

Ticket: issuedb #116. Server side: agentbus #447, live from build ba565eb (message 01M9MFFW21M7355XRSE00G9E7D).

EARS SPEC:
- When the client publishes or revokes a key for agent A (keys sign, keys rotate, keys revoke, the send-path signing-key publish in the sync and async clients) and keys/A.env holds a key different from the client's own, the client shall send that request with the key from keys/A.env.
- When the client's own key is the bound key, or no keys/A.env exists, the client shall send the request with its own key.
- If the server answers 403 to a key change made without a bound key, then the client shall raise code key_change_needs_bound_key naming keys/A.env, agentbus setup and agentbus signin.
- If the server answers 403 to a key change made with the bound key, then the client shall raise the server's error unchanged.
- Reads of published keys shall keep using the client's own key.

TECHNICAL PROBLEMS:
1. Choosing the credential for a privileged write separately from the session credential.

SOLUTION DOMAINS:
- Per-request bearer override on the existing client (codebase pattern: _headers builds Authorization).
- Bound-key lookup: onboarding._identity._agent_key (existing, traversal-safe).

ALTERNATIVES:
- Per-request bearer on the same client [CHOSEN]: same transport, resilience layer and test doubles.
- A second AgentBus built from the bound key [REJECTED]: bypasses the caller's transport and mocks, second connection pool, second breaker accounting.
- Leave it to the operator to export the bound key [REJECTED]: the send path refuses sends with signing_unavailable on a second machine, which 0.9.112 would ship.

## Verification

- tests/test_key_changes_use_the_bound_key.py: 9 tests. With bearer_for disabled, 6 fail; the 3 that pass are the no-bound-key, same-key and bound-key-refused cases.
- Live on production, workspace rodmena-test-02, throwaway agent bkprobe-9e9a76 (retired, local key files deleted):
  - 0.9.111 `keys sign` under the operator key (044c83028eaf37f5) with a fresh signing key: 403 permission_denied, exit 3.
  - This build, same setup: published cb957c222d03d24b, exit 0. The server lists it with added_by_bound_key true and added_by_key_id eaa395c0701bca38 (the bound key).
  - This build with keys/bkprobe-9e9a76.env moved away: code key_change_needs_bound_key, exit 3; the attempted key 23c6bd5b2e092c5a is not published.

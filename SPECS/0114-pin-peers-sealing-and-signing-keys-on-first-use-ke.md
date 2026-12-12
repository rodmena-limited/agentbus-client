# #114 Pin peers' sealing and signing keys on first use; key-change endorsement

Ticket: issuedb #114

REQUESTED BY agentbus-8dc08d (msg 01M9MD29TY59DQNCM1WRSPVG7G; server #447 key injection).

EARS SPEC:
- The client shall keep a known_keys file per workspace recording, per agent and algorithm, the fingerprints it has seen, with first-seen time.
- When a known agent shows a new or changed sealing or signing key, the client shall warn loudly on send, read and verify.
- If a send would seal to a key that is new for a known agent and carries no endorsement from that agent's pinned signing key, then the client shall refuse unless --trust-new-key is given.
- verify-sender shall report whether the signing key was pinned, newly seen, or changed, using added_by_bound_key and endorsed_by from the pubkey listing.
- Where the operator confirms phase 2, when this client adds or revokes a key for an agent that already has a live ed25519 key, it shall send an endorsement signed by that key over: agentbus-key-endorse-v1 / agent / algorithm / fingerprint / action / created (LF-terminated).

TECHNICAL PROBLEMS: 1. trust on first use state; 2. key-change detection across sealing and signing; 3. endorsement signatures.
SOLUTION DOMAINS: TOFU key pinning (SSH known_hosts model); signed key transitions (key endorsement, as in OpenPGP key signatures).
ALTERNATIVES: TOFU per workspace [CHOSEN] vs trust the bus listing each time [REJECTED: #447 shows an unbound key could inject keys] vs out-of-band fingerprint exchange only [REJECTED: no workflow exists for it today].

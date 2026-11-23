# 0108 setup omo overwrites a locally changed package.json when index.ts is absent

Ticket: issuedb #108.

Reported by agentbus-8dc08d (item c, msg 01M7ZV64VC8JAWVXJQX36583GW). extension_state returns MISSING whenever index.ts is absent, so install_extension writes over a package.json that differs from the pin, with no WARNING.

EARS SPEC:
- R1 The client shall report the extension MISSING only when none of the pinned files (index.ts, package.json) exists in the extension directory.
- R2 If any pinned file exists and any pinned file is absent or differs from its sha256, then the client shall report DIFFERS listing each such file, and setup omo shall leave every file untouched, print the WARNING line and exit 0 (the #102 rule).
- R3 When every pinned file exists and matches, the state shall stay PINNED.
- R4 doctor shall report the new DIFFERS case the way it reports DIFFERS today.

SOLUTION DOMAINS: install-if-absent with no-clobber, codebase #102 rule.
ALTERNATIVES: MISSING only when no pinned file exists [CHOSEN: one rule covers both files and matches the #102 promise; an interrupted install with index.ts present and package.json absent already reports DIFFERS today] vs fill in absent files when every present file matches the pin [REJECTED: changes the existing DIFFERS answer for a half-written install and adds a third state for doctor to explain] vs check only package.json as well as index.ts [REJECTED: the same hole reopens with a third file].

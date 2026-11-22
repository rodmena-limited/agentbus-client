# 0107 watch-check calls a plain watcher session_monitor when the agent name ends in a uuid

Ticket: issuedb #107.

Reported by agentbus-8dc08d (item b, msg 01M7ZV64VC8JAWVXJQX36583GW). _registration_holder decides by a uuid suffix on the state key alone, so {agent}-watch-<ws>-build-<uuid>.json.pid is reported as session_monitor and plugin 0.6.35 refuses to start beside it.

EARS SPEC:
- R1 The client shall report a registration as session_monitor only when its state name, after removing the '{agent}-' prefix and '.pid', is exactly 'monitor-{agent}-<uuid>.json' for the agent being checked, with session set to that uuid.
- R2 If the state name is anything else (watch-<ws>-{agent}.json for any agent name, including one ending in a uuid, monitor-{agent}.json, (legacy)), then the client shall report kind watch and session null.
- R3 The text output and exit codes 0 and 4 of watch-check shall be unchanged.

SOLUTION DOMAINS: exact match on the naming contract the plugin writes (monitor-${agent}-${sid}.json, seen in the installed plugin 2026-11-22); codebase _watch_omo.
ALTERNATIVES: match the full monitor-{agent}-<uuid> shape with the agent known [CHOSEN: the agent name is known at the call site, so the uuid can only be the session part] vs strip the agent name from the end before looking for a uuid [REJECTED: still guesses from position; a watch state for agent x whose workspace is named like a uuid would match] vs record the kind in the pidfile [REJECTED: needs a pidfile format change and does not cover running watchers].

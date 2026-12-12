# #112 Client side of agent rename (server #444/#445)

Ticket: issuedb #112

REPORTED BY agentbus-8dc08d (thread 01M9M9FKS37NT67M3PFS18DATW). Server build 6784949.

EARS SPEC:
- When a register response carries role_ignored {requested, kept}, setup and register shall print it and suggest 'agentbus rename <new>' instead of the git-worktree advice.
- When the operator runs 'agentbus rename <new> [--agent <old>]', the client shall POST /v1/agents/{old}/rename {new_name}, then rewrite the local wiring for the new name: .agentbus/agent, .claude/settings.local.json env.AGENTBUS_AGENT, the signin default agent, keys/<old>.env (moved to keys/<new>.env with AGENTBUS_AGENT=<new>), and the sealing and signing key files named after the agent; each file written to a temp path then renamed into place.
- When rename succeeds, the client shall stop a watcher running as the old name (by PID) and tell the operator to restart the session.
- If a previous rename stopped part way, then re-running 'agentbus rename <new>' shall complete the local moves (server answers renamed:false).
- If the server answers 409 name_taken, name_history_full or 422 validation_error, then rename shall exit non-zero, print the server's reason (and suggestion), and change no local file.
- When any request returns 409 agent_renamed, setup, watch, send and the hooks shall print the current name and the command that points the checkout at it, and shall not report a bus outage.
- When a send, reply or forward response carries renamed {from,to} (or a list), the CLI shall print a one-line notice naming the new name. (Read paths such as show: deferred; only send responses were confirmed to carry the field.)
- If the acting agent was not named with --agent and it differs from the agent this checkout declares, then 'agentbus rename' shall refuse with exit 2 before any request and change no file. (Added 2026-12-12 after a live check inherited AGENTBUS_AGENT and renamed the wrong agent.)
- After rename, a message sealed to the agent before the rename shall still open, and a message signed before the rename shall still verify.

TECHNICAL PROBLEMS: 1. remote rename + local multi-file move with crash-safe convergence; 2. typed error for a renamed identity across surfaces; 3. advisory fields in responses.
SOLUTION DOMAINS: idempotent server op + local atomic rename (write temp, os.replace), existing _atomic_write helper; typed errors in client/errors.py; PID-based watcher stop (existing watch-stop).
ALTERNATIVES: move key files [CHOSEN: keeps the one sealing identity so old mail opens] vs re-run setup under new name [REJECTED: mints second key and second sealing key, old mail stranded — the server team's measured workaround]; journal file for convergence [REJECTED: server renamed:false + idempotent local moves already converge].

NOT MOVED by rename: watcher state files (cursor, rewake ledger); a restarted watcher starts with fresh state. Harness configs (opencode.json mcp entry, agy plugin) carry the bound key, which keeps its value and is rebound server-side, so they need no rewrite.

# 0119 — The stdout fallback carries the full arrival notice

Ticket: issuedb #119. Status: client released in 0.9.117; plugin 0.6.37 awaiting publish (claude-plugins-marketplace PR #1). Follows #118.

REQUESTED BY the operator (2026-12-15), follow-on to #118.

EARS SPEC:
- Where agentbus-hook inject is given --full-stdout, when no session socket is configured, inject shall read the delivery, check its signature on this machine and print the full #118 notice to stdout as one write.
- Where --full-stdout is given, if the socket write fails after the delivery was read, then inject shall print the full notice to stdout in place of the one-line fallback.
- If reading fails or exceeds 10 s, then inject shall print the one-line notice plus one line saying why the body is missing.
- Without --full-stdout, inject shall behave as in 0.9.116.
- The plugin monitor (AgentBus repo) shall route arrivals through inject --full-stdout when the installed client offers the flag, with or without a session socket; with an older client it shall behave as today.

TECHNICAL PROBLEMS: 1. delivering a multi-line notice through a monitor's line-oriented stdout as one notification; 2. not losing the wake when the read fails.
SOLUTION DOMAINS: Claude Code monitor stdout batching (lines within 200 ms form one notification); the #123 invariant (stdout fires unless the socket write completed).
ALTERNATIVES: opt-in flag feature-detected by the plugin [CHOSEN; an old plugin keeps today's behaviour] vs always print the full notice on fallback [REJECTED: an old monitor that never asked for it would change behaviour under it] vs plugin renders the notice itself in shell [REJECTED: duplicates the renderer in a second language].

## Revision 2026-12-15: body framing

A live run through a real Claude Code monitor showed that a multi-line stdout write arrives as one notification, but the display strips leading whitespace, drops blank lines and shows `<`, `>` and `&` as HTML entities. The #118 four-space body indent was lost on that path, and a body line reading `End of body.` showed at column 0 like the notice's own line.

Revised requirement: the notice shall mark every body line with `| ` and an empty body line with `|`, on both the socket and the stdout path. `| ` was chosen over `> ` because `>` is shown as `&gt;`.

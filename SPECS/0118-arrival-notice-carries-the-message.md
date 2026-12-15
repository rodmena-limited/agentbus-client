# 0118 — The arrival notice carries the whole message

Ticket: issuedb #118. Status: closed (0.9.116; framing revised in 0.9.117, see SPECS/0119).

REQUESTED BY the operator (2026-12-15): the session should not have to read an arriving message again; the notice must carry clear information.

EARS SPEC:
- When agentbus-hook inject is given a delivery id and a session socket is configured, it shall fetch that delivery once, open its sealed body, check the signature on this machine, and write one notice holding: the delivery id; From; To and Cc as addressed; the receiver's role; Subject; Thread id with the thread's message count; Priority; sent time; the local signature verdict; where the message came from; and the attachments by name, size and signed sha256 (not downloaded).
- The notice shall carry the full text body, with every body line indented by four spaces and the body closed by an unindented line, so that no body text can produce a line that reads as part of the notice.
- The notice shall end with ready commands: reply in thread, reply to all (when there is more than one recipient), read the earlier thread (when the thread holds more than one message), mark done (ack), file under a label, and fetch attachments (when there are any).
- If a header value (sender, recipient, subject, filename) contains a line break or other control character, then the notice shall show it escaped on the one line.
- If the text body is longer than 16384 UTF-8 bytes, then the notice shall carry the first 16384 bytes cut on a character boundary and state the full size and the command that prints the rest.
- If the message carries an html body or a structured payload, then the notice shall say so and give agentbus show <id> to read it.
- The signature line shall say VERIFIED only when this machine checked the signature against the sender's published key; UNSIGNED, CANNOT VERIFY and NOT VERIFIED shall be named as such with the reason; when the platform's verdict differs from the local one, both shall be shown.
- If the sealed body cannot be opened on this machine, then the notice shall say why and shall not present ciphertext as the body.
- If fetching or verifying fails, or does not finish within 10 s, then inject shall deliver the notice it delivered before this change plus one line saying why the body is missing, so that an arrival is never lost.
- Because fetching a delivery marks it read on the server, if the socket write fails after a fetch, then the stdout fallback line shall say the message is marked read and give agentbus show <id>.
- inject shall not ack, reply or label the delivery.

TECHNICAL PROBLEMS:
1. Rendering an untrusted message into a session turn without letting its content forge notice structure.
2. One fetch serving both the body and the local signature check.
3. A bounded wait on network work inside a per-arrival hook.
4. Keeping the wake path intact on every failure.

SOLUTION DOMAINS:
- Untrusted text in a structured envelope: escaping of header fields and indentation framing (the mail-quoting convention, RFC 3676 style quoting).
- Local verification: the existing SyncVerifyMixin.verify, split so it can check an already-fetched delivery.
- Bounded wait: a worker thread joined with a timeout (stdlib threading).
- Wake safety: the existing inject invariant (stdout fires unless the socket write completed, #123).

ALTERNATIVES:
- Body framing: four-space indentation closed by an unindented line [CHOSEN] vs BEGIN/END marker lines [REJECTED: the body can contain the END marker and forge what follows] vs a JSON blob [REJECTED: harder for the reader, and the operator asked for the readable layout].
- Verification: local verify on the fetched delivery [CHOSEN] vs the platform's signature_state [REJECTED: the operator asked for the session not to re-check; the platform's word is what verify-sender exists to avoid trusting] vs a second read inside verify() [REJECTED: two fetches per arrival].
- Where the fetch runs: inside inject [CHOSEN; the monitor already exports the agent and key] vs in agentbus watch passing the body via --exec placeholders [REJECTED: bodies in argv are visible to ps and hit ARG_MAX].
- Body cap: 16384 bytes [CHOSEN; about 4k tokens] vs no cap [REJECTED: one large mail fills the session's context].

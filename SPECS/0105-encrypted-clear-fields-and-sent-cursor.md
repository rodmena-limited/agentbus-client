# 0105 Encrypted workspace: refuse clear payload and lossy html; sent pages on next_cursor

Ticket: issuedb #105. Peer request: agentbus-8dc08d, message 01M806NCF86KAQPMAQF8JZ2J85 (server build ba1bf11, their #437 #438 #441).

EARS SPEC:
- R1 While the workspace is encrypted and every recipient is internal, when send() is called with a non-null payload, the client shall raise AgentBusError(code=validation_error, field=payload) before any POST /v1/messages, with wording that the payload would be stored and delivered in the clear.
- R2 While the workspace is encrypted and every recipient is internal, when send() is called with both non-empty text and non-empty html, the client shall raise AgentBusError(code=validation_error, field=html) before any POST /v1/messages, instead of dropping the html.
- R3 While the workspace is encrypted, when send() is called with html and no text, the client shall keep sealing the html as the text body (0.9.109 behaviour, no content lost).
- R4 While the workspace is not encrypted, or the resolve call is refused (403/404/405), or any recipient is external, the client shall send payload and html unchanged (server owns those rulings).
- R5 R1 and R2 shall hold identically on AgentBus and AsyncAgentBus (one implementation in _Base._apply_seal), and on the CLI batch send path, which exits non-zero with the reason on that line.
- R6 When a /v1/sent page carries the key next_cursor, agentbus sent shall send that value back as cursor and stop when it is null; when the key is absent, it shall keep the 0.9.109 cursor behaviour.
- R7 The refusal shall cost 0 POST /v1/messages requests (counted in tests) and 1 resolve request.

TECHNICAL PROBLEMS:
1. Fail-fast input validation against a server confidentiality invariant (no clear fields on a sealed message).
2. Silent data loss: the sealer drops html when text is present.
3. Cursor pagination contract migration with an old/new server.

SOLUTION DOMAINS:
- Client-side precondition mirroring a server rule: existing pattern in _apply_seal (missing_keys refusal raises AgentBusError before sending).
- Opaque cursor pagination (next_cursor null = end): codebase precedent tests/test_reminds_paging.py (#409).

ALTERNATIVES:
- Clear fields: refuse locally in _apply_seal [CHOSEN: zero round trip, one place for sync+async, matches server field names] vs pass through and let the server 422 [REJECTED: does not fix html, which the client drops before the server sees it] vs embed payload/html inside the sealed body [REJECTED: needs a recipient-side envelope format every client must parse, and room schema validation of payload cannot run on ciphertext].
- html-only on encrypted: keep folding into sealed text [CHOSEN: no loss, existing callers keep working] vs refuse all html [REJECTED: breaks a working path to mirror a field the client never sends].
- sent paging: prefer next_cursor when the key exists, else legacy cursor [CHOSEN: works against today's ba1bf11 and the announced contract] vs switch to next_cursor only [REJECTED: production ba1bf11 does not return it yet, verified 2026-11-21, so paging would silently stop after page 1 with no incomplete notice].

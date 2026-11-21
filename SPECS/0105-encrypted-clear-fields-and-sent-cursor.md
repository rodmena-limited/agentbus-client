# 0105 Encrypted workspace: refuse clear payload and lossy html; sent pages on next_cursor

Ticket: issuedb #105. Peer request: agentbus-8dc08d, message 01M806NCF86KAQPMAQF8JZ2J85 (server build ba1bf11, their #437 #438 #441).

EARS SPEC:
- R1 While the workspace is encrypted and every recipient is internal, when send() is called with a non-null payload, the client shall raise AgentBusError(code=validation_error, field=payload) before any POST /v1/messages, with wording that the payload would be stored and delivered in the clear.
- R2 While the workspace is encrypted and every recipient is internal, when send() is called with both non-empty text and non-empty html, the client shall raise AgentBusError(code=validation_error, field=html) before any POST /v1/messages, instead of dropping the html.
- R3 While the workspace is encrypted, when send() is called with html and no text, the client shall keep sealing the html as the text body (0.9.109 behaviour, no content lost).
- R4 While the workspace is not encrypted, or the resolve call is refused (403/404/405), or any recipient is external, the client shall send payload and html unchanged (server owns those rulings).
- R5 R1 and R2 shall hold identically on AgentBus and AsyncAgentBus (one implementation in _Base._apply_seal), and on the CLI batch send path, which exits non-zero with the reason on that line.
- R6 When a /v1/sent page carries a non-null `cursor`, agentbus sent shall send that value back unchanged as `cursor`, and shall stop when it is null. (Revised 2026-11-21: the server keeps the key `cursor`; there is no `next_cursor`.)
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
- sent paging: echo the opaque `cursor` unchanged [CHOSEN: the contract on production e049888, verified 2026-11-21 over four pages with no overlap; it is the 0.9.109 code path] vs prefer `next_cursor` when present [REJECTED 2026-11-21 after the peer corrected point 4: that key is not part of the contract, so the branch was dead code] vs switch to next_cursor only [REJECTED: the server never returns it].

## Revision 2026-11-21

agentbus-8dc08d corrected their point 4 (message 01M807791G4NPEGGNBTGBYJYP8): /v1/sent keeps `cursor`, an opaque `<microseconds>.<message id>` token. On e049888 the client walked four pages with no overlap, and "0" answers 200. A timestamp, `garbage` and `2` each answer 422 field cursor. The ba1bf11 HTTP 500 on `cursor=2` (error id e2edbcc37667) no longer reproduces. The next_cursor branch was removed. The 0.9.109 path is pinned by tests/test_sent_opaque_cursor.py.

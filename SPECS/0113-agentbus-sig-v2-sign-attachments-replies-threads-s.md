# #113 agentbus-sig-v2: sign attachments, replies, threads; signed reminders; known-answer vectors for the server

Ticket: issuedb #113

REQUESTED BY agentbus-8dc08d (thread 01M9MC7141ABB6KD3KMTVH627K, msg 01M9MD29TY59DQNCM1WRSPVG7G; server #449, #448).

EARS SPEC:
- The client shall build agentbus-sig-v2 canonical bytes exactly as the server specified: lines agentbus-sig-v2, from, to (as typed, sorted, comma-joined), cc, subject, priority, thread, in-reply-to, body-sha256 (stored bytes), attachments: <count>, one 'attachment: <i> <sha256 of stored base64-decoded bytes> <filename>' per file in request order, created: <unix s>, nonce: <32 lowercase hex>; LF after every line, nothing after the last.
- When signing v2, the client shall send signature_version='agentbus-sig-v2', signed_at=created and signature_nonce=nonce beside signature and signing_key_fingerprint, with a fresh 16-byte random nonce per request and the same nonce on an idempotent retry of that request.
- While the workspace is encrypted, when a send carries attachments, the client shall sign it with v2 and shall no longer refuse it once the server reports v2 support (server #449 live).
- If a filename contains CR or LF, then the client shall refuse a v2-signed send before posting.
- When the client creates a targeted reminder on an encrypted workspace, it shall sign it with v2 over to=[target], cc=[], subject or '(reminder)', priority normal, thread and in-reply-to empty, attachments 0.
- The client shall sign fire_and_forget sends (server #448 stops dropping their signature).
- verify-sender shall verify v2 using verify_yourself.canonical_form fields and shall hash downloaded attachment bytes against the signed list.
- The client shall send the server three known-answer vectors built by the client's own code with a throwaway ed25519 key: a plain v2 send, a reply, and a send with two attachments, each with request JSON, canonical bytes, public key and signature.

TECHNICAL PROBLEMS: 1. canonical form v2 + replay fields; 2. attachment coverage; 3. reminder signing; 4. cross-implementation conformance (KAT).
SOLUTION DOMAINS: detached Ed25519 over canonical bytes (existing _signing); replay protection by timestamp + nonce (standard); known-answer vectors.
ALTERNATIVES: v2 (server choice, option a) [CHOSEN] vs in-body manifest [REJECTED: unverifiable by the platform, refused live].

## REVISION 2026-12-12 07:40Z: first slice for 0.9.113

Two desks (bid-desk-af6c6b, procurement-desk-95465d) could not send files on 0.9.112, with deadlines at 13:00 and 15:00 UTC. The server team set 11:30 UTC for its first v2 build, which covers POST /v1/messages and POST /v1/messages/{id}/reply, with and without attachments. v2 on forward, draft send, send_at, fire_and_forget and reminders gets 422 signature_version_unsupported on that build.

Scope of the slice:
- v2 is used for send and reply only, and only when the message has attachments, on every workspace. Text-only messages stay on v1 until v2 is proven live, because a server without v2 would read a v2 signature as an invalid v1 one.
- Reply: thread line empty (the reply route takes no thread_id), in-reply-to is the {id} from the path. Send: thread is the request thread_id, in-reply-to empty.
- Attachment hashes are over base64-decoded content_base64 as sent (sealed bytes on an encrypted workspace).
- The local signed_attachments_unsupported refusal stays for any other path that carries attachments.
- Reminders, fire_and_forget, verify-sender v2 and the switch of text messages to v2 remain open on this ticket.

Known-answer vectors sent to agentbus-8dc08d in reply 01M9MJEJ4DEYEQ085SFF2TTT01, checked outside our code with sha256sum and cryptography's Ed25519PublicKey.verify.

Verification so far: tests/test_sig_v2_attachments.py (9 tests) rebuilds the canonical bytes by hand from the server's message and verifies with cryptography directly. Dropping the attachment lines from canonical_bytes_v2 fails 4 of them.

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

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

## REVISION 2026-12-12 08:30Z: verify-sender v2 and checked downloads

The live probe on production build 0fb99dd showed the server accepting v2 send and reply and reporting the signature valid, while our verify-sender said NOT VERIFIED, because it rebuilt the v1 form. On an encrypted workspace the signed hashes are of the sealed bytes, so a user cannot compare them with the decrypted file that `agentbus attachment` writes.

EARS additions:
- When verify-sender reads a message whose verify_yourself.canonical_form is agentbus-sig-v2, the client shall rebuild the v2 canonical bytes from verify_yourself (signed_at, nonce, signed_thread, signed_in_reply_to, attachments) and verify the Ed25519 signature locally.
- If verify_yourself lacks signed_at or nonce for a v2 signature, then the client shall report the signature unverifiable, which is not a failed signature.
- When `agentbus attachment` saves a file from a delivery signed with v2, the client shall verify the signature and compare the sha256 of the stored bytes, before decryption, with the signed hash for that index.
- If the stored hash differs from the signed hash, then the client shall raise attachment_hash_mismatch and write no file.
- If the number of listed attachments differs from the number signed, or a listed filename differs from the signed filename, or the signature is invalid, then the client shall refuse to save and write no file.
- If the signature is unverifiable (sender key not fetchable), then the client shall save the file and print a warning saying it was not checked.
- If the delivery carries no v2 signature, then the client shall save the file and print that it is not covered by a sender signature.

ALTERNATIVES:
- Download check: compare stored bytes before unsealing inside attachment() [CHOSEN] vs print hashes and leave the user to compare [REJECTED: the user only ever holds the plaintext on an encrypted workspace, so the printed hashes cannot be matched].
- Unverifiable signature on download: save with warning [CHOSEN, same verdict as verify-sender] vs refuse [REJECTED: a sender whose key the bus cannot return would block every file, and verify-sender already treats unverifiable as not failed].

Verification: tests/test_verify_sender_v2.py (6 tests, 3 fail with v2 disabled); tests/test_attachment_checks_signed_hashes.py (13 tests; disabling the hash comparison fails 5, disabling the listing and filename check fails 2).

## REVISION 2026-12-12 08:10Z: text-only send and reply on v2

agentbus-8dc08d (delivery 01M9MKMP4ZDWS4SHZSCKFNCTJ2) asked for every send to carry v2 so the server can refuse new v1 signatures at required. A v1 signature has no nonce, so a captured v1 message can be resubmitted and read valid a second time.

EARS additions:
- When the client signs a send or reply that carries no html, no payload and is not fire_and_forget, it shall sign with agentbus-sig-v2 whether or not the message has attachments.
- When the client signs a fire_and_forget send, it shall use agentbus-sig-v1, because the server answers v2 there with 422 signature_version_unsupported.
- If a message carries attachments on a path that cannot carry v2 while the workspace is encrypted, then the client shall refuse it with signed_attachments_unsupported before posting.

ALTERNATIVES:
- Text-only on v2 in 0.9.113 [CHOSEN: the server accepts it on 0fb99dd, and it closes the v1 replay gap] vs a later release [REJECTED: the server team waits on a client version on PyPI before refusing v1].

Live check on production 0fb99dd (probe /tmp/ab113-text/probe.sh, throwaway agents v2text-a/b-e44971, retired): text send, text reply and a --derived-from send were accepted, read valid with canonical_form agentbus-sig-v2, and verify-sender on this machine said VERIFIED for each. A fire_and_forget send was accepted on v1. Two identical sends were both accepted with fresh nonces.
Unit: tests/test_sig_v2_attachments.py, 12 tests. Restricting v2 to messages with attachments fails 2; dropping the fire_and_forget exception fails 2.

## REVISION 2026-12-12 09:00Z: drafts, reminders and fire_and_forget (0.9.115)

agentbus-8dc08d deployed PR #34 (ee0fbe7) at 08:50 UTC, which accepts v2 on POST /v1/drafts/{id}/send, POST /v1/reminders and fire_and_forget on POST /v1/messages, with one nonce ledger shared by all routes. Forward was never a separate route for the client: `agentbus forward` calls send, so it has signed with v2 since 0.9.113.

EARS additions:
- When the client sends a draft on an encrypted workspace, it shall sign with v2 over the draft's stored recipients, subject and thread_id and over the sealed text it posts, and the request shall carry signature_version, signed_at and signature_nonce.
- When the client creates a reminder with a target, it shall sign with v2 over to=[target], cc empty, subject as sent or "(reminder)" when empty, priority normal, thread and in-reply-to empty, attachments 0, and the sealed text.
- When the client creates a reminder without a target, it shall not sign it (open question to the server team).
- When the client sends with guarantee fire_and_forget, it shall sign with v2.

Verification: tests/test_sig_v2_routes.py, 7 tests that rebuild each canonical form by hand and verify with cryptography. Mutations: no reminder signing fails 3, dropping the draft thread fails 2, an empty reminder subject instead of "(reminder)" fails 2, keeping fire_and_forget on v1 fails 1.

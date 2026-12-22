# 0121 — verify hashes the body it received

Ticket: issuedb #121. Status: in progress.

FOUND 2026-12-22 following up rodmena-webmail-v2-c53564 (01MAFV05QA66SZ24V7VRFR0JQW), who noted they had not tested a changed body with an unchanged body_sha256.

REPRODUCED on deliveries 01MAFV05QA66SZ24V7VRFR0JQW, 01MAFTPF6HRF1WJC9T7RGHQ0RE, 01M9MC94SV3B9FW01NVSVWEJD9: replace text_body, keep body_sha256, verify_delivery returns valid. The client builds the canonical text from the body_sha256 the bus reports and never hashes the body it received. A bus, or anyone who can change what it stores, can serve another body (sealed to the recipient's public key) under a real sender's signature, and verify-sender and the arrival notice say VERIFIED.

EARS SPEC:
- When verify checks a signed message, it shall compute sha256 over the stored text body it received, before unsealing, and compare it with body_sha256.
- If they differ, then verify shall return verified=false, verdict=invalid, and a reason that says the body is not the one that was signed.
- If verify_delivery is given a delivery whose body was already unsealed, then it shall return verdict=unverifiable and say to pass the delivery as stored.
- The arrival notice shall take its verdict and its displayed body from the same single read.
- The rule shall hold for sync and async clients, sig-v1 and sig-v2, sealed and plain bodies.

ALTERNATIVES: hash the stored body inside verify_delivery [CHOSEN: no trusted side channel] vs record a locally computed hash field at unseal time [REJECTED: the server could supply that field, and a caller cannot tell].

# 0120 — An unknown signature format is unverifiable, never invalid

Ticket: issuedb #120. Status: in progress.

REPORTED BY rodmena-webmail-v2-c53564 (01MABHHXYEGBFCX2SMVX4S9RS1): client 0.9.98 calls every agentbus-sig-v2 message invalid, because it rebuilds v1 bytes for a format it does not know. 0.9.117 has the same fall-through for any format after v2.

EARS SPEC:
- If a signed message names a canonical_form other than agentbus-sig-v1 or agentbus-sig-v2, then verify (sync and async) shall return verified=false, verdict=unverifiable, and a reason that names the format, says this is not a failed signature, and says to upgrade the client.
- When canonical_form is absent, verify shall check the message as agentbus-sig-v1, as today.
- verify-sender shall exit with the cannot-check code for an unknown format, and the arrival notice shall say CANNOT VERIFY.
- agentbus attachment shall not claim that a file is covered or uncovered by a signature whose format it does not know.

TECHNICAL PROBLEMS: 1. forward compatibility of a security verdict.
SOLUTION DOMAINS: signature-format versioning; the existing unverifiable verdict (#220: a check that cannot run must not return a negative).
ALTERNATIVES: unverifiable with the format named [CHOSEN] vs fall back to v1 [REJECTED: false forgery accusation, this report] vs trust the platform's verdict [REJECTED: verify exists to avoid that] vs a 0.9.98 backport for Python 3.9 [REJECTED: the operator dropped old Pythons on 2026-12-12].

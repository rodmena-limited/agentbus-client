# #117 Signing-key check rides over a bus deploy

REQUESTED BY agentbus-8dc08d (delivery 01M9MNC77E4ETR0GRDQ4E2SW0C). On 2026-12-12 between 07:57:32 and 07:57:53 UTC a server deploy left the proxy with no upstream. The pubkey lookup got 503 "no healthy upstream" and the client refused the send. Server #454 will keep serving through deploys. Until then the client waits.

EARS SPEC:
- When the signing-key lookup (GET /v1/agents/{agent}/pubkey?algorithm=ed25519) fails with 502, 503 or 504 or gets no answer, the client shall retry it until it succeeds or 30 s (AGENTBUS_SIGNING_LOOKUP_WAIT) have passed since the first attempt.
- While retrying, the client shall wait the server's Retry-After (header or body retry_after) when present, else 2, 4, 8, 8 ... s, and never past the budget.
- If the lookup has not succeeded when the budget is spent, then the client shall refuse the send with signing_unavailable and post nothing.
- If the lookup fails with any other status (401, 403, 429, other 4xx and 5xx), then the client shall not retry. 404 keeps meaning no keys are published.
- When the lookup succeeds after a retry, the client shall carry on with the send.
- When the client starts waiting, it shall print one line to stderr naming the agent, the failure and the budget.
- The sync and async clients shall behave the same.

TECHNICAL PROBLEMS:
1. Bounded retry of one idempotent read across a short outage.
2. Interaction with the process-wide SDK breaker, which opens after 5 failed retry sequences for 30 s and then fails fast with TransportError.
3. Honouring Retry-After.

SOLUTION DOMAINS: retry with capped exponential backoff and a wall-clock deadline; Retry-After per RFC 9110 section 10.2.3.

ALTERNATIVES:
- Deadline loop around the lookup only [CHOSEN] vs raising AGENTBUS_SDK_MAX_RETRIES for every call [REJECTED: lengthens every call, and does not honour Retry-After] vs a second resilient-circuit RetryWithBackoff policy [REJECTED: it counts attempts, not time, and breaker-open fast failures would spend the attempts in milliseconds].
- Retry TransportError too [CHOSEN: breaker-open and connection resets during a deploy surface as TransportError] vs only 5xx [REJECTED: once the breaker opens the loop would stop short of a 20 s restart].

VERIFICATION:
- tests/test_signing_lookup_rides_a_deploy.py, 12 tests with a fake clock and the SDK resilience layer off: recovers after 503, 502, 504 with waits 2, 4, 8; refuses at exactly 30 s after 6 lookups with nothing posted; budget 0 does not retry; Retry-After 5 waits 5; a connection reset is waited out; 401, 403, 429 and 500 are not retried; 404 publishes without waiting; the async client recovers and refuses the same way; with a 10 s budget the waits are 2, 4, 4.
- Mutations: retryable() always False fails 5 of 11; always True fails 5 of 11; ignoring Retry-After fails 1; not capping the last wait fails 1 of 12.
- Live: the real lookup against production succeeds (fingerprint 9efc595afffed758, 0.09 s). A read-only probe (/tmp/ab117-live/probe.py) runs the real lookup every 5 s for an hour to catch the next server deploy. A real deploy outage had not been observed when 0.9.114 was released.

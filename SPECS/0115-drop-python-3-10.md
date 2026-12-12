# 0115 Drop Python 3.10; unit tests stay off the network

Ticket: issuedb #115

## EARS spec

- The rodmena-agentbus package shall declare `requires-python >=3.11`.
- The CI test matrix in `.rodmena/ci.yml` shall run Python 3.11, 3.12, 3.13 and 3.14 and shall not submit a 3.10 job.
- The ruff `target-version` and mypy `python_version` shall be 3.11.
- If pip runs on Python 3.10, then it shall not resolve this release.
- If a unit test outside `tests/integration` resolves or connects to a host other than loopback, and it carries no `live_network` marker, then the test suite shall fail that test and name the host.
- While the unit suite runs with no route to agentbus.rodmena.co.uk, the SDK circuit breaker shall not open because of a unit test.

## Synthesis

Technical problems:
1. Packaging floor (PEP 440 `requires-python`) and the house CI matrix.
2. Test isolation from the network. The SDK circuit breaker is process-wide, so one test's real transport failures make later tests fail fast.

Solution domains:
- Packaging metadata and uv lock resolution.
- Test doubles at the socket layer (`socket.getaddrinfo`, `socket.socket.connect`, `connect_ex`) applied by an autouse pytest fixture.

Alternatives:
- Network guard at the socket layer [CHOSEN] covers httpx, urllib and asyncio in one place, DNS included.
- Guard at the httpx transport [REJECTED]: misses urllib (`cmd_join`) and anything that resolves names directly.
- Reset the circuit breaker between tests [REJECTED]: hides the leak. The failing test is then the one that made the call, and the host is named.
- Fail by raising only [REJECTED]: callers such as the watch startup catch `Exception`, so the attempt is recorded and the test fails at teardown.

## Cause

Pipeline 9167 (0.9.112, 11c6b1f) failed 7, 7 and 39 tests on 3.11, 3.12 and 3.14 with "SDK circuit breaker is OPEN". CI containers have no route to the bus. Tests changed for #111 called `GET /v1/workspace/pubkeys` on agentbus.rodmena.co.uk (agy setup) and bus.example.com (join). An older test called `https://fake/v1/whoami` (watch exit codes). On a machine with network the first two succeeded, so the local matrix stayed green.

## Verification

- Guard against the three test files at HEAD: agy 5 errors (agentbus.rodmena.co.uk:443), join 4 errors (bus.example.com:443, agentbus.rodmena.co.uk:443), watcher 2 errors (fake:443).
- Same files after the fix: 61 passed.

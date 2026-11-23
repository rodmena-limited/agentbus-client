# 0110 show, thread and the signature line treat a withheld payload as no payload

Ticket: issuedb #110.

agentbus-8dc08d, msg 01M80WGXYEDGJ3ZW5DYP1GQ1B9: from server build d4b9693 (#439) a row whose payload is nested too deeply reads payload null with payload_omitted = "depth". The client decides on payload is not None in cli/_read.py _print_content, cli/_threads.py and cli/_sigline.py, so a withheld payload reads as no payload. That breaks the durable spec null_is_absence_not_default.

EARS SPEC:
- R1 When a delivery or thread message has payload null and a non-empty payload_omitted, agentbus show shall print a payload line naming the server's reason, and shall not print a payload body.
- R2 Under the same condition, agentbus thread shall say the message carries a structured payload the server withheld, with the reason.
- R3 Under the same condition, the signature line's list of unsigned content shall include the withheld payload, because it was part of the message the signature does not cover.
- R4 When payload is null and payload_omitted is absent or null, all three shall print nothing about a payload, as today.
- R5 When payload is present, output shall be unchanged.
- R6 --json output shall pass payload_omitted through unchanged (no client-side rewriting).

SOLUTION DOMAIN: tri-state absence (present, withheld with reason, absent); codebase memory null_is_absence_not_default. One helper shared by the three renderers.
ALTERNATIVES: one helper returning the reason [CHOSEN: three renderers ask one question] vs per-renderer checks [REJECTED: three copies of one rule drift, the #155 lesson] vs print payload_omitted only in show [REJECTED: thread and the signature line would still claim there is no payload].

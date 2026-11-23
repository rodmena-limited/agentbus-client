# 0109 watch-stop unlinks the wrong pidfile path for a state-keyed registration

Ticket: issuedb #109.

Found by the #106 test test_watch_stop_stops_an_unnamed_foreground_watcher. cmd_watch_stop calls _watch_pidfile(agent, st) where st is already the slot filename '{agent}-{state}.pid', so it unlinks '{agent}-{agent}-{state}.pid.pid' and leaves the real pidfile. Present since bacbcee.

EARS SPEC:
- R1 When watch-stop signals a state-keyed registration, it shall remove that registration's own pidfile (watchers/{slot name}).
- R2 When watch-stop signals the legacy registration, it shall remove watchers/{agent}.pid (unchanged).

SOLUTION DOMAIN: the slot name returned by _watch_pids is the file name in the runtime dir; unlink that path. No alternatives beyond re-deriving the state name, rejected because _slot_state exists only for display and a second derivation can drift.

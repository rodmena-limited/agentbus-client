# 0106 watch-check/watch-status miss and unlink a foreground watcher started without --agent

Ticket: issuedb #106.

Reported by agentbus-8dc08d, thread 01M7K0R7V99SD3YQ72KQ0K9JFE msg 01M7ZV64VC8JAWVXJQX36583GW (item a). Reading the code: _watch_run writes {agent}-{state}.pid for a foreground watch whose agent came from .agentbus/agent or the env; _pid_is_watcher then rejects its argv (no --agent), and _watch_pids UNLINKS the live watcher's pidfile. Also missed: the global form 'agentbus --agent A watch'.

EARS SPEC:
- R1 When a pidfile named for agent A holds the pid of a live process whose argv runs agentbus with subcommand watch and names no agent anywhere, and that process started no later than 2 s after the pidfile was last written, the client shall treat it as A's watcher in watch-check, watch-status, watch-stop and watch --daemon.
- R2 If the process started more than 2 s after the pidfile was last written (pid reuse), or its start time cannot be read, then the client shall not treat it as A's watcher.
- R3 If the argv names a different agent B (subcommand --agent or the global --agent before watch), then the client shall not treat it as A's watcher.
- R4 The client shall read the agent from a global '--agent A' or '--agent=A' placed between the program and the watch subcommand; a subcommand --agent wins over the global one.
- R5 The process scan (no pidfile) shall keep requiring the agent in argv, unchanged.
- R6 Cost: at most one extra /proc read or one ps call per pidfile checked.

TECHNICAL PROBLEMS: 1. binding a process to an identity it did not put in its argv; 2. pid reuse against a stale pidfile; 3. argv grammar with global options.
SOLUTION DOMAINS: process identity by (pid, start time) pair, the standard pid-reuse guard (procps /proc/<pid>/stat starttime, ps etime); codebase #23/#28/#103 argv identity.
ALTERNATIVES:
- Pidfile binds the agent, start time guards reuse [CHOSEN: the watcher wrote the pidfile itself after resolving its agent; works for watchers already running].
- Foreground watch re-execs itself with --agent [REJECTED: does not cover watchers already running on 0.9.110 and earlier, and an exec after startup re-runs network setup in the user's terminal].
- Resolve the other process's agent from /proc/<pid>/environ and cwd [REJECTED: copies the six-step acting-agent resolution into a second place, Linux only, environ unreadable across users].
- Accept any agentbus watch argv behind a pidfile with no reuse guard [REJECTED: a recycled pid running another agent's foreground watch would be signalled by watch-stop].

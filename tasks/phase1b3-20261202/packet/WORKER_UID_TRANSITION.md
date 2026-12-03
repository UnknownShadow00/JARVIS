# UID transition remains unobserved
The worker account lookup succeeded. The stage account and root-owned worker entry point did not exist. No actual host worker was launched.

After the host policy gates, the reviewed nested invocation starts the service with an empty environment and invokes /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB /opt/jarvis-provider/phase1b/worker.py --history-only. The receipt requires a successful exit, worker-reported UID/GID 1002, group subset {1002}, and non-TTY input/output. Two additional installed backend Session launches exercise the backend's own command constructor and diagnostic rejection. A process query at the end covers both identities.

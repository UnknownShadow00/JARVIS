"""Container liveness probe. Only contact the fixed local health route."""
from http.client import HTTPConnection, HTTPException
import json
import os
import sys


def healthy(port):
    if not 0 < port < 65536:
        return False
    client = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        client.request("GET", "/health")
        response = client.getresponse()
        if response.status != 200:
            return False
        data = response.read(4097)
        if len(data) > 4096:
            return False
        body = json.loads(data)
        return isinstance(body, dict) and body.get("status") == "ok"
    except (ValueError, HTTPException, OSError, RecursionError):
        return False
    finally:
        client.close()


if __name__ == "__main__":
    try:
        sys.exit(0 if healthy(int(os.environ.get("JARVIS_HEALTH_PORT", "8000"))) else 1)
    except ValueError:
        sys.exit(1)

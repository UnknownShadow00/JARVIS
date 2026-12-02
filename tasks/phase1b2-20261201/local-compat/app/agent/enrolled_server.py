"""Start a loopback service with an existing operator binding in private mounted files."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path

from app.agent.authority import Authority, AuthorityError
from app.agent.storage_paths import StorageAncestry


def private_descriptor(path, stack):
    StorageAncestry(path.absolute().parent)
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    stack.callback(os.close, descriptor)
    Authority._check_file(descriptor)
    if descriptor < 3:
        raise AuthorityError("invalid_operator_descriptor")
    return str(descriptor)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binding", type=Path, required=True)
    parser.add_argument("--ledger-key", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    os.environ["JARVIS_CONFIG_PATH"] = str(args.config.absolute())
    from app.agent import runtime
    from app.config import settings
    import uvicorn
    try:
        if not settings.server.api_token.strip():
            raise AuthorityError("protected_service_token_required")
        with ExitStack() as stack:
            binding = private_descriptor(args.binding, stack)
            key = private_descriptor(args.ledger_key, stack)
            os.environ.update(JARVIS_AUTHORITY_BINDING_FD=binding, JARVIS_LEDGER_KEY_FD=key)
            try:
                runtime.get_authority()
            finally:
                del os.environ["JARVIS_AUTHORITY_BINDING_FD"], os.environ["JARVIS_LEDGER_KEY_FD"]
        from app.server import app
        uvicorn.run(app, host="127.0.0.1", port=settings.server.port, access_log=False)
    except (OSError, AuthorityError) as exc:
        reason = exc.code if isinstance(exc, AuthorityError) else type(exc).__name__
        parser.exit(1, f"Enrolled service startup failed ({reason}). Check the private binding, key and state mounts.\n")
    finally:
        runtime.close_authority()


if __name__ == "__main__":
    main()

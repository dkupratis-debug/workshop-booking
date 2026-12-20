"""Run only the loopback-bound development demo; never the Flask debugger."""

import argparse
from pathlib import Path

from . import create_app


def local_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Port must be an integer from 1 to 65535.") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be an integer from 1 to 65535.")
    return port


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run a fictional workshop-booking demo locally.")
    parser.add_argument("--database", type=Path, default=Path("instance/workshop.sqlite3"))
    parser.add_argument("--port", type=local_port, default=8000)
    args = parser.parse_args(argv)
    app = create_app(args.database)
    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()

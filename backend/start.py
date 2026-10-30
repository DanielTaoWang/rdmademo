"""Start the demo backend for development.

    uv run python start.py              # http://localhost:8000, reloads on code changes
    uv run python start.py --port 9000 --config ../other.yaml
"""

import argparse
import os
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--config", help="config file (default: ../config.yaml)")
    parser.add_argument("--no-reload", action="store_true", help="don't restart on code changes")
    args = parser.parse_args()

    # demo.main resolves its default paths from the working directory.
    here = Path(__file__).resolve().parent
    if args.config:
        os.environ["DEMO_CONFIG"] = str(Path(args.config).resolve())
    os.chdir(here)
    uvicorn.run(
        "demo.main:app",
        host=args.host,
        port=args.port,
        reload=not args.no_reload,
        reload_dirs=[str(here / "demo")],
    )

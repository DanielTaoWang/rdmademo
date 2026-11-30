"""Start the demo backend for development.

    uv run python start.py ram          # http://localhost:8000 with ../config.ram.yaml, reloads on changes
    uv run python start.py ssd          # same with ../config.ssd.yaml
    uv run python start.py --port 9000 --config ../other.yaml
"""

import argparse
import os
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=["ram", "ssd"], help="which config to use: ../config.<mode>.yaml")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--config", help="config file, instead of a mode")
    parser.add_argument("--no-reload", action="store_true", help="don't restart on code changes")
    args = parser.parse_args()
    if (args.mode is None) == (args.config is None):
        parser.error("give a mode (ram / ssd) or --config")

    # demo.main resolves its default paths from the working directory.
    here = Path(__file__).resolve().parent
    config = Path(args.config).resolve() if args.config else here.parent / f"config.{args.mode}.yaml"
    os.environ["DEMO_CONFIG"] = str(config)
    os.chdir(here)
    uvicorn.run(
        "demo.main:app",
        host=args.host,
        port=args.port,
        reload=not args.no_reload,
        # Restart on backend code or config changes. Watching the config's folder needs
        # watchfiles (a dev dependency); the excludes keep the rest of that folder quiet.
        reload_dirs=[str(here / "demo"), str(config.parent)],
        reload_includes=[config.name],
        reload_excludes=[str(here / ".venv"), str(here / "tests"), str(here.parent / "frontend")],
    )

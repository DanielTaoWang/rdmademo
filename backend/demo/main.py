import os
from pathlib import Path

from demo.app import create_app
from demo.config import load_config

static_dir = Path(os.environ.get("DEMO_STATIC_DIR", "../frontend/dist"))
app = create_app(
    load_config(Path(os.environ.get("DEMO_CONFIG", "../config.yaml"))),
    static_dir=static_dir if static_dir.is_dir() else None,
)

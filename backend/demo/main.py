import os
from pathlib import Path

from demo.app import create_app
from demo.config import load_config

app = create_app(load_config(Path(os.environ.get("DEMO_CONFIG", "../config.yaml"))))

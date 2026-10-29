import httpx

from demo.app import create_app
from demo.config import Config

from conftest import lane_config, serve


def test_backend_serves_the_built_frontend(tmp_path, documents_dir):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>demo</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    config = Config.from_dict(
        {"documents_dir": str(documents_dir), "lanes": [lane_config("cached", "uncached", "http://127.0.0.1:9/v1")]}
    )

    with serve(create_app(config, static_dir=dist)) as url:
        assert httpx.get(f"{url}/").text == "<html>demo</html>"
        assert httpx.get(f"{url}/assets/app.js").text == "console.log(1)"
        assert httpx.get(f"{url}/api/lanes").json()[0]["id"] == "cached"

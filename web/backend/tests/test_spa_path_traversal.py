import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.responses import FileResponse

import app.main as main_module


class _FakeDb:
    def add(self, _item):
        pass

    def commit(self):
        pass


@pytest.fixture()
def spa(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>spa</html>", encoding="utf-8")
    (dist / "logo.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "secret.env").write_text("SESSION_SECRET_KEY=leaked", encoding="utf-8")
    monkeypatch.setattr(main_module, "_FRONTEND_DIST", dist)
    route = next(r for r in main_module.app.routes if getattr(r, "path", "") == "/{full_path:path}")
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))

    def call(path: str) -> Path:
        response = route.endpoint(path, request, _FakeDb())
        assert isinstance(response, FileResponse)
        return Path(response.path)

    return call, dist


def test_real_static_files_are_served(spa):
    call, dist = spa
    assert call("logo.svg") == (dist / "logo.svg").resolve()


def test_unknown_paths_fall_back_to_index(spa):
    call, dist = spa
    assert call("some/page") == dist / "index.html"


@pytest.mark.parametrize("path", ["../secret.env", "../../secret.env", "assets/../../secret.env", "./../secret.env"])
def test_paths_escaping_dist_fall_back_to_index(spa, path):
    call, dist = spa
    assert call(path) == dist / "index.html"

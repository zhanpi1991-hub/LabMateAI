import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def run(code, data_dir):
    env = os.environ | {"DATA_DIR": str(data_dir), "DATABASE_URL": "", "LLM_PROVIDER": "none"}
    subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, check=True)


def test_importing_the_module_does_not_open_a_workspace(tmp_path):
    run("from app.main import create_app", tmp_path / "ws")
    assert not (tmp_path / "ws").exists()


def test_the_server_entry_point_still_provides_the_app(tmp_path):
    run("import app.main as m; assert m.app is m.app and m.app.title == 'LabMate AI API'", tmp_path / "ws")
    assert (tmp_path / "ws" / "labmate.db").exists()

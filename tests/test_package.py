import re
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
SDIST_ALLOWED = re.compile(
    r"[^/]+/(src/devvantage/.*|pyproject\.toml|LICENSE|README\.md|\.gitignore|PKG-INFO)"
)
WHEEL_ALLOWED = re.compile(r"devvantage(-[^/]+\.dist-info)?/.*")


def test_published_files_are_only_what_is_needed_to_run(tmp_path):
    subprocess.run(["uv", "build", "--out-dir", str(tmp_path), str(ROOT)], check=True)
    with tarfile.open(next(tmp_path.glob("*.tar.gz"))) as sdist:
        extra = [
            n for n in sdist.getnames() if "." in n and not SDIST_ALLOWED.fullmatch(n)
        ]
    with zipfile.ZipFile(next(tmp_path.glob("*.whl"))) as wheel:
        extra += [n for n in wheel.namelist() if not WHEEL_ALLOWED.fullmatch(n)]
    assert not extra

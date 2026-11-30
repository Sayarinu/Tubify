import json
import os
from pathlib import Path
import subprocess
import sys

import tubify

SCRIPT = """
import json, sys
from tubify.account.auth import AuthService
from tubify.worker import handle
handle(AuthService(), {"operation": sys.argv[1], "payload": {"data_dir": sys.argv[2]}})
print(json.dumps(sorted(name for name in sys.modules if name.startswith(("tubify.", "yt_dlp", "ytmusicapi", "requests")))))
"""


def loaded(operation, data_dir):
    environment = {**os.environ, "PYTHONPATH": str(Path(tubify.__file__).resolve().parents[1])}
    result = subprocess.run([sys.executable, "-c", SCRIPT, operation, str(data_dir)], capture_output=True, text=True, env=environment, timeout=60, check=True)
    return set(json.loads(result.stdout))


def test_a_helper_loads_only_the_modules_its_operation_needs(tmp_path):
    local = loaded("local_changes", tmp_path)
    assert "tubify.local.library" in local
    assert not {name for name in local if name.startswith(("tubify.downloads", "tubify.lyrics", "tubify.integrations", "tubify.catalog.catalog", "tubify.playback.sources", "yt_dlp", "ytmusicapi", "requests"))}
    downloads = loaded("downloads_status", tmp_path)
    assert "tubify.downloads.downloads" in downloads
    assert not {name for name in downloads if name.startswith(("tubify.lyrics", "tubify.integrations", "tubify.local", "tubify.playback.sources", "yt_dlp", "ytmusicapi"))}

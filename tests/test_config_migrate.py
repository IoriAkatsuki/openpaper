"""旧数据目录(~/.vpnsci)迁移到新目录。"""

import json

from openpaper.config import migrate_legacy_dir


def test_migrates_dir_and_rewrites_paths(tmp_path):
    old, new = tmp_path / ".vpnsci", tmp_path / ".openpaper"
    old.mkdir()
    (old / "config.json").write_text(json.dumps({"cache_dir": f"{old}/cache", "tunnel_enabled": True}))
    assert migrate_legacy_dir(new, old)
    assert not old.exists()
    data = json.loads((new / "config.json").read_text())
    assert f"{new}/cache" == data["cache_dir"]
    assert data["tunnel_enabled"] is True


def test_noop_when_new_dir_exists(tmp_path):
    old, new = tmp_path / ".vpnsci", tmp_path / ".openpaper"
    old.mkdir(); new.mkdir()
    assert not migrate_legacy_dir(new, old)
    assert old.exists()

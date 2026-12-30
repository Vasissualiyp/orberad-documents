"""The staging area and the thumbnail cache."""

from __future__ import annotations

import os
import stat

import pytest

from orberad_documents.stage import Stage, ThumbCache


def mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def test_nothing_is_made_before_it_is_used(tmp_path):
    Stage(tmp_path / "s")
    ThumbCache(tmp_path / "t", 10)
    assert Stage(tmp_path / "s").sweep() == 0
    assert not (tmp_path / "s").exists() and not (tmp_path / "t").exists()


def test_modes_and_scope(tmp_path):
    stage = Stage(tmp_path / "s")
    with pytest.raises(RuntimeError), stage.scope() as made:
        path = stage.write(b"data", ".txt")
        made.append(path)
        assert mode(path) == 0o600 and mode(stage.root) == 0o700
        raise RuntimeError("boom")
    assert not path.exists()
    with pytest.raises(ValueError):
        stage.new("/../x")


def test_sweep(tmp_path):
    stage = Stage(tmp_path / "s")
    stage.write(b"a", ".txt")
    (stage.root / "folder").mkdir()
    (stage.root / "link").symlink_to(tmp_path)
    assert stage.sweep() == 3
    assert list(stage.root.iterdir()) == [] and tmp_path.is_dir()


def test_thumbs_are_keyed_by_modified_and_trimmed(tmp_path):
    cache = ThumbCache(tmp_path / "t", 25)
    cache.put("bridge", "1", "m1", b"0123456789", "image/png")
    assert cache.get("bridge", "1", "m1") == (b"0123456789", "image/png")
    assert cache.get("bridge", "1", "m2") is None
    old = next(cache.root.glob("*.img"))
    os.utime(old, (1, 1))
    cache.put("bridge", "2", "m1", b"x" * 10, "image/png")
    cache.put("bridge", "3", "m1", b"y" * 10, "image/png")
    assert cache.get("bridge", "1", "m1") is None
    assert cache.get("bridge", "3", "m1")
    assert all(mode(p) == 0o600 for p in cache.root.iterdir()) and mode(cache.root) == 0o700


def test_a_cache_of_size_zero_stores_nothing(tmp_path):
    cache = ThumbCache(tmp_path / "t", 0)
    cache.put("bridge", "1", "m", b"x", "image/png")
    assert not cache.root.exists()

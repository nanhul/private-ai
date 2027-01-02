import errno
from zipfile import ZipFile

import pytest

from tools.maintenance import package_extension


def make_source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in package_extension.EXTENSION_FILES:
        (source / name).write_text("synthetic " + name, encoding="utf-8")
    return source


def test_package_replaces_output_with_complete_archive(tmp_path):
    source = make_source(tmp_path)
    (source / "unrelated.txt").write_text("synthetic", encoding="utf-8")
    output = tmp_path / "bridge.xpi"
    output.write_bytes(b"old")
    result, warning = package_extension.package(source, output)
    assert result == output and warning is None
    with ZipFile(result) as archive:
        assert archive.namelist() == list(package_extension.EXTENSION_FILES)
        assert archive.read("manifest.json") == b"synthetic manifest.json"
    assert list(tmp_path.glob("private-ai-bridge-*.xpi")) == []


def test_locked_destination_keeps_old_and_returns_new_archive(tmp_path, monkeypatch):
    source = make_source(tmp_path)
    (source / "background.js").write_text("// synthetic", encoding="utf-8")
    output = tmp_path / "bridge.xpi"
    output.write_bytes(b"old")

    def cannot_replace(*args):
        raise OSError(errno.EINVAL, "synthetic filesystem error")

    monkeypatch.setattr(package_extension.os, "replace", cannot_replace)
    with pytest.raises(OSError, match="synthetic filesystem"):
        package_extension.package(source, output)
    assert output.read_bytes() == b"old"
    assert not list(tmp_path.glob("private-ai-bridge-*"))


def test_failed_build_removes_only_its_temporary_file(tmp_path):
    output = tmp_path / "bridge.xpi"
    output.write_bytes(b"old")
    with pytest.raises(FileNotFoundError):
        package_extension.package(tmp_path / "missing", output)
    assert output.read_bytes() == b"old"
    assert list(tmp_path.glob("private-ai-bridge-*.xpi")) == []


def test_output_inside_source_is_rejected(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    with pytest.raises(ValueError, match="outside"):
        package_extension.package(source, source / "bridge.xpi")
    assert list(source.iterdir()) == []


def test_non_xpi_output_is_rejected(tmp_path):
    source = make_source(tmp_path)
    output = tmp_path / "existing.txt"
    output.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="extension"):
        package_extension.package(source, output)
    assert output.read_text(encoding="utf-8") == "keep"


def test_unwritable_output_directory_uses_system_temp(tmp_path, monkeypatch):
    source = make_source(tmp_path)
    mkstemp = package_extension.tempfile.mkstemp
    fallback = tmp_path / "temp"
    fallback.mkdir()

    def create_temp(*args, **kwargs):
        if kwargs.get("dir") == tmp_path:
            raise PermissionError("synthetic unwritable directory")
        return mkstemp(*args, **kwargs)

    def cannot_replace(*args):
        raise PermissionError("synthetic locked destination")

    monkeypatch.setattr(package_extension.tempfile, "mkstemp", create_temp)
    monkeypatch.setattr(package_extension.tempfile, "gettempdir", lambda: str(fallback))
    monkeypatch.setattr(package_extension.os, "replace", cannot_replace)
    with pytest.raises(PermissionError, match="locked destination"):
        package_extension.package(source, tmp_path / "bridge.xpi")
    assert not list(fallback.iterdir())


def test_default_output_uses_manifest_version(tmp_path):
    (tmp_path / "manifest.json").write_text('{"version":"0.3.0"}', encoding="utf-8")
    assert package_extension.default_output(tmp_path).name == "private-ai-bridge-0.3.0.xpi"
    (tmp_path / "manifest.json").write_text('{"version":"../bad"}', encoding="utf-8")
    with pytest.raises(ValueError, match="version"):
        package_extension.default_output(tmp_path)


def test_fallback_temp_inside_source_is_rejected(tmp_path, monkeypatch):
    source = make_source(tmp_path)
    def cannot_create(*args, **kwargs):
        raise PermissionError("synthetic")
    monkeypatch.setattr(package_extension.tempfile, "mkstemp", cannot_create)
    monkeypatch.setattr(package_extension.tempfile, "gettempdir", lambda: str(source))
    with pytest.raises(OSError, match="inside"):
        package_extension.package(source, tmp_path / "bridge.xpi")


def test_output_symlink_inside_source_is_rejected(tmp_path):
    source = make_source(tmp_path)
    target = tmp_path / "outside.xpi"
    target.write_bytes(b"old")
    link = source / "bridge.xpi"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("Creating symlinks requires permission")
    with pytest.raises(ValueError, match="outside"):
        package_extension.package(source, link)
    assert link.is_symlink() and target.read_bytes() == b"old"


def test_linked_source_file_is_rejected(tmp_path):
    source = make_source(tmp_path)
    target = tmp_path / "outside.js"
    target.write_text("synthetic outside", encoding="utf-8")
    linked = source / "background.js"
    linked.unlink()
    try:
        linked.symlink_to(target)
    except OSError:
        pytest.skip("Creating symlinks requires permission")
    output = tmp_path / "bridge.xpi"
    with pytest.raises(ValueError, match="regular file"):
        package_extension.package(source, output)
    assert not output.exists()


def test_version_read_rejects_linked_manifest(tmp_path):
    source = make_source(tmp_path)
    manifest = source / "manifest.json"
    manifest.unlink()
    outside = tmp_path / "outside.json"
    outside.write_text('{"version":"0.3.0"}', encoding="utf-8")
    try:
        manifest.symlink_to(outside)
    except OSError:
        pytest.skip("Creating symlinks requires permission")
    with pytest.raises(ValueError, match="regular file"):
        package_extension.default_output(source)

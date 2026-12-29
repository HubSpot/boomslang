import os

import pytest

from boomslang import Sandbox


def test_work_mount_roundtrip(tmp_path):
    (tmp_path / "input.txt").write_text("from host")
    with Sandbox(work_dir=tmp_path) as sandbox:
        result = sandbox.execute(
            "print(open('/work/input.txt').read())\n"
            "open('/work/output.txt', 'w').write('from guest')"
        )
        assert result.stdout == "from host\n", result.stderr
    assert (tmp_path / "output.txt").read_text() == "from guest"


def test_managed_work_dir(sandbox):
    sandbox.execute("open('/work/file.txt', 'w').write('data')")
    assert (sandbox.work_dir / "file.txt").read_text() == "data"


def test_work_files_survive_reset(sandbox):
    sandbox.execute("open('/work/keep.txt', 'w').write('kept')")
    sandbox.reset()
    result = sandbox.execute("print(open('/work/keep.txt').read())")
    assert result.stdout == "kept\n", result.stderr


def test_lib_dir_module_import(tmp_path):
    lib_dir = tmp_path / "lib"
    lib_dir.mkdir()
    (lib_dir / "mylib.py").write_text("def greet():\n    return 'hi from /lib'\n")
    with Sandbox(lib_dir=lib_dir) as sandbox:
        result = sandbox.execute("import mylib\nprint(mylib.greet())")
        assert result.stdout == "hi from /lib\n", result.stderr


def test_stdlib_is_readonly(sandbox):
    result = sandbox.execute(
        "try:\n"
        "    open('/usr/local/lib/python3.14/evil.py', 'w').write('x')\n"
        "    print('wrote')\n"
        "except OSError:\n"
        "    print('blocked')"
    )
    assert result.stdout == "blocked\n", result.stderr


def test_tmp_is_writable(sandbox):
    result = sandbox.execute(
        "open('/tmp/scratch.txt', 'w').write('tmp')\n"
        "print(open('/tmp/scratch.txt').read())"
    )
    assert result.stdout == "tmp\n", result.stderr


def test_only_readonly_tree_is_recycled():
    with Sandbox() as first:
        if first._root is None or os.access(first._root / "usr", os.W_OK):
            pytest.skip("requires a read-only single-root runtime")
        original = (first._root / "usr").stat()
        result = first.execute(
            "secret = 42\n"
            "for d in ('/tmp', '/work', '/lib'):\n"
            "    open(d + '/previous', 'w').close()"
        )
        assert result.exit_code == 0, result.stderr

    with Sandbox() as second:
        assert os.path.samestat(original, (second._root / "usr").stat())
        assert not os.access(second._root / "usr", os.W_OK)
        result = second.execute(
            "import os, wave\n"
            "assert 'secret' not in globals()\n"
            "for d in ('/tmp', '/work', '/lib'):\n"
            "    assert not os.path.exists(d + '/previous')"
        )
        assert result.exit_code == 0, result.stderr
        with Sandbox() as concurrent:
            assert not os.path.samestat(original, (concurrent._root / "usr").stat())


def test_replaced_usr_is_not_recycled(tmp_path):
    from boomslang._layout import UsrCache

    source = tmp_path / "source"
    source.mkdir()
    cache = UsrCache()
    tree = tmp_path / "usr"
    original = cache.acquire(source, tree)
    tree.rename(tmp_path / "moved")
    tree.mkdir(mode=0o555)
    cache.release(source, tree, original)
    assert tree.exists()

# -*- coding: utf-8 -*-
"""打包脚本的测试：目录型 files 条目、声明项缺失必须失败、产物可重复且自校验。

    python tests/test_pack_plugin.py
"""
import io
import itertools
import json
import os
import shutil
import sys
import tarfile
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import pack_plugin  # noqa: E402

PLUGIN = REPO / "plugin"
# 临时目录建在仓库内（.tmp/ 已列入 .gitignore）：受限环境下系统临时目录可能不可写
SCRATCH = REPO / ".tmp"
_counter = itertools.count()


@contextmanager
def _temp():
    """在仓库 .tmp/ 下造一个临时目录。

    不用 tempfile.TemporaryDirectory：它以 0700 建目录，受限执行环境（沙箱）随后
    按路径访问会被拒，测试会在无关的地方失败。
    """
    SCRATCH.mkdir(parents=True, exist_ok=True)
    path = SCRATCH / f"pack-test-{os.getpid()}-{next(_counter)}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _make_plugin(root: Path, files, exports, patch="./cordis.patch.yml") -> Path:
    """在 root/plugin 下造一个最小插件包。"""
    plugin = root / "plugin"
    plugin.mkdir(parents=True)
    manifest = {
        "name": "@local/fake-bundle",
        "version": "0.1.0",
        "files": files,
        "exports": exports,
        "dsh": {"bundle": {"patch": patch}},
    }
    (plugin / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (plugin / "index.js").write_text("export default 1\n", encoding="utf-8")
    (plugin / "cordis.patch.yml").write_text("[]\n", encoding="utf-8")
    return plugin


def test_directory_entry_is_expanded_recursively():
    """npm 的 files 允许写目录名；pathlib.glob 只返回目录本身，必须递归进去。"""
    with _temp() as tmp:
        plugin = _make_plugin(
            Path(tmp),
            ["index.js", "locale"],
            {".": "./index.js", "./locale/*.json": "./locale/*.json"},
        )
        (plugin / "locale").mkdir()
        (plugin / "locale" / "zh.json").write_text('{"a":"b"}', encoding="utf-8")
        (plugin / "locale" / "en.json").write_text('{"a":"c"}', encoding="utf-8")

        _, files = pack_plugin.collect(plugin)

        assert "locale/zh.json" in files, sorted(files)
        assert "locale/en.json" in files, sorted(files)
        assert "package.json" in files


def test_skipped_dirs_never_enter_the_tarball():
    with _temp() as tmp:
        plugin = _make_plugin(Path(tmp), ["**/*"], {".": "./index.js"})
        for junk in ("node_modules/x.js", "dist/y.js", "__pycache__/z.pyc"):
            path = plugin / junk
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("junk\n", encoding="utf-8")

        _, files = pack_plugin.collect(plugin)

        assert "index.js" in files
        assert not [rel for rel in files if rel.startswith(("node_modules/", "dist/", "__pycache__/"))], sorted(files)


def test_missing_declared_file_must_fail():
    """files 漏写 index.js 时必须在打包前失败，而不是打出一个装不上的包。"""
    with _temp() as tmp:
        plugin = _make_plugin(Path(tmp), ["cordis.patch.yml"], {".": "./index.js"})
        try:
            pack_plugin.pack(plugin, Path(tmp) / "out")
        except pack_plugin.PackError as error:
            assert "index.js" in str(error), str(error)
        else:
            raise AssertionError("files 漏项时不应打包成功")
        assert not (Path(tmp) / "out" / "fake-bundle.tgz").exists(), "失败时不得留下产物"


def test_uncovered_glob_export_must_fail():
    with _temp() as tmp:
        plugin = _make_plugin(
            Path(tmp),
            ["index.js", "cordis.patch.yml"],
            {"./locale/*.json": "./locale/*.json"},
        )
        (plugin / "locale").mkdir()
        (plugin / "locale" / "zh.json").write_text("{}", encoding="utf-8")
        try:
            pack_plugin.pack(plugin, Path(tmp) / "out")
        except pack_plugin.PackError as error:
            assert "locale" in str(error), str(error)
        else:
            raise AssertionError("exports 的通配目标没进包时不应打包成功")


def test_pack_output_is_repeatable_and_verified():
    with _temp() as tmp:
        out = Path(tmp) / "out"
        first = pack_plugin.pack(PLUGIN, out)
        second = pack_plugin.pack(PLUGIN, out)

        assert first["sha256"] == second["sha256"], "同一份源码两次打包的哈希必须相同"
        blob = (out / "pump-kb-mcp-connection.tgz").read_bytes()
        assert blob == (out / f"pump-kb-mcp-connection-{first['version']}.tgz").read_bytes()

        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
            names = tar.getnames()
        assert names == sorted(names), "成员顺序必须固定，否则字节不可重复"
        assert all(name.startswith("package/") for name in names), names
        for required in ("package/index.js", "package/client.js", "package/cordis.patch.yml"):
            assert required in names, names
        assert any(name.startswith("package/locale/") and name.endswith(".json") for name in names), names

        lines = (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 2, lines
        assert all(line.startswith(first["sha256"]) for line in lines), lines


def test_stale_versioned_tarballs_are_cleaned():
    with _temp() as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        stale = out / "pump-kb-mcp-connection-0.0.1.tgz"
        stale.write_bytes(b"old")
        other = out / "some-unrelated.tgz"
        other.write_bytes(b"keep")

        pack_plugin.pack(PLUGIN, out)

        assert not stale.exists(), "自己的旧版本产物应被清掉"
        assert other.exists(), "不属于本包的产物不得删除"


def test_client_and_host_defaults_agree():
    """宿主半边与浏览器半边各写了一份默认值，漂移会让 UI 写错凭据名/超时。

    两份代码分属不同的 bundle（ESM 宿主 vs __ModuleLoader__ 工厂），没法共享
    一个模块，所以这里用测试把两份字面值钉在一起。
    """
    import re

    host = (PLUGIN / "index.js").read_text(encoding="utf-8")
    client = (PLUGIN / "client.js").read_text(encoding="utf-8")

    ref_pat = r"DEFAULT_REF = '([^']+)'"
    assert re.search(ref_pat, host) and re.search(ref_pat, client), "DEFAULT_REF 缺失"
    assert (re.search(ref_pat, host).group(1)
            == re.search(ref_pat, client).group(1)), "两边的默认凭据名不一致"

    host_def = dict(re.findall(
        r"(startupTimeoutMs|toolCallTimeoutMs)[^\n]*?default\((\d+)\)", host))
    client_def = dict(re.findall(
        r"(startupTimeoutMs|toolCallTimeoutMs):\s*(\d+)", client))
    assert host_def == client_def, f"超时默认值不一致：{host_def} vs {client_def}"

    # 凭据名规整规则（长度上限 + 字符集）两边必须一致
    rule = "length < 32 && /^[A-Za-z0-9_][A-Za-z0-9_.-]*$/"
    assert rule in host and rule in client, "refOf 的规整规则不一致"


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok   {name}")
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f"  FAIL {name}: {e}")
    print(f"\n{'通过' if not failed else str(failed) + ' 项失败'}")
    sys.exit(1 if failed else 0)

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 plugin/ 打成可安装的 .tgz（复制安装，不会产生 link:）。

产物写入 data/release/plugin/（该目录已被 .gitignore 忽略）：
  - pump-kb-mcp-connection-<version>.tgz   带版本号，便于归档
  - pump-kb-mcp-connection.tgz             稳定别名，文档里的下载地址
  - SHA256SUMS                             两个文件的 SHA-256

两个 tarball 由同一份字节写出，因此恒等；同一份源码重复执行得到同一 SHA-256
（mtime/uid/gid/文件顺序全部固定），便于核对。

打包前后各校验一次，任一不符即非零退出，且不会留下半成品：
  - 打包前：package.json 的 dsh.bundle.patch 与 exports 指向的文件，必须真的被
    files 覆盖到。历史上漏写 files 会打出缺 index.js 的包，装上才报错。
  - 打包后：解包回读，成员名与内容必须与待打包集合完全一致。

用法：
    python scripts/pack_plugin.py

安装端只需要 .tgz；不需要 git、不需要仓库目录长期存在。发布到服务器时，把产物
复制到 /srv/pump-kb/plugin/ 即可，Caddy 的 /plugin/* 路由负责下载。

注意：安装后 profile 的 package.json 记的是该 .tgz 的**绝对路径**，删掉它会让后续
插件安装/卸载失败（ERR_PNPM_TARBALL_READ_LOCAL_TARBALL）。安装方的文档必须讲清这点。
"""
from __future__ import annotations

import fnmatch
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
OUT = ROOT / "data" / "release" / "plugin"
# npm tarball 的固定根目录，安装器靠它认出包内容
PREFIX = "package/"
# 固定 mtime/uid/gid，让同样的源码打出同样的字节，便于核对 SHA-256。
SOURCE_DATE_EPOCH = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
SKIP_PARTS = frozenset({".git", "node_modules", "dist", ".venv", "__pycache__"})


class PackError(RuntimeError):
    """打包前置校验或产物校验失败。"""


def _strip_dot(target: str) -> str:
    return target[2:] if target.startswith("./") else target


def load_manifest(plugin_dir: Path) -> dict:
    manifest_path = plugin_dir / "package.json"
    if not manifest_path.is_file():
        raise PackError(f"缺少 {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise PackError(f"{manifest_path} 不是合法 JSON：{error}") from error
    for key in ("name", "version"):
        value = manifest.get(key)
        if not isinstance(value, str) or not value:
            raise PackError(f"{manifest_path} 缺少 {key}")
    return manifest


def _expand(plugin_dir: Path, pattern: str) -> list[Path]:
    """展开一个 files 条目。

    npm 的语义与 pathlib.glob 不同：目录名表示"整目录递归"，而 glob 只返回目录本身。
    不补齐这一步，files 写 "locale" 时会把翻译文件静默丢掉。
    """
    rel = Path(pattern)
    if rel.is_absolute() or ".." in rel.parts:
        raise PackError(f"package.json 的 files 条目必须是 plugin/ 内的相对路径：{pattern}")

    paths: list[Path] = []
    for match in sorted(plugin_dir.glob(pattern)):
        if match.is_dir():
            paths.extend(sorted(p for p in match.rglob("*") if p.is_file()))
        elif match.is_file():
            paths.append(match)
    return [p for p in paths if not any(part in SKIP_PARTS for part in p.relative_to(plugin_dir).parts)]


def collect(plugin_dir: Path = PLUGIN) -> tuple[dict, dict[str, bytes]]:
    """按 package.json 的 files 收集待打包文件，返回 (manifest, {相对路径: 内容})。"""
    manifest = load_manifest(plugin_dir)
    patterns = manifest.get("files")
    if not isinstance(patterns, list) or not patterns:
        raise PackError("package.json 的 files 必须是非空数组，否则打包内容无从确定")

    files: dict[str, bytes] = {"package.json": (plugin_dir / "package.json").read_bytes()}
    unmatched: list[str] = []
    for pattern in patterns:
        if not isinstance(pattern, str) or not pattern:
            raise PackError(f"package.json 的 files 条目必须是非空字符串：{pattern!r}")
        expanded = _expand(plugin_dir, pattern)
        if not expanded:
            unmatched.append(pattern)
        for path in expanded:
            files[path.relative_to(plugin_dir).as_posix()] = path.read_bytes()

    for pattern in unmatched:
        print(f"警告：files 条目 {pattern!r} 没有匹配到文件", file=sys.stderr)
    return manifest, files


def declared_entries(manifest: dict) -> tuple[list[str], list[str]]:
    """package.json 声明必须随包发布的路径，拆成字面路径与通配模式。"""
    literal: list[str] = []
    patterns: list[str] = []

    dsh = manifest.get("dsh")
    bundle = dsh.get("bundle") if isinstance(dsh, dict) else None
    patch = bundle.get("patch") if isinstance(bundle, dict) else None
    if isinstance(patch, str) and patch:
        literal.append(_strip_dot(patch))

    exports = manifest.get("exports")
    if isinstance(exports, dict):
        for target in exports.values():
            if isinstance(target, str) and target:
                entry = _strip_dot(target)
                (patterns if "*" in entry else literal).append(entry)
    return literal, patterns


def check_declared(manifest: dict, files: dict[str, bytes]) -> None:
    """声明要发布的东西必须真的在包里，否则装到客户机上才炸。"""
    literal, patterns = declared_entries(manifest)
    missing = [entry for entry in literal if entry not in files]
    if missing:
        raise PackError(
            "package.json 声明要发布、但 files 没覆盖到："
            + "、".join(missing)
            + "（把对应条目补进 package.json 的 files）"
        )
    for pattern in patterns:
        if not any(fnmatch.fnmatchcase(rel, pattern) for rel in files):
            raise PackError(f"package.json 的 files 未覆盖 exports 的通配目标 {pattern}")


def build_tgz(files: dict[str, bytes]) -> bytes:
    """把文件打成字节串；同一输入必然得到同一输出。"""
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for rel in sorted(files):
                data = files[rel]
                info = tarfile.TarInfo(PREFIX + rel)
                info.size = len(data)
                info.mode = 0o644
                info.mtime = SOURCE_DATE_EPOCH
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                tar.addfile(info, io.BytesIO(data))
    return raw.getvalue()


def read_tgz(blob: bytes) -> dict[str, bytes]:
    members: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            if not member.name.startswith(PREFIX):
                raise PackError(f"tarball 成员缺少 {PREFIX} 前缀：{member.name}")
            handle = tar.extractfile(member)
            if handle is None:  # pragma: no cover - isfile() 已排除目录与链接
                raise PackError(f"读不出 tarball 成员：{member.name}")
            members[member.name[len(PREFIX):]] = handle.read()
    return members


def verify_tarball(blob: bytes, files: dict[str, bytes]) -> None:
    """解包回读，成员名与内容必须与待打包集合完全一致。"""
    members = read_tgz(blob)
    if set(members) != set(files):
        extra = sorted(set(members) - set(files))
        lost = sorted(set(files) - set(members))
        raise PackError(f"tarball 与待打包集合不一致：多出 {extra}，缺少 {lost}")
    for rel, data in files.items():
        if members[rel] != data:
            raise PackError(f"tarball 内容与源文件不一致：{rel}")


def _atomic_write(target: Path, blob: bytes) -> None:
    """先写临时文件再替换，避免中途失败留下半个可被发布的产物。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=target.parent, prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as fh:
            fh.write(blob)
        # mkstemp 建的是 0600；产物要给别人读，且受限环境按路径二次打开 0600 文件会被拒
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def pack(plugin_dir: Path = PLUGIN, out_dir: Path = OUT) -> dict:
    """打包并把三个产物写到 out_dir，返回产物信息。"""
    manifest, files = collect(plugin_dir)
    check_declared(manifest, files)

    blob = build_tgz(files)
    verify_tarball(blob, files)
    digest = hashlib.sha256(blob).hexdigest()

    name = manifest["name"].rsplit("/", 1)[-1]
    version = manifest["version"]
    versioned = out_dir / f"{name}-{version}.tgz"
    stable = out_dir / f"{name}.tgz"
    _atomic_write(versioned, blob)
    _atomic_write(stable, blob)

    # 只清自己的旧版本文件；别的命名（历史遗留、他人产物）不碰。
    for stale in sorted(out_dir.glob(f"{name}-*.tgz")):
        if stale != versioned:
            stale.unlink()

    sums = out_dir / "SHA256SUMS"
    _atomic_write(sums, f"{digest}  {versioned.name}\n{digest}  {stable.name}\n".encode("utf-8"))
    return {
        "name": manifest["name"],
        "version": version,
        "files": sorted(files),
        "sha256": digest,
        "versioned": versioned,
        "stable": stable,
        "sums": sums,
    }


def main() -> int:
    try:
        result = pack()
    except PackError as error:
        print(f"打包失败：{error}", file=sys.stderr)
        return 1
    print(f"plugin:   {result['name']}@{result['version']}")
    print(f"files:    {len(result['files'])}")
    print(f"tarball:  {result['versioned']}")
    print(f"stable:   {result['stable']}")
    print(f"sha256:   {result['sha256']}")
    print(f"sums:     {result['sums']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

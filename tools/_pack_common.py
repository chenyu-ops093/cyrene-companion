"""打包脚本共用的原子写 + sha256 工具。

为什么单独放这：
    make_release.py / make_offline.py / clean_offline.py 各自写了一份 make_zip 和
    sha256，逻辑漂移、漏改。这里统一成一份：

      · 压缩走 .part 临时文件，成功后 os.replace 原子替换正式名，
        中途失败清掉 .part 和残留的 .sha256，不留半成品。
      · sha256 生成后立刻读回自检，对不上就删掉这次产物并抛错。

约定（别改，跟旧实现完全一致）：
    sha256 文本格式：        "<hexdigest>  <zip名>\n"   ← 与 sha256sum 一致，两空格
    压缩级别：               release 用 9，offline 用 6
    产物：                   dist/<prefix>-YYYYMMDD.zip
"""

from __future__ import annotations

import hashlib
import os
import time
import zipfile
from pathlib import Path


def _read_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_sha256(path: Path) -> str:
    """生成 <path>.sha256，文本格式为 "<digest>  <name>\\n"。

    生成后立刻读回自检；对不上就删掉产物并抛 RuntimeError。
    """
    digest = _read_digest(path)
    sha_path = path.with_name(path.name + ".sha256")
    sha_path.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    # 读回自检
    verify_sha256(path)
    return digest


def verify_sha256(path: Path) -> None:
    """校验 <path>.sha256 与文件实际内容是否一致，不一致抛 RuntimeError。"""
    sha_path = path.with_name(path.name + ".sha256")
    if not sha_path.is_file():
        raise RuntimeError(f"缺 sha256 文件：{sha_path.name}")
    line = sha_path.read_text(encoding="utf-8").strip()
    expected = line.split()[0] if line else ""
    actual = _read_digest(path)
    if not expected or expected.lower() != actual:
        raise RuntimeError(
            f"sha256 不符：{path.name} 实际 {actual[:16]}… 但 .sha256 写 {expected[:16]}…"
        )


def make_zip(
    src_dir: Path,
    dist: Path,
    prefix: str,
    compresslevel: int,
    verbose: bool = True,
) -> tuple[Path, str]:
    """把 src_dir 打成 dist/<prefix>-YYYYMMDD.zip，原子写 + sha256 自检。

    失败路径：写 .part 的过程中任何异常 → finally 里删 .part 与旧 .sha256，
    不会留下半成品 zip 或对不上号的 sha256。
    """
    stamp = time.strftime("%Y%m%d")
    zpath = dist / f"{prefix}-{stamp}.zip"
    part = dist / f"{prefix}-{stamp}.zip.part"
    sha_path = dist / f"{prefix}-{stamp}.zip.sha256"

    files = [p for p in sorted(src_dir.rglob("*")) if p.is_file()]
    if verbose:
        print(f"   压缩 {len(files)} 个文件…")

    # 删掉上一次的半成品（如果上次崩在这里）
    part.unlink(missing_ok=True)

    try:
        # 原子写：先 .part，成功后 replace
        if zpath.exists():
            zpath.unlink()
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=compresslevel) as zf:
            for p in files:
                zf.write(p, p.relative_to(src_dir))
        os.replace(part, zpath)

        # sha256：生成 + 读回自检（自检失败会在这里抛错）
        try:
            digest = write_sha256(zpath)
        except Exception:
            # 自检没过 → 这次产物也不要了
            zpath.unlink(missing_ok=True)
            raise
        return zpath, digest
    except BaseException:
        # 半成品一律清掉，不留 .part / 对不上号的 zip / .sha256
        part.unlink(missing_ok=True)
        sha_path.unlink(missing_ok=True)
        raise


def dry_run_report(
    src_dir: Path,
    dist: Path,
    prefix: str,
    excluded: list[str] | None = None,
) -> None:
    """--dry-run 时的纯打印：将拷多少 / 多大 / 压缩包名 / 排除什么，不写任何文件。"""
    files = [p for p in src_dir.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    stamp = time.strftime("%Y%m%d")
    print(f"[dry-run] 将打包目录：{src_dir}")
    print(f"[dry-run] 将拷 {len(files)} 个文件 / 共 {total / 1024 / 1024:.1f} MB")
    print(f"[dry-run] 将生成 zip：{dist / f'{prefix}-{stamp}.zip'}")
    if excluded:
        print(f"[dry-run] 将排除：{', '.join(excluded)}")
    print("[dry-run] 未写入任何文件。")

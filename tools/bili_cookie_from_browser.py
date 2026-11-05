"""从浏览器（Edge/Chrome）的 cookie 库里自动抠出 B 站 SESSDATA，写进 .env。

原理
    Chromium 系的 cookie 用「v10」方案加密：
      key = DPAPI 保护过的随机密钥（存在 Local State 的 os_crypt.encrypted_key）
      value = b"v10" + nonce(12B) + 密文 + tag(16B)，AES-256-GCM
    Windows 上用 DPAPI（CryptUnprotectData）解开 key，再 AES-GCM 解 cookie。

用法
    python bili_cookie_from_browser.py            # 找 SESSDATA 并写入 .env
    python bili_cookie_from_browser.py --show     # 只显示（不写文件）

注意
    浏览器必须**完全退出**（文件被占用时读不到库）。
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import base64
import ctypes
import ctypes.wintypes as wt
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ENV_FILE = BASE / ".env"

BROWSERS = {
    "Edge": Path.home() / "AppData/Local/Microsoft/Edge/User Data",
    "Chrome": Path.home() / "AppData/Local/Google/Chrome/User Data",
}


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_unprotect(data: bytes) -> bytes:
    blob_in = DATA_BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    )
    if not ok:
        raise OSError("DPAPI 解密失败")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def master_key(user_data: Path) -> bytes | None:
    ls = user_data / "Local State"
    if not ls.is_file():
        return None
    try:
        data = json.loads(ls.read_text(encoding="utf-8", errors="ignore"))
        enc = base64.b64decode(data["os_crypt"]["encrypted_key"])
    except Exception:
        return None
    if enc[:5] == b"DPAPI":
        enc = enc[5:]
    try:
        return dpapi_unprotect(enc)
    except Exception:
        return None


def decrypt_value(key: bytes, enc: bytes) -> str:
    from Crypto.Cipher import AES

    if enc[:3] == b"v10" or enc[:3] == b"v11":
        nonce, payload = enc[3:15], enc[15:]
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        plain = cipher.decrypt_and_verify(payload[:-16], payload[-16:])
        return plain.decode("utf-8", "ignore")
    # 老格式：整个值 DPAPI
    return dpapi_unprotect(enc).decode("utf-8", "ignore")


def read_cookies(db: Path, key: bytes) -> dict[str, dict[str, str]]:
    """返回 {host: {name: value}}（只挑 bilibili）。"""
    out: dict[str, dict[str, str]] = {}
    tmp = Path(tempfile.gettempdir()) / f"cookies_copy_{db.parent.parent.name}.db"
    try:
        shutil.copy2(db, tmp)
    except Exception as exc:
        raise OSError(f"cookie 库被占用（浏览器没关干净）：{exc}") from exc

    try:
        con = sqlite3.connect(str(tmp))
        rows = con.execute(
            "SELECT host_key, name, encrypted_value, value FROM cookies WHERE host_key LIKE '%bilibili%'"
        ).fetchall()
        for host, name, enc, plain in rows:
            if plain:
                value = plain
            else:
                try:
                    value = decrypt_value(key, enc)
                except Exception:
                    continue
            out.setdefault(host, {})[name] = value
    finally:
        try:
            tmp.unlink()
        except Exception:
            pass
    return out


def main() -> int:
    show_only = "--show" in sys.argv
    for label, user_data in BROWSERS.items():
        if not user_data.is_dir():
            continue
        profiles = [p for p in user_data.iterdir() if p.is_dir() and (p.name == "Default" or p.name.startswith("Profile "))]
        for prof in profiles:
            db = prof / "Network" / "Cookies"
            if not db.is_file():
                continue
            key = master_key(user_data)
            if not key:
                print(f"   [{label}/{prof.name}] 拿不到解密密钥（Local State 缺失或异常）")
                continue
            try:
                cookies = read_cookies(db, key)
            except OSError as exc:
                print(f"   [{label}/{prof.name}] {exc}")
                continue
            hits = {h: c for h, c in cookies.items() if "SESSDATA" in c}
            if not hits:
                continue
            for host, c in hits.items():
                sess = c.get("SESSDATA", "")
                print(f"   ✅ [{label}/{prof.name}] {host} SESSDATA: {sess[:8]}…（{len(sess)} 字）")
                if not show_only:
                    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.is_file() else ""
                    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("BILI_SESSDATA=")]
                    lines.append(f"BILI_SESSDATA={sess}")
                    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    print(f"      已写入 {ENV_FILE.name}（其它行没动）")
                return 0
    print("   没找到 bilibili 的 SESSDATA —— 可能没登录过，或浏览器没完全退出")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

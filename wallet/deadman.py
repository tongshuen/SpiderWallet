"""
SpiderWallet — 死人开关（Dead Man's Switch）。

与 SpiderChat 的死人开关不同：SpiderWallet 没有聊天功能，因此本模块
**只清空本地数据**（钱包私钥/助记词、地址、配置、PIN 设置），
**绝不发送任何网络警告消息**。

触发方式：
1. 超时触发：连续 N 天（可配置，默认 7 天）未成功解锁钱包，启动时自动清空。
2. 手动触发：用户在设置页点击“立即清空所有数据”。

时间戳：每次成功解锁（wallet.pin.authenticate 返回 "unlock"）后调用
update_last_unlock()。启动时由 GUI 调用 check_expired() 判断是否擦除。
"""

import os
import time
import json

from wallet.storage import DATA_DIR, CONFIG_FILE, WALLET_FILE, ensure_data_dir
from wallet.pin import PIN_FILE

DEFAULT_GRACE_DAYS = 7


def _config_path() -> str:
    return os.path.join(DATA_DIR, CONFIG_FILE)


def _read_config() -> dict:
    try:
        with open(_config_path()) as f:
            return json.load(f)
    except Exception:
        return {}


def _write_config(config: dict):
    ensure_data_dir()
    tmp = _config_path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    os.replace(tmp, _config_path())


def _load_deadman_config() -> dict:
    cfg = _read_config()
    dm = cfg.get("deadman_switch", {})
    return {
        "enabled": bool(dm.get("enabled", False)),
        "grace_days": int(dm.get("grace_days", DEFAULT_GRACE_DAYS)),
        "last_unlock": float(dm.get("last_unlock", 0)),
    }


def _save_deadman_config(dm: dict):
    config = _read_config()
    config["deadman_switch"] = dm
    _write_config(config)


# ===== 配置读写 =====

def is_enabled() -> bool:
    return _load_deadman_config()["enabled"]


def set_enabled(enabled: bool):
    """启用死人开关时，把时钟重置为当前时刻（宽限期从启用起算）。"""
    dm = _load_deadman_config()
    dm["enabled"] = bool(enabled)
    if enabled:
        dm["last_unlock"] = time.time()
    _save_deadman_config(dm)


def get_grace_days() -> int:
    return _load_deadman_config()["grace_days"]


def set_grace_days(days: int):
    days = int(days)
    if days < 1:
        days = 1
    dm = _load_deadman_config()
    dm["grace_days"] = days
    _save_deadman_config(dm)


def get_last_unlock() -> float:
    return _load_deadman_config()["last_unlock"]


def update_last_unlock():
    """每次成功解锁钱包后调用，刷新最后解锁时间戳。"""
    dm = _load_deadman_config()
    dm["last_unlock"] = time.time()
    _save_deadman_config(dm)


# ===== 触发判断 =====

def check_expired() -> bool:
    """
    是否已超过宽限期，应执行擦除。
    未启用时永远返回 False；从未记录解锁时间时不立即触发（避免刚启用即清空）。
    """
    dm = _load_deadman_config()
    if not dm["enabled"]:
        return False
    if dm["last_unlock"] <= 0:
        return False
    elapsed_days = (time.time() - dm["last_unlock"]) / 86400.0
    return elapsed_days >= dm["grace_days"]


# ===== 擦除 =====

def wipe_all_data():
    """
    删除所有钱包本地数据文件（保留程序本身）。

    删除清单：
    - wallet.enc   钱包密文（助记词/私钥/地址）
    - pin.json     PIN 哈希与 salt
    - config.json  配置（含死人开关、自定义链、API 设置）
    - 数据目录下其余普通文件（兜底，含未来新增的 db/json）

    安全删除：先用随机字节覆写文件内容，再 unlink。
    本函数不发起任何网络请求、不发送任何消息。
    """
    targets = [
        os.path.join(DATA_DIR, WALLET_FILE),
        os.path.join(DATA_DIR, CONFIG_FILE),
        os.path.join(DATA_DIR, PIN_FILE),
    ]

    # 兜底：数据目录下所有普通文件一并擦除
    if os.path.isdir(DATA_DIR):
        for fname in os.listdir(DATA_DIR):
            fp = os.path.join(DATA_DIR, fname)
            if os.path.isfile(fp) and fp not in targets:
                targets.append(fp)

    for fp in targets:
        if not os.path.exists(fp):
            continue
        try:
            size = os.path.getsize(fp)
            if size > 0:
                with open(fp, "rb+") as f:
                    f.write(os.urandom(size))
            os.remove(fp)
        except Exception:
            try:
                os.remove(fp)
            except Exception:
                pass

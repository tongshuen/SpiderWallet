"""
SpiderWallet — PIN 安全模块（三套 PIN 策略，与 SpiderChat 一致）。

三套 PIN：
- 解锁 PIN：默认 8 位纯数字，可选 10/12/16 位，不可为回文数。钱包密文的解密密钥由其派生。
- 胁迫 PIN：独立 salt + hash 存储，与解锁 PIN 保持数字大小关系（防正序/倒序暴力破解）。
- 反向 PIN：解锁 PIN 的倒序数字，无需单独设置，输入后触发与胁迫 PIN 完全相同的擦除效果。

安全模型：
- PIN 本身不落盘，仅以 PBKDF2-HMAC-SHA256（随机 16 字节 salt）哈希形式存入 pin.json。
- 解锁域：解锁 PIN 派生密钥，用于解密 wallet.enc（见 wallet.core.encrypt_wallet）。
- 胁迫域：胁迫 PIN / 反向 PIN 不持有任何可解密数据，命中即调用 wallet.deadman.wipe_all_data()。
- 对外行为统一为“PIN 错误”，攻击者无法分辨是解锁失败还是触发了擦除。
"""

import os
import json
import hmac
import base64
import hashlib

from wallet.storage import DATA_DIR, ensure_data_dir

# pin.json 与 wallet.enc / config.json 同目录
PIN_FILE = "pin.json"

SALT_SIZE = 16
PBKDF2_ITERATIONS = 600000

# ===== PIN 策略常量 =====
DEFAULT_PIN_LENGTH = 8
VALID_PIN_LENGTHS = (8, 10, 12, 16)


def _pin_path() -> str:
    return os.path.join(DATA_DIR, PIN_FILE)


# ===== 纯函数策略（移植自 SpiderChat identity.py）=====

def validate_pin_format(pin: str) -> tuple:
    """校验 PIN 格式：纯数字 + 合法长度。返回 (是否合法, 错误消息)。"""
    if not isinstance(pin, str) or not pin.isdigit():
        return False, "PIN 必须为纯数字"
    if len(pin) not in VALID_PIN_LENGTHS:
        return False, f"PIN 长度必须为 {'/'.join(map(str, VALID_PIN_LENGTHS))} 位（当前 {len(pin)} 位）"
    return True, ""


def is_palindrome(pin: str) -> bool:
    """判断 PIN 是否为回文数（正序 == 倒序）。"""
    return pin == pin[::-1]


def reverse_pin(pin: str) -> str:
    """返回 PIN 的倒序数字字符串。"""
    return pin[::-1]


def validate_duress_against_unlock(unlock_pin: str, duress_pin: str) -> tuple:
    """
    校验胁迫 PIN 与解锁 PIN 的关系（防正序/倒序暴力破解）。

    规则：
    1. 解锁 PIN 不可是回文数（否则倒序 == 正序，无法区分）。
    2. 若倒序(unlock) < unlock，则 duress 必须 > unlock。
    3. 若倒序(unlock) > unlock，则 duress 必须 < unlock。
    4. 胁迫 PIN 不能等于解锁 PIN 或其倒序。

    这样胁迫 PIN 与倒序密码始终分列解锁 PIN 两侧，
    无论从 0000... 正序还是从 9999... 倒序暴力，都会先碰到擦除触发器。

    返回 (是否合法, 错误消息)。
    """
    if is_palindrome(unlock_pin):
        return False, "解锁 PIN 不可是回文数（否则倒序密码与解锁密码相同，无法区分）"

    rev = reverse_pin(unlock_pin)
    unlock_num = int(unlock_pin)
    rev_num = int(rev)
    duress_num = int(duress_pin)

    if duress_pin == unlock_pin:
        return False, "胁迫 PIN 不能与解锁 PIN 相同"
    if duress_pin == rev:
        return False, "胁迫 PIN 不能与解锁 PIN 的倒序相同（两者都会触发擦除，无需重复设置）"

    if rev_num < unlock_num:
        if duress_num <= unlock_num:
            return False, (f"解锁 PIN 的倒序（{rev}）小于解锁 PIN（{unlock_pin}），"
                           f"胁迫 PIN 必须大于解锁 PIN（防正序/倒序暴力破解）")
    else:  # rev_num > unlock_num（已排除回文，不可能相等）
        if duress_num >= unlock_num:
            return False, (f"解锁 PIN 的倒序（{rev}）大于解锁 PIN（{unlock_pin}），"
                           f"胁迫 PIN 必须小于解锁 PIN（防正序/倒序暴力破解）")

    return True, ""


# ===== 哈希与恒定时间比对 =====

def _generate_salt() -> bytes:
    """生成密码学安全的随机盐值。"""
    return os.urandom(SALT_SIZE)


def _hash_pin(pin: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256", pin.encode("utf-8"), salt, iterations, dklen=32
    )


def _safe_equal(a: bytes, b: bytes) -> bool:
    """恒定时间比较，防时序侧信道。"""
    if len(a) != len(b):
        return False
    return hmac.compare_digest(a, b)


def _atomic_write_json(path: str, data: dict):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# ===== 生命周期 =====

def pin_exists() -> bool:
    """pin.json 是否存在（即钱包是否已完成 PIN 初始化）。"""
    return os.path.exists(_pin_path())


def load_pin_data() -> dict:
    """读取 pin.json；不存在或损坏时返回空 dict。"""
    path = _pin_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def setup_pins(unlock_pin: str, duress_pin: str) -> tuple:
    """
    首次设置解锁 PIN 与胁迫 PIN。

    校验通过后，为两者分别生成独立 salt 并以 PBKDF2 哈希写入 pin.json。
    钱包密文随后由调用方用解锁 PIN 加密（save_wallet）。
    返回 (是否成功, 消息)。
    """
    ok, msg = validate_pin_format(unlock_pin)
    if not ok:
        return False, "解锁 PIN：" + msg
    ok, msg = validate_pin_format(duress_pin)
    if not ok:
        return False, "胁迫 PIN：" + msg
    ok, msg = validate_duress_against_unlock(unlock_pin, duress_pin)
    if not ok:
        return False, msg

    ensure_data_dir()
    unlock_salt = _generate_salt()
    duress_salt = _generate_salt()
    data = {
        "pin_length": len(unlock_pin),
        "kdf_iterations": PBKDF2_ITERATIONS,
        "unlock_pin_salt": base64.b64encode(unlock_salt).decode(),
        "unlock_pin_hash": base64.b64encode(
            _hash_pin(unlock_pin, unlock_salt)).decode(),
        "duress_salt": base64.b64encode(duress_salt).decode(),
        "duress_pin_hash": base64.b64encode(
            _hash_pin(duress_pin, duress_salt)).decode(),
        "has_duress_pin": True,
    }
    _atomic_write_json(_pin_path(), data)
    return True, "PIN 设置成功"


def verify_unlock_pin(pin: str) -> bool:
    """比对解锁 PIN 哈希（仅比对，不解密）。"""
    data = load_pin_data()
    stored = data.get("unlock_pin_hash")
    if not stored:
        return False
    try:
        salt = base64.b64decode(data["unlock_pin_salt"])
        stored_hash = base64.b64decode(stored)
        iters = data.get("kdf_iterations", PBKDF2_ITERATIONS)
        return _safe_equal(_hash_pin(pin, salt, iters), stored_hash)
    except Exception:
        return False


def verify_duress_pin(pin: str) -> bool:
    """比对胁迫 PIN 哈希（独立 salt，不解密任何数据）。"""
    data = load_pin_data()
    if not data.get("has_duress_pin") or not data.get("duress_pin_hash"):
        return False
    try:
        salt = base64.b64decode(data["duress_salt"])
        stored_hash = base64.b64decode(data["duress_pin_hash"])
        iters = data.get("kdf_iterations", PBKDF2_ITERATIONS)
        return _safe_equal(_hash_pin(pin, salt, iters), stored_hash)
    except Exception:
        return False


def is_reverse_input(pin: str) -> bool:
    """输入是否为解锁 PIN 的倒序（即反向输入密码）。"""
    return verify_unlock_pin(reverse_pin(pin))


def is_duress_trigger(pin: str) -> bool:
    """
    输入是否触发胁迫流程（满足任一）：
    1. 命中胁迫 PIN 哈希；
    2. 输入的倒序命中解锁 PIN 哈希（反向输入）。
    """
    if verify_duress_pin(pin):
        return True
    if is_reverse_input(pin):
        return True
    return False


def authenticate(pin: str) -> str:
    """
    统一认证入口。返回：
    - "unlock"  命中解锁 PIN（调用方应据此解密钱包）
    - "duress"  命中胁迫 PIN 或反向输入（调用方应静默擦除数据）
    - "invalid" PIN 错误
    """
    if verify_unlock_pin(pin):
        return "unlock"
    if is_duress_trigger(pin):
        return "duress"
    return "invalid"


def change_unlock_pin(old_unlock: str, new_unlock: str, new_duress: str) -> tuple:
    """
    修改解锁 PIN 与胁迫 PIN（需验证旧解锁 PIN）。

    注意：钱包密文仍以旧 PIN 加密，调用方在成功后需用 new_unlock 重新
    save_wallet。本函数仅负责 pin.json 的轮换。
    返回 (是否成功, 消息)。
    """
    if not verify_unlock_pin(old_unlock):
        return False, "原解锁 PIN 不正确"

    ok, msg = validate_pin_format(new_unlock)
    if not ok:
        return False, "新解锁 PIN：" + msg
    ok, msg = validate_pin_format(new_duress)
    if not ok:
        return False, "新胁迫 PIN：" + msg
    ok, msg = validate_duress_against_unlock(new_unlock, new_duress)
    if not ok:
        return False, msg

    data = load_pin_data()
    unlock_salt = _generate_salt()
    duress_salt = _generate_salt()
    data["pin_length"] = len(new_unlock)
    data["kdf_iterations"] = PBKDF2_ITERATIONS
    data["unlock_pin_salt"] = base64.b64encode(unlock_salt).decode()
    data["unlock_pin_hash"] = base64.b64encode(
        _hash_pin(new_unlock, unlock_salt)).decode()
    data["duress_salt"] = base64.b64encode(duress_salt).decode()
    data["duress_pin_hash"] = base64.b64encode(
        _hash_pin(new_duress, duress_salt)).decode()
    data["has_duress_pin"] = True
    _atomic_write_json(_pin_path(), data)
    return True, "PIN 修改成功"

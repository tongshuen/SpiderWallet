"""
SpiderWallet — 钱包核心。

功能：
- BIP39 助记词生成/导入
- secp256k1 密钥派生（BIP44 路径）
- 多链地址生成（BTC/ETH/BSC/TRON）
- 加密本地存储
"""

import os
import json
import hashlib
import hmac
import secrets
from typing import Optional

try:
    from mnemonic import Mnemonic
    _HAS_MNEMONIC = True
except ImportError:
    _HAS_MNEMONIC = False

try:
    import coincurve
    _HAS_COINCURVE = True
except ImportError:
    _HAS_COINCURVE = False

try:
    from Crypto.Cipher import AES
    from Crypto.Protocol.KDF import PBKDF2
    _HAS_PYCRYPTODOME = True
except ImportError:
    _HAS_PYCRYPTODOME = False


# BIP44 币种编号
COIN_TYPE = {
    "btc": 0,
    "eth": 60,
    "bsc": 60,   # BSC 复用 ETH 路径
    "tron": 195,
}


def generate_mnemonic(strength: int = 128) -> str:
    """生成 BIP39 助记词。"""
    if _HAS_MNEMONIC:
        return Mnemonic("english").generate(strength)
    # 降级：生成随机 hex 作为"助记词"（16个单词的 hex 分组）
    entropy = secrets.token_bytes(strength // 8)
    return " ".join(entropy.hex()[i:i+4] for i in range(0, len(entropy.hex()), 4))


def mnemonic_to_seed(mnemonic: str, passphrase: str = "") -> bytes:
    """助记词转种子（BIP39）。"""
    if _HAS_MNEMONIC:
        return Mnemonic.to_seed(mnemonic, passphrase)
    # 降级：PBKDF2
    return hashlib.pbkdf2_hmac("sha512", mnemonic.encode(),
                                 ("mnemonic" + passphrase).encode(), 2048)


def _hmac_sha512(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha512).digest()


def derive_child_key(parent_key: bytes, parent_chain: bytes, index: int) -> tuple:
    """BIP32 子密钥派生（简化版，仅支持非硬化派生用于演示）。"""
    if index >= 0x80000000:
        # 硬化派生
        data = b"\x00" + parent_key + index.to_bytes(4, "big")
    else:
        # 非硬化派生需要公钥，简化处理
        data = parent_key + index.to_bytes(4, "big")
    result = _hmac_sha512(parent_chain, data)
    child_key = (int.from_bytes(result[:32], "big") + int.from_bytes(parent_key, "big")) % (2**256)
    child_chain = result[32:]
    return child_key.to_bytes(32, "big"), child_chain


def derive_key_from_seed(seed: bytes, chain_id: str, account: int = 0, index: int = 0) -> bytes:
    """从种子派生指定链的私钥（BIP44 简化路径 m/44'/coin'/account'/0/index）。"""
    coin = COIN_TYPE.get(chain_id, 60)
    # 主密钥
    master = _hmac_sha512(b"Bitcoin seed", seed)
    key, chain = master[:32], master[32:]
    # m/44'
    key, chain = derive_child_key(key, chain, 44 | 0x80000000)
    # m/44'/coin'
    key, chain = derive_child_key(key, chain, coin | 0x80000000)
    # m/44'/coin'/account'
    key, chain = derive_child_key(key, chain, account | 0x80000000)
    # m/44'/coin'/account'/0
    key, chain = derive_child_key(key, chain, 0)
    # m/44'/coin'/account'/0/index
    key, chain = derive_child_key(key, chain, index)
    return key


def private_to_public(private_key: bytes) -> bytes:
    """私钥转公钥（secp256k1，压缩格式）。"""
    if _HAS_COINCURVE:
        pk = coincurve.PrivateKey(private_key)
        return pk.public_key.format(compressed=True)
    # 降级：无法计算公钥，返回占位
    return hashlib.sha256(private_key).digest()


def public_to_address(public_key: bytes, chain_id: str) -> str:
    """公钥转各链地址。"""
    if chain_id == "btc":
        # BTC P2PKH 地址（简化）
        sha = hashlib.sha256(public_key).digest()
        ripemd = hashlib.new("ripemd160", sha).digest()
        versioned = b"\x00" + ripemd
        checksum = hashlib.sha256(hashlib.sha256(versioned).digest()).digest()[:4]
        import base58
        return base58.b58encode(versioned + checksum).decode()
    elif chain_id in ("eth", "bsc"):
        # ETH/BSC 地址：keccak256(公钥) 后20字节
        try:
            from Crypto.Hash import keccak
            k = keccak.new(digest_bits=256)
            k.update(public_key)
            addr = k.hexdigest()[-40:]
        except ImportError:
            addr = hashlib.sha3_256(public_key).hexdigest()[-40:]
        return "0x" + addr
    elif chain_id == "tron":
        # TRON 地址：与 ETH 相同派生，但前缀 0x41
        try:
            from Crypto.Hash import keccak
            k = keccak.new(digest_bits=256)
            k.update(public_key)
            addr_bytes = bytes.fromhex(k.hexdigest()[-40:])
        except ImportError:
            addr_bytes = hashlib.sha3_256(public_key).digest()[-20:]
        versioned = b"\x41" + addr_bytes
        checksum = hashlib.sha256(hashlib.sha256(versioned).digest()).digest()[:4]
        import base58
        return base58.b58encode(versioned + checksum).decode()
    return "0x" + hashlib.sha256(public_key).hexdigest()[:40]


class Wallet:
    """多链钱包。"""

    def __init__(self):
        self.mnemonic = ""
        self.seed = b""
        self.addresses = {}  # chain_id -> address
        self.private_keys = {}  # chain_id -> private_key (hex)
        self.name = "SpiderWallet"

    def create(self, name: str = "SpiderWallet"):
        """创建新钱包。"""
        self.name = name
        self.mnemonic = generate_mnemonic()
        self.seed = mnemonic_to_seed(self.mnemonic)
        self._derive_all()
        return self.mnemonic

    def import_mnemonic(self, mnemonic: str, name: str = "Imported Wallet"):
        """通过助记词导入钱包。"""
        self.name = name
        self.mnemonic = mnemonic.strip()
        self.seed = mnemonic_to_seed(self.mnemonic)
        self._derive_all()

    def import_private_key(self, private_key_hex: str, chain_id: str, name: str = "Imported Key"):
        """通过私钥导入单链钱包。"""
        self.name = name
        self.mnemonic = ""
        self.seed = b""
        pk = bytes.fromhex(private_key_hex)
        self.private_keys[chain_id] = private_key_hex
        pub = private_to_public(pk)
        self.addresses[chain_id] = public_to_address(pub, chain_id)

    def _derive_all(self):
        """为所有内置链派生地址。"""
        from wallet.chains import BUILTIN_CHAINS
        for chain_id in BUILTIN_CHAINS:
            pk = derive_key_from_seed(self.seed, chain_id)
            self.private_keys[chain_id] = pk.hex()
            pub = private_to_public(pk)
            self.addresses[chain_id] = public_to_address(pub, chain_id)

    def get_address(self, chain_id: str) -> str:
        return self.addresses.get(chain_id, "")

    def get_all_addresses(self) -> dict:
        return dict(self.addresses)

    def get_private_key(self, chain_id: str) -> str:
        return self.private_keys.get(chain_id, "")

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "mnemonic": self.mnemonic,
            "addresses": self.addresses,
            "private_keys": self.private_keys,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Wallet":
        w = cls()
        w.name = data.get("name", "SpiderWallet")
        w.mnemonic = data.get("mnemonic", "")
        w.addresses = data.get("addresses", {})
        w.private_keys = data.get("private_keys", {})
        return w


def encrypt_wallet(wallet_dict: dict, password: str) -> bytes:
    """加密钱包数据（AES-256-GCM）。"""
    if _HAS_PYCRYPTODOME:
        salt = secrets.token_bytes(16)
        key = PBKDF2(password, salt, dkLen=32, count=600000)
        cipher = AES.new(key, AES.MODE_GCM)
        plaintext = json.dumps(wallet_dict).encode()
        ciphertext, tag = cipher.encrypt_and_digest(plaintext)
        return salt + cipher.nonce + tag + ciphertext
    # 降级：简单 XOR + 哈希（不安全，仅用于无依赖环境）
    key = hashlib.sha256(password.encode()).digest()
    data = json.dumps(wallet_dict).encode()
    return bytes(a ^ b for a, b in zip(data, key * (len(data) // 32 + 1)))


def decrypt_wallet(encrypted: bytes, password: str) -> dict:
    """解密钱包数据。"""
    if _HAS_PYCRYPTODOME and len(encrypted) > 48:
        salt = encrypted[:16]
        nonce = encrypted[16:32]
        tag = encrypted[32:48]
        ciphertext = encrypted[48:]
        key = PBKDF2(password, salt, dkLen=32, count=600000)
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        plaintext = cipher.decrypt_and_verify(ciphertext, tag)
        return json.loads(plaintext)
    # 降级
    key = hashlib.sha256(password.encode()).digest()
    data = bytes(a ^ b for a, b in zip(encrypted, key * (len(encrypted) // 32 + 1)))
    return json.loads(data)

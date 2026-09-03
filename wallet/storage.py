"""
SpiderWallet — 加密本地存储。
"""

import os
import json
from wallet.core import encrypt_wallet, decrypt_wallet, Wallet

DATA_DIR = os.path.join(os.path.expanduser("~"), ".spiderwallet")
WALLET_FILE = "wallet.enc"
CONFIG_FILE = "config.json"


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def save_wallet(wallet: Wallet, password: str):
    ensure_data_dir()
    encrypted = encrypt_wallet(wallet.to_dict(), password)
    with open(os.path.join(DATA_DIR, WALLET_FILE), "wb") as f:
        f.write(encrypted)


def load_wallet(password: str) -> Wallet:
    path = os.path.join(DATA_DIR, WALLET_FILE)
    if not os.path.exists(path):
        raise FileNotFoundError("钱包文件不存在")
    with open(path, "rb") as f:
        encrypted = f.read()
    data = decrypt_wallet(encrypted, password)
    return Wallet.from_dict(data)


def wallet_exists() -> bool:
    return os.path.exists(os.path.join(DATA_DIR, WALLET_FILE))


def save_config(config: dict):
    ensure_data_dir()
    with open(os.path.join(DATA_DIR, CONFIG_FILE), "w") as f:
        json.dump(config, f, indent=2)


def load_config() -> dict:
    path = os.path.join(DATA_DIR, CONFIG_FILE)
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}

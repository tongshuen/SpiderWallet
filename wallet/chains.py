"""
SpiderWallet — 链定义与注册表。

内置主流链：BTC、ETH、BSC、TRON
其他链通过 CustomChain 用户自行配置 RPC 端点。
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ChainConfig:
    """链配置。"""
    chain_id: str           # 唯一标识，如 "btc", "eth", "bsc", "tron"
    name: str               # 显示名称
    symbol: str             # 原生代币符号
    decimals: int           # 原生代币精度
    rpc_url: str            # RPC 节点 URL
    explorer_url: str = ""  # 区块浏览器 URL
    is_testnet: bool = False
    extra: dict = field(default_factory=dict)


# 内置链配置
BUILTIN_CHAINS = {
    "btc": ChainConfig(
        chain_id="btc",
        name="Bitcoin",
        symbol="BTC",
        decimals=8,
        rpc_url="https://blockstream.info/api",
        explorer_url="https://blockstream.info",
    ),
    "eth": ChainConfig(
        chain_id="eth",
        name="Ethereum",
        symbol="ETH",
        decimals=18,
        rpc_url="https://eth.llamarpc.com",
        explorer_url="https://etherscan.io",
    ),
    "bsc": ChainConfig(
        chain_id="bsc",
        name="BNB Chain",
        symbol="BNB",
        decimals=18,
        rpc_url="https://bsc-dataseed.binance.org",
        explorer_url="https://bscscan.com",
    ),
    "tron": ChainConfig(
        chain_id="tron",
        name="TRON",
        symbol="TRX",
        decimals=6,
        rpc_url="https://api.trongrid.io",
        explorer_url="https://tronscan.org",
    ),
}


class ChainRegistry:
    """链注册表，管理内置链和用户自定义链。"""

    def __init__(self):
        self._chains = dict(BUILTIN_CHAINS)
        self._custom_chains = {}

    def get(self, chain_id: str) -> Optional[ChainConfig]:
        return self._chains.get(chain_id) or self._custom_chains.get(chain_id)

    def list_all(self) -> list:
        return list(self._chains.values()) + list(self._custom_chains.values())

    def list_builtin(self) -> list:
        return list(BUILTIN_CHAINS.values())

    def list_custom(self) -> list:
        return list(self._custom_chains.values())

    def add_custom(self, config: ChainConfig):
        """添加用户自定义链。chain_id 不能与内置链冲突。"""
        if config.chain_id in BUILTIN_CHAINS:
            raise ValueError(f"链 ID '{config.chain_id}' 已被内置链占用")
        self._custom_chains[config.chain_id] = config

    def remove_custom(self, chain_id: str):
        if chain_id in self._custom_chains:
            del self._custom_chains[chain_id]

    def load_custom(self, custom_list: list):
        """从配置列表加载自定义链。"""
        self._custom_chains = {}
        for item in custom_list:
            cfg = ChainConfig(**item)
            self._custom_chains[cfg.chain_id] = cfg

    def export_custom(self) -> list:
        """导出自定义链配置列表。"""
        return [vars(c) for c in self._custom_chains.values()]


# 全局注册表
registry = ChainRegistry()

"""
SpiderWallet — 本地 HTTP API 服务器。

提供：
- GET  /api/addresses         → 返回钱包中所有链的地址（用于 SpiderChat 地址自动补全）
- GET  /api/supported_chains  → 返回内置链 + 自定义链及其原生代币（SpiderChat 跳转前预检）
- POST /api/open               → 接收加密货币卡片信息，打开钱包并自动填充
- GET  /api/info               → 钱包基本信息
"""

import json
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

from wallet.storage import load_config, save_config


class WalletAPIHandler(BaseHTTPRequestHandler):
    wallet_ref = None  # 由启动时注入

    def log_message(self, format, *args):
        pass

    def _send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path == "/api/info":
            self._send_json(200, {
                "name": "SpiderWallet",
                "version": "1.0.0",
                "wallet_loaded": self.wallet_ref is not None and self.wallet_ref.wallet is not None,
            })
            return

        if path == "/api/addresses":
            if not self.wallet_ref or not self.wallet_ref.wallet:
                self._send_json(200, {"addresses": [], "error": "钱包未解锁"})
                return
            addresses = self.wallet_ref.wallet.get_all_addresses()
            result = []
            for chain_id, addr in addresses.items():
                if addr:
                    result.append({"chain": chain_id, "address": addr})
            self._send_json(200, {"addresses": result})
            return

        if path == "/api/supported_chains":
            self._send_json(200, build_supported_chains(self.wallet_ref))
            return

        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path == "/api/open":
            length = int(self.headers.get("Content-Length", 0))
            try:
                data = json.loads(self.rfile.read(length))
            except Exception:
                self._send_json(400, {"error": "invalid JSON"})
                return

            currency = data.get("currency", "")
            address = data.get("address", "")
            network = data.get("network", "")

            # 在钱包中显示接收到的卡片信息
            if self.wallet_ref:
                self.wallet_ref.pending_crypto_card = {
                    "currency": currency,
                    "address": address,
                    "network": network,
                }
                # 尝试将窗口置顶
                try:
                    self.wallet_ref.root.lift()
                    self.wallet_ref.root.focus_force()
                except Exception:
                    pass

            self._send_json(200, {"success": True, "message": "已接收卡片信息"})
            return

        self._send_json(404, {"error": "not found"})


class WalletAPIServer:
    def __init__(self, wallet_app, port=8766):
        self.wallet_app = wallet_app
        self.port = port
        self._server = None
        self._thread = None
        self._running = False

    def start(self):
        if self._running:
            return False
        WalletAPIHandler.wallet_ref = self.wallet_app
        try:
            self._server = HTTPServer(("127.0.0.1", self.port), WalletAPIHandler)
            self._running = True
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return True
        except OSError:
            return False

    def stop(self):
        if not self._running:
            return
        self._running = False
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        self._server = None
        self._thread = None


def get_api_config():
    config = load_config()
    api_cfg = config.get("wallet_api", {})
    return {
        "enabled": api_cfg.get("enabled", True),
        "port": api_cfg.get("port", 8766),
    }


def save_api_config(enabled=True, port=8766):
    config = load_config()
    config["wallet_api"] = {"enabled": enabled, "port": port}
    save_config(config)


def build_supported_chains(wallet_app=None) -> dict:
    """
    汇总钱包支持的全部链，供 SpiderChat 跳转前预检链/币支持。

    返回 {"chains": [{"chain_id", "name", "symbol", "tokens": [...]}, ...]}

    - 覆盖 BUILTIN_CHAINS（内置）+ registry.list_custom()（用户自定义）。
      registry.list_all() 已合并两者。
    - 每条链的 tokens 至少包含原生代币 symbol。
    - 若钱包后续实现代币管理（wallet.tokens = {chain_id: [symbol,...]}），
      已添加的代币合约/符号也会一并列出。
    """
    from wallet.chains import registry

    # 钱包已添加的代币（若有代币管理），形态：{chain_id: [token_symbol, ...]}
    extra_tokens = {}
    wallet = getattr(wallet_app, "wallet", None) if wallet_app else None
    if wallet is not None:
        token_map = getattr(wallet, "tokens", None)
        if isinstance(token_map, dict):
            extra_tokens = token_map

    chains_out = []
    for chain in registry.list_all():
        tokens = [chain.symbol]
        for tok in extra_tokens.get(chain.chain_id, []):
            if isinstance(tok, str) and tok and tok not in tokens:
                tokens.append(tok)
        chains_out.append({
            "chain_id": chain.chain_id,
            "name": chain.name,
            "symbol": chain.symbol,
            "tokens": tokens,
        })

    return {"chains": chains_out}

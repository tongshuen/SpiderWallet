"""
SpiderWallet — SpiderChat API 集成客户端。

通过 SpiderChat 的 HTTP API 与 SpiderChat 通信：
- 获取钱包地址列表（用于地址自动补全）
- 接收加密货币卡片时跳转并自动填充
"""

import json
import urllib.request
import urllib.error
from typing import Optional


class SpiderChatAPI:
    """SpiderChat HTTP API 客户端。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765, api_key: str = ""):
        self.host = host
        self.port = port
        self.api_key = api_key
        self._base_url = f"http://{host}:{port}"

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.port > 0)

    def _request(self, method: str, path: str, data: dict = None) -> Optional[dict]:
        url = self._base_url + path
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        body = json.dumps(data).encode() if data else None
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read())
        except Exception:
            return None

    def get_profile(self) -> Optional[dict]:
        """获取 SpiderChat 用户资料。"""
        result = self._request("GET", "/api/profile")
        if result and result.get("success"):
            return result.get("data")
        return None

    def get_contacts(self) -> list:
        """获取联系人列表。"""
        result = self._request("GET", "/api/contacts")
        if result and result.get("success"):
            return result.get("data", [])
        return []

    def send_message(self, to_uuid: str, text: str) -> bool:
        """发送消息到 SpiderChat。"""
        result = self._request("POST", "/api/messages/send",
                               {"to_uuid": to_uuid, "text": text})
        return bool(result and result.get("success"))

    def test_connection(self) -> tuple:
        """测试 API 连接。返回 (ok, message)。"""
        result = self._request("GET", "/api/info")
        if result:
            return True, f"连接成功: {result.get('name', 'Spider API')}"
        return False, "无法连接到 SpiderChat API"


# 全局实例
spiderchat_api = SpiderChatAPI()

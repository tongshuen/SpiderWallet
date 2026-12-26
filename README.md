# SpiderWallet

一个轻量级多链加密货币钱包，Python 实现，CTK（默认）+ TK（降级）界面。

## 特性

- **多链支持**：内置 Bitcoin (BTC)、Ethereum (ETH)、BNB Chain (BSC)、TRON (TRX)
- **自定义链**：通过配置 RPC 端点添加任意 EVM 兼容链
- **钱包管理**：BIP39 助记词创建/导入、私钥导入、AES-256 加密本地存储
- **多链地址**：BIP44 路径派生，一个助记词管理所有链地址
- **SpiderChat 集成**：通过 SpiderChat HTTP API 实现地址自动补全和加密货币卡片联动
- **双界面**：customtkinter 现代化界面（默认），tkinter 降级界面（无依赖时）

## 安装

```bash
pip install -r requirements.txt
```

### 依赖说明

- `customtkinter` — 现代化 GUI（可选，缺失时自动降级到 tkinter）
- `mnemonic` — BIP39 助记词（可选，缺失时使用降级方案）
- `coincurve` — secp256k1 密钥操作（可选，缺失时使用降级方案）
- `pycryptodome` — AES 加密和 Keccak 哈希（推荐，缺失时使用降级方案）
- `base58` — Base58 地址编码（BTC/TRON 地址需要）

## 使用

```bash
python main.py
```

首次使用：
1. 点击"创建钱包"，设置密码
2. **务必备份显示的助记词**（丢失无法找回）
3. 钱包创建后自动派生所有内置链地址

### SpiderChat 集成

1. 在 SpiderChat 的"实验性功能"中启用 HTTP API
2. 创建一个 API Key（至少需要 `profile:read` 和 `contacts:read` 权限）
3. 在 SpiderWallet 的"设置"中填入 SpiderChat API 地址、端口和 Key
4. 点击"测试连接"确认连通

集成后：
- SpiderChat 中收到的加密货币卡片可点击"跳转到 SW"直接打开 SpiderWallet 并自动填充地址
- SpiderChat 中编辑加密货币卡片的地址栏时，自动补全钱包中的所有地址

## 自定义链

在"自定义链"标签页中点击"添加自定义链"，填入：
- 链 ID（如 `polygon`、`arbitrum`）
- 显示名称
- 代币符号
- RPC URL（EVM 兼容链的 JSON-RPC 端点）

## 安全

- 钱包文件使用 AES-256-GCM 加密存储（需 pycryptodome）
- 密码通过 PBKDF2-HMAC-SHA256（600000 次迭代）派生密钥
- 私钥和助记词仅在内存中解密，不写入明文
- **请勿在不安全的环境中使用，本钱包仅供学习和实验使用**

## 项目结构

```
SpiderWallet/
├── main.py              # 入口（CTK/TK 自动选择）
├── requirements.txt
├── wallet/
│   ├── core.py          # 钱包核心：助记词、密钥派生、地址生成、加密
│   ├── chains.py        # 链定义与注册表（内置链 + 自定义链）
│   ├── storage.py       # 加密本地存储
│   └── api_client.py    # SpiderChat API 集成客户端
└── gui/
    ├── main_window.py   # CTK 主窗口
    └── tk_fallback.py   # TK 降级窗口
```

## 免责声明

详见 [DISCLAIMER.md](DISCLAIMER.md)。使用本软件即表示同意 [EULA.md](EULA.md)。

## 许可证

MIT + No Capture License (MITNC-1.1)，详见 [LICENSE](LICENSE)。

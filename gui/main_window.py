"""
SpiderWallet — CTK 主窗口（默认）。
功能：钱包创建/导入、多链地址管理、余额查询、转账、SpiderChat 集成。
"""

import os
import sys
import json
import customtkinter as ctk
from tkinter import messagebox, simpledialog

from wallet.core import Wallet
from wallet.storage import save_wallet, load_wallet, wallet_exists, save_config, load_config
from wallet.chains import registry, ChainConfig
from wallet.api_client import spiderchat_api

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class SpiderWalletApp:
    def __init__(self):
        self.root = ctk.CTk()
        self.root.title("SpiderWallet")
        self.root.geometry("720x560")
        self.wallet = None
        self.current_chain = "btc"
        self.api_server = None
        self.pending_crypto_card = None
        self._build_ui()
        self._auto_load()
        self._start_api_server()

    def _build_ui(self):
        # 顶部标题
        title_frame = ctk.CTkFrame(self.root)
        title_frame.pack(fill="x", padx=10, pady=5)
        ctk.CTkLabel(title_frame, text="🕷 SpiderWallet", font=("Arial", 18, "bold")).pack(side="left", padx=10, pady=10)

        # 钱包操作按钮
        btn_frame = ctk.CTkFrame(title_frame, fg_color="transparent")
        btn_frame.pack(side="right", padx=5)
        ctk.CTkButton(btn_frame, text="创建钱包", width=90, command=self._create_wallet).pack(side="left", padx=3)
        ctk.CTkButton(btn_frame, text="导入钱包", width=90, command=self._import_wallet).pack(side="left", padx=3)
        ctk.CTkButton(btn_frame, text="设置", width=70, command=self._open_settings).pack(side="left", padx=3)

        # 链选择标签页
        self.tabview = ctk.CTkTabview(self.root)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=5)

        self.chain_tabs = {}
        for chain in registry.list_builtin():
            tab = self.tabview.add(chain.symbol)
            self.chain_tabs[chain.chain_id] = tab
            self._build_chain_tab(tab, chain)

        # 自定义链标签
        self.custom_tab = self.tabview.add("自定义链")
        self._build_custom_tab()

        # 底部状态栏
        self.status_label = ctk.CTkLabel(self.root, text="未加载钱包", text_color="gray")
        self.status_label.pack(pady=5)

    def _build_chain_tab(self, tab, chain: ChainConfig):
        # 地址显示
        addr_frame = ctk.CTkFrame(tab)
        addr_frame.pack(fill="x", padx=10, pady=10)
        ctk.CTkLabel(addr_frame, text=f"{chain.name} ({chain.symbol})", font=("Arial", 12, "bold")).pack(anchor="w", padx=10, pady=5)

        self.addr_labels = getattr(self, "addr_labels", {})
        addr_label = ctk.CTkLabel(addr_frame, text="地址: 未加载钱包", font=("Consolas", 10), wraplength=600)
        addr_label.pack(anchor="w", padx=10, pady=2)
        self.addr_labels[chain.chain_id] = addr_label

        copy_btn = ctk.CTkButton(addr_frame, text="复制地址", width=100,
                                  command=lambda c=chain.chain_id: self._copy_address(c))
        copy_btn.pack(anchor="w", padx=10, pady=5)

        # 余额
        bal_frame = ctk.CTkFrame(tab)
        bal_frame.pack(fill="x", padx=10, pady=5)
        self.bal_labels = getattr(self, "bal_labels", {})
        bal_label = ctk.CTkLabel(bal_frame, text="余额: --", font=("Arial", 14, "bold"))
        bal_label.pack(anchor="w", padx=10, pady=5)
        self.bal_labels[chain.chain_id] = bal_label

        ctk.CTkButton(bal_frame, text="刷新余额", width=100,
                       command=lambda c=chain.chain_id: self._refresh_balance(c)).pack(anchor="w", padx=10, pady=5)

        # 转账
        send_frame = ctk.CTkFrame(tab)
        send_frame.pack(fill="x", padx=10, pady=10)
        ctk.CTkLabel(send_frame, text="转账", font=("Arial", 11, "bold")).pack(anchor="w", padx=10, pady=5)

        ctk.CTkLabel(send_frame, text="目标地址:").pack(anchor="w", padx=10)
        to_entry = ctk.CTkEntry(send_frame, placeholder_text="输入目标地址")
        to_entry.pack(fill="x", padx=10, pady=2)

        amt_frame = ctk.CTkFrame(send_frame, fg_color="transparent")
        amt_frame.pack(fill="x", padx=10, pady=5)
        ctk.CTkLabel(amt_frame, text="金额:").pack(side="left")
        amt_entry = ctk.CTkEntry(amt_frame, width=150, placeholder_text="0.00")
        amt_entry.pack(side="left", padx=5)
        ctk.CTkLabel(amt_frame, text=chain.symbol).pack(side="left")

        ctk.CTkButton(send_frame, text="发送", width=100,
                       command=lambda c=chain.chain_id, t=to_entry, a=amt_entry: self._send_tx(c, t.get(), a.get())).pack(anchor="w", padx=10, pady=10)

    def _build_custom_tab(self):
        frame = ctk.CTkFrame(self.custom_tab)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        ctk.CTkLabel(frame, text="自定义链管理", font=("Arial", 14, "bold")).pack(pady=10)
        ctk.CTkLabel(frame, text="通过配置 RPC 端点添加任意 EVM 兼容链", text_color="gray").pack(pady=5)

        ctk.CTkButton(frame, text="添加自定义链", width=150, command=self._add_custom_chain).pack(pady=10)

        self.custom_list = ctk.CTkTextbox(frame, height=200)
        self.custom_list.pack(fill="both", expand=True, padx=10, pady=10)
        self._refresh_custom_list()

    def _refresh_custom_list(self):
        self.custom_list.delete("1.0", "end")
        chains = registry.list_custom()
        if not chains:
            self.custom_list.insert("end", "暂无自定义链\n")
        for c in chains:
            self.custom_list.insert("end", f"{c.name} ({c.symbol})\n  RPC: {c.rpc_url}\n  链ID: {c.chain_id}\n\n")

    def _add_custom_chain(self):
        chain_id = simpledialog.askstring("自定义链", "链 ID (如 polygon):", parent=self.root)
        if not chain_id:
            return
        name = simpledialog.askstring("自定义链", "显示名称:", parent=self.root) or chain_id
        symbol = simpledialog.askstring("自定义链", "代币符号:", parent=self.root) or "COIN"
        rpc = simpledialog.askstring("自定义链", "RPC URL:", parent=self.root)
        if not rpc:
            messagebox.showerror("错误", "RPC URL 不能为空")
            return
        try:
            cfg = ChainConfig(chain_id=chain_id, name=name, symbol=symbol, decimals=18, rpc_url=rpc)
            registry.add_custom(cfg)
            config = load_config()
            config["custom_chains"] = registry.export_custom()
            save_config(config)
            self._refresh_custom_list()
            messagebox.showinfo("成功", f"已添加自定义链: {name}")
        except Exception as e:
            messagebox.showerror("错误", str(e))

    def _auto_load(self):
        if wallet_exists():
            self.status_label.configure(text="钱包已存在，请输入密码解锁")

    def _create_wallet(self):
        password = simpledialog.askstring("创建钱包", "设置钱包密码:", show="*", parent=self.root)
        if not password:
            return
        confirm = simpledialog.askstring("创建钱包", "确认密码:", show="*", parent=self.root)
        if password != confirm:
            messagebox.showerror("错误", "两次密码不一致")
            return
        self.wallet = Wallet()
        mnemonic = self.wallet.create()
        save_wallet(self.wallet, password)
        self._update_addresses()
        self.status_label.configure(text=f"钱包已创建: {self.wallet.name}")
        messagebox.showinfo("助记词", f"请备份以下助记词（丢失无法找回）：\n\n{mnemonic}")

    def _import_wallet(self):
        choice = messagebox.askyesno("导入钱包", "通过助记词导入？\n是=助记词，否=私钥")
        password = simpledialog.askstring("导入钱包", "设置钱包密码:", show="*", parent=self.root)
        if not password:
            return
        if choice:
            mnemonic = simpledialog.askstring("导入助记词", "输入助记词（空格分隔）:", parent=self.root)
            if not mnemonic:
                return
            self.wallet = Wallet()
            self.wallet.import_mnemonic(mnemonic)
        else:
            chain_id = simpledialog.askstring("导入私钥", "链 ID (btc/eth/bsc/tron):", parent=self.root)
            pk = simpledialog.askstring("导入私钥", "输入私钥 (hex):", parent=self.root)
            if not chain_id or not pk:
                return
            self.wallet = Wallet()
            self.wallet.import_private_key(pk, chain_id)
        save_wallet(self.wallet, password)
        self._update_addresses()
        self.status_label.configure(text=f"钱包已导入: {self.wallet.name}")

    def _unlock_wallet(self):
        if not wallet_exists():
            messagebox.showinfo("提示", "请先创建或导入钱包")
            return
        password = simpledialog.askstring("解锁", "输入钱包密码:", show="*", parent=self.root)
        if not password:
            return
        try:
            self.wallet = load_wallet(password)
            self._update_addresses()
            self.status_label.configure(text=f"已解锁: {self.wallet.name}")
            # 检查是否有待处理的加密货币卡片（从 SpiderChat 跳转过来）
            if self.pending_crypto_card:
                card = self.pending_crypto_card
                self.pending_crypto_card = None
                messagebox.showinfo("来自 SpiderChat",
                    f"货币: {card['currency']}\n地址: {card['address']}\n网络: {card['network']}")
        except Exception as e:
            messagebox.showerror("错误", f"解锁失败: {e}")

    def _start_api_server(self):
        """启动本地 API 服务器（用于 SpiderChat 联动）。"""
        from wallet.api_server import WalletAPIServer, get_api_config
        cfg = get_api_config()
        if cfg["enabled"]:
            self.api_server = WalletAPIServer(self, port=cfg["port"])
            if self.api_server.start():
                pass  # API 服务器已启动
            else:
                self.api_server = None

    def _update_addresses(self):
        if not self.wallet:
            return
        for chain_id, label in self.addr_labels.items():
            addr = self.wallet.get_address(chain_id)
            label.configure(text=f"地址: {addr}" if addr else "地址: 未派生")

    def _copy_address(self, chain_id):
        if not self.wallet:
            self._unlock_wallet()
            return
        addr = self.wallet.get_address(chain_id)
        if addr:
            self.root.clipboard_clear()
            self.root.clipboard_append(addr)
            self.status_label.configure(text=f"已复制 {chain_id.upper()} 地址")

    def _refresh_balance(self, chain_id):
        if not self.wallet:
            self._unlock_wallet()
            return
        # 简化：通过 RPC 查询余额（实际实现需要各链 SDK）
        chain = registry.get(chain_id)
        if chain:
            self.bal_labels[chain_id].configure(text=f"余额: 查询中...")
            self.status_label.configure(text=f"正在查询 {chain.name} 余额...")
            # 占位：实际需要调用链 RPC
            self.root.after(1000, lambda: self.bal_labels[chain_id].configure(text="余额: -- (需配置 RPC SDK)"))

    def _send_tx(self, chain_id, to_addr, amount):
        if not self.wallet:
            self._unlock_wallet()
            return
        if not to_addr or not amount:
            messagebox.showerror("错误", "请填写目标地址和金额")
            return
        messagebox.showinfo("转账", f"链: {chain_id}\n目标: {to_addr}\n金额: {amount}\n\n（转账功能需要对应链 SDK 支持）")

    def _open_settings(self):
        SettingsDialog(self.root, self.wallet)

    def run(self):
        # 如果钱包存在，先解锁
        if wallet_exists():
            self.root.after(500, self._unlock_wallet)
        self.root.mainloop()


class SettingsDialog:
    def __init__(self, parent, wallet):
        self.wallet = wallet
        self.win = ctk.CTkToplevel(parent)
        self.win.title("SpiderWallet 设置")
        self.win.geometry("480x400")
        self.win.transient(parent)
        self.win.grab_set()
        self._build()

    def _build(self):
        ctk.CTkLabel(self.win, text="SpiderChat API 集成", font=("Arial", 12, "bold")).pack(pady=(15, 5))

        config = load_config()
        api_cfg = config.get("spiderchat_api", {})

        ctk.CTkLabel(self.win, text="API 地址:").pack(anchor="w", padx=20)
        self.host_entry = ctk.CTkEntry(self.win)
        self.host_entry.insert(0, api_cfg.get("host", "127.0.0.1"))
        self.host_entry.pack(fill="x", padx=20, pady=2)

        ctk.CTkLabel(self.win, text="API 端口:").pack(anchor="w", padx=20)
        self.port_entry = ctk.CTkEntry(self.win, width=100)
        self.port_entry.insert(0, str(api_cfg.get("port", 8765)))
        self.port_entry.pack(anchor="w", padx=20, pady=2)

        ctk.CTkLabel(self.win, text="API Key:").pack(anchor="w", padx=20)
        self.key_entry = ctk.CTkEntry(self.win, show="*")
        self.key_entry.insert(0, api_cfg.get("api_key", ""))
        self.key_entry.pack(fill="x", padx=20, pady=2)

        ctk.CTkButton(self.win, text="测试连接", width=120, command=self._test_api).pack(pady=10)
        self.test_result = ctk.CTkLabel(self.win, text="", text_color="gray")
        self.test_result.pack()

        ctk.CTkButton(self.win, text="保存", width=100, command=self._save).pack(pady=10)
        ctk.CTkButton(self.win, text="关闭", width=100, command=self.win.destroy).pack()

    def _test_api(self):
        spiderchat_api.host = self.host_entry.get()
        spiderchat_api.port = int(self.port_entry.get())
        spiderchat_api.api_key = self.key_entry.get()
        ok, msg = spiderchat_api.test_connection()
        self.test_result.configure(text=msg, text_color="green" if ok else "red")

    def _save(self):
        config = load_config()
        config["spiderchat_api"] = {
            "host": self.host_entry.get(),
            "port": int(self.port_entry.get()),
            "api_key": self.key_entry.get(),
        }
        save_config(config)
        spiderchat_api.host = self.host_entry.get()
        spiderchat_api.port = int(self.port_entry.get())
        spiderchat_api.api_key = self.key_entry.get()
        self.win.destroy()


def main():
    app = SpiderWalletApp()
    app.run()


if __name__ == "__main__":
    main()

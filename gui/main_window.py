"""
SpiderWallet — CTK 主窗口（默认）。
功能：PIN 解锁/初始化、钱包创建/导入、多链地址管理、余额查询、转账、SpiderChat 集成。

PIN 策略（与 SpiderChat 一致）：
- 首次启动：设置解锁 PIN + 胁迫 PIN，并据此创建钱包。
- 后续启动：输入 PIN；命中解锁 PIN 则解密进入主界面；
  命中胁迫 PIN 或解锁 PIN 的倒序，则静默清空本地数据并对外表现为“PIN 错误”。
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
from wallet import pin as pinmod
from wallet import deadman as deadmanmod

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class SpiderWalletApp:
    def __init__(self):
        self.root = ctk.CTk()
        self.root.title("SpiderWallet")
        self.root.geometry("720x560")
        self.wallet = None
        self.unlock_pin = None          # 本次会话成功解锁所用 PIN（内存中，用于重建/修改后重加密）
        self.current_chain = "btc"
        self.api_server = None
        self.pending_crypto_card = None
        self._build_ui()
        self._start_api_server()
        # 启动流程（死人开关检查 → 解锁/初始化）
        self.root.after(100, self._startup_flow)

    # ---------- UI 构建 ----------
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
        self.status_label = ctk.CTkLabel(self.root, text="正在启动...", text_color="gray")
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

    # ---------- 启动 / 解锁 / 初始化 ----------
    def _startup_flow(self):
        """启动时：死人开关检查 → 解锁或初始化。"""
        # 死人开关：超过宽限期则静默清空所有本地数据（不发任何网络消息）
        if deadmanmod.check_expired():
            deadmanmod.wipe_all_data()

        if pinmod.pin_exists():
            self._unlock_flow()
        else:
            self._setup_flow()

    def _setup_flow(self):
        """首次启动：设置解锁 PIN + 胁迫 PIN，并据此创建钱包。"""
        dlg = PinSetupDialog(self.root)
        self.root.wait_window(dlg.win)
        if dlg.unlock_pin is None:
            # 用户取消初始化
            self.root.quit()
            return

        ok, msg = pinmod.setup_pins(dlg.unlock_pin, dlg.duress_pin)
        if not ok:
            messagebox.showerror("错误", msg)
            self._setup_flow()
            return

        # 用解锁 PIN 创建并加密钱包
        self.wallet = Wallet()
        mnemonic = self.wallet.create()
        save_wallet(self.wallet, dlg.unlock_pin)
        self.unlock_pin = dlg.unlock_pin
        deadmanmod.update_last_unlock()
        self._update_addresses()
        self.status_label.configure(text=f"钱包已创建: {self.wallet.name}")
        messagebox.showinfo("助记词", f"请备份以下助记词（丢失无法找回）：\n\n{mnemonic}")

    def _unlock_flow(self):
        """已初始化：弹出解锁对话框。"""
        dlg = PinUnlockDialog(self.root)
        self.root.wait_window(dlg.win)

        if dlg.result == "unlock" and dlg.pin:
            try:
                self.wallet = load_wallet(dlg.pin)
                self.unlock_pin = dlg.pin
                deadmanmod.update_last_unlock()
                self._update_addresses()
                self.status_label.configure(text=f"已解锁: {self.wallet.name}")
                self._flush_pending_card()
            except Exception as e:
                messagebox.showerror("错误", f"解锁失败: {e}")
                self.root.quit()
        elif dlg.result == "duress":
            # 对话框内已 wipe_all_data() 并表现为 PIN 错误；现在重新初始化
            self._setup_flow()
        else:
            # 用户关闭对话框
            self.root.quit()

    def _flush_pending_card(self):
        """处理从 SpiderChat 跳转过来的加密货币卡片。"""
        if self.pending_crypto_card:
            card = self.pending_crypto_card
            self.pending_crypto_card = None
            messagebox.showinfo("来自 SpiderChat",
                f"货币: {card['currency']}\n地址: {card['address']}\n网络: {card['network']}")

    # ---------- 创建 / 导入 ----------
    def _require_unlocked(self):
        if not self.wallet or not self.unlock_pin:
            messagebox.showinfo("提示", "请先解锁钱包")
            return False
        return True

    def _create_wallet(self):
        if not self._require_unlocked():
            return
        if not messagebox.askyesno("创建钱包", "将以当前解锁 PIN 创建全新钱包，并覆盖现有数据，确定继续？"):
            return
        self.wallet = Wallet()
        mnemonic = self.wallet.create()
        save_wallet(self.wallet, self.unlock_pin)
        self._update_addresses()
        self.status_label.configure(text=f"钱包已创建: {self.wallet.name}")
        messagebox.showinfo("助记词", f"请备份以下助记词（丢失无法找回）：\n\n{mnemonic}")

    def _import_wallet(self):
        if not self._require_unlocked():
            return
        choice = messagebox.askyesno("导入钱包", "通过助记词导入？\n是=助记词，否=私钥")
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
        save_wallet(self.wallet, self.unlock_pin)
        self._update_addresses()
        self.status_label.configure(text=f"钱包已导入: {self.wallet.name}")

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
            return
        addr = self.wallet.get_address(chain_id)
        if addr:
            self.root.clipboard_clear()
            self.root.clipboard_append(addr)
            self.status_label.configure(text=f"已复制 {chain_id.upper()} 地址")

    def _refresh_balance(self, chain_id):
        if not self.wallet:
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
            return
        if not to_addr or not amount:
            messagebox.showerror("错误", "请填写目标地址和金额")
            return
        messagebox.showinfo("转账", f"链: {chain_id}\n目标: {to_addr}\n金额: {amount}\n\n（转账功能需要对应链 SDK 支持）")

    def _open_settings(self):
        SettingsDialog(self.root, self)

    def run(self):
        self.root.mainloop()


class PinSetupDialog:
    """首次启动：设置解锁 PIN + 胁迫 PIN（模态）。"""

    def __init__(self, parent):
        self.unlock_pin = None
        self.duress_pin = None
        self.win = ctk.CTkToplevel(parent)
        self.win.title("初始化 — 设置 PIN")
        self.win.geometry("480x480")
        self.win.transient(parent)
        self.win.grab_set()
        self._build()
        self.win.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build(self):
        ctk.CTkLabel(self.win, text="首次使用 SpiderWallet",
                     font=("Arial", 16, "bold")).pack(pady=(15, 5))
        ctk.CTkLabel(self.win,
                     text="PIN 为 8/10/12/16 位纯数字，不可为回文数。\n"
                          "胁迫 PIN 用于被胁迫时静默擦除数据。",
                     text_color="gray", justify="left").pack(pady=5)

        ctk.CTkLabel(self.win, text="解锁 PIN:").pack(anchor="w", padx=25)
        self.unlock_entry = ctk.CTkEntry(self.win, show="*", placeholder_text="8/10/12/16 位纯数字")
        self.unlock_entry.pack(fill="x", padx=25, pady=2)

        ctk.CTkLabel(self.win, text="确认解锁 PIN:").pack(anchor="w", padx=25)
        self.unlock_confirm = ctk.CTkEntry(self.win, show="*")
        self.unlock_confirm.pack(fill="x", padx=25, pady=2)

        ctk.CTkLabel(self.win, text="胁迫 PIN（独立设置，与解锁 PIN 分列两侧）:").pack(anchor="w", padx=25, pady=(8, 0))
        self.duress_entry = ctk.CTkEntry(self.win, show="*", placeholder_text="8/10/12/16 位纯数字")
        self.duress_entry.pack(fill="x", padx=25, pady=2)

        ctk.CTkLabel(self.win, text="确认胁迫 PIN:").pack(anchor="w", padx=25)
        self.duress_confirm = ctk.CTkEntry(self.win, show="*")
        self.duress_confirm.pack(fill="x", padx=25, pady=2)

        self.error_label = ctk.CTkLabel(self.win, text="", text_color="red", wraplength=420)
        self.error_label.pack(pady=5)

        ctk.CTkButton(self.win, text="完成并创建钱包", command=self._submit).pack(pady=10)
        self.win.after(100, self.unlock_entry.focus)

    def _set_error(self, msg):
        self.error_label.configure(text=msg)

    def _on_cancel(self):
        self.unlock_pin = None
        self.duress_pin = None
        self.win.destroy()

    def _submit(self):
        u1 = self.unlock_entry.get().strip()
        u2 = self.unlock_confirm.get().strip()
        d1 = self.duress_entry.get().strip()
        d2 = self.duress_confirm.get().strip()

        ok, msg = pinmod.validate_pin_format(u1)
        if not ok:
            self._set_error("解锁 PIN：" + msg)
            return
        if u1 != u2:
            self._set_error("两次输入的解锁 PIN 不一致")
            return
        ok, msg = pinmod.validate_pin_format(d1)
        if not ok:
            self._set_error("胁迫 PIN：" + msg)
            return
        if d1 != d2:
            self._set_error("两次输入的胁迫 PIN 不一致")
            return
        ok, msg = pinmod.validate_duress_against_unlock(u1, d1)
        if not ok:
            self._set_error(msg)
            return

        self.unlock_pin = u1
        self.duress_pin = d1
        self.win.destroy()


class PinUnlockDialog:
    """解锁对话框（模态）。命中胁迫/反向 PIN 时静默擦除并表现为 PIN 错误。"""

    def __init__(self, parent):
        self.result = None   # "unlock" | "duress" | None(取消)
        self.pin = None
        self.win = ctk.CTkToplevel(parent)
        self.win.title("解锁钱包")
        self.win.geometry("420x260")
        self.win.transient(parent)
        self.win.grab_set()
        self._build()
        self.win.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build(self):
        ctk.CTkLabel(self.win, text="🔒 SpiderWallet",
                     font=("Arial", 18, "bold")).pack(pady=(25, 10))
        ctk.CTkLabel(self.win, text="请输入解锁 PIN:").pack()
        self.entry = ctk.CTkEntry(self.win, show="*", justify="center", width=220)
        self.entry.pack(pady=8)
        self.entry.bind("<Return>", lambda e: self._submit())

        self.error_label = ctk.CTkLabel(self.win, text="", text_color="red")
        self.error_label.pack(pady=4)

        ctk.CTkButton(self.win, text="解锁", width=140, command=self._submit).pack(pady=10)
        self.win.after(100, self.entry.focus)

    def _on_cancel(self):
        self.result = None
        self.win.destroy()

    def _submit(self):
        pin = self.entry.get().strip()
        if not pin:
            self.error_label.configure(text="请输入 PIN")
            return

        status = pinmod.authenticate(pin)
        if status == "unlock":
            self.result = "unlock"
            self.pin = pin
            self.win.destroy()
        elif status == "duress":
            # 静默擦除所有本地数据；对外不暴露这是胁迫 PIN
            deadmanmod.wipe_all_data()
            self.result = "duress"
            self.win.destroy()
        else:
            # 错误 PIN（含胁迫/反向输入）统一表现为 PIN 错误
            self.error_label.configure(text="PIN 错误")
            self.entry.delete(0, "end")


class SettingsDialog:
    def __init__(self, parent, app: "SpiderWalletApp"):
        self.app = app
        self.win = ctk.CTkToplevel(parent)
        self.win.title("SpiderWallet 设置")
        self.win.geometry("500x640")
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

        ctk.CTkButton(self.win, text="测试连接", width=120, command=self._test_api).pack(pady=8)
        self.test_result = ctk.CTkLabel(self.win, text="", text_color="gray")
        self.test_result.pack()

        # ===== 安全：修改 PIN =====
        ctk.CTkLabel(self.win, text="安全", font=("Arial", 12, "bold")).pack(pady=(12, 5))
        ctk.CTkButton(self.win, text="修改解锁 / 胁迫 PIN", width=200,
                      command=self._change_pin).pack(pady=4)

        # ===== 死人开关 =====
        ctk.CTkLabel(self.win, text="死人开关（仅清空本地数据，不发送任何消息）",
                     font=("Arial", 12, "bold")).pack(pady=(12, 5))

        self.dm_var = ctk.CTkCheckBox(self.win, text="启用死人开关")
        self.dm_var.pack(anchor="w", padx=20, pady=2)
        if deadmanmod.is_enabled():
            self.dm_var.select()

        ctk.CTkLabel(self.win, text="宽限天数（连续未解锁超过该天数则自动清空）:").pack(anchor="w", padx=20, pady=(6, 0))
        self.grace_entry = ctk.CTkEntry(self.win, width=100)
        self.grace_entry.insert(0, str(deadmanmod.get_grace_days()))
        self.grace_entry.pack(anchor="w", padx=20, pady=2)

        import time as _t
        last = deadmanmod.get_last_unlock()
        last_str = _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(last)) if last > 0 else "从未解锁"
        self.last_label = ctk.CTkLabel(self.win, text=f"上次成功解锁: {last_str}",
                                      text_color="gray")
        self.last_label.pack(anchor="w", padx=20, pady=2)

        ctk.CTkButton(self.win, text="保存死人开关设置", width=180,
                      command=self._save_deadman).pack(pady=6)
        ctk.CTkButton(self.win, text="立即清空所有数据", width=180,
                      fg_color="#a33", hover_color="#c44",
                      command=self._wipe_now).pack(pady=4)

        ctk.CTkButton(self.win, text="保存并关闭", width=120, command=self._save).pack(pady=10)

    def _test_api(self):
        spiderchat_api.host = self.host_entry.get()
        try:
            spiderchat_api.port = int(self.port_entry.get())
        except ValueError:
            self.test_result.configure(text="端口必须为数字", text_color="red")
            return
        spiderchat_api.api_key = self.key_entry.get()
        ok, msg = spiderchat_api.test_connection()
        self.test_result.configure(text=msg, text_color="green" if ok else "red")

    def _change_pin(self):
        old = simpledialog.askstring("修改 PIN", "请输入当前解锁 PIN:", show="*", parent=self.win)
        if not old:
            return
        new_u = simpledialog.askstring("修改 PIN", "新解锁 PIN (8/10/12/16 位纯数字):", show="*", parent=self.win)
        if not new_u:
            return
        new_u2 = simpledialog.askstring("修改 PIN", "确认新解锁 PIN:", show="*", parent=self.win)
        if new_u != new_u2:
            messagebox.showerror("错误", "两次输入的新解锁 PIN 不一致")
            return
        new_d = simpledialog.askstring("修改 PIN", "新胁迫 PIN (8/10/12/16 位纯数字):", show="*", parent=self.win)
        if not new_d:
            return
        new_d2 = simpledialog.askstring("修改 PIN", "确认新胁迫 PIN:", show="*", parent=self.win)
        if new_d != new_d2:
            messagebox.showerror("错误", "两次输入的新胁迫 PIN 不一致")
            return

        ok, msg = pinmod.change_unlock_pin(old, new_u, new_d)
        if not ok:
            messagebox.showerror("错误", msg)
            return
        # 用新解锁 PIN 重新加密钱包密文
        if self.app.wallet:
            save_wallet(self.app.wallet, new_u)
            self.app.unlock_pin = new_u
        messagebox.showinfo("成功", msg)

    def _save_deadman(self):
        try:
            days = int(self.grace_entry.get().strip())
        except ValueError:
            messagebox.showerror("错误", "宽限天数必须为整数")
            return
        deadmanmod.set_enabled(bool(self.dm_var.get()))
        deadmanmod.set_grace_days(days)
        messagebox.showinfo("成功", "死人开关设置已保存")

    def _wipe_now(self):
        if not messagebox.askyesno("危险操作",
                                   "确定要立即清空所有本地钱包数据吗？\n"
                                   "（钱包私钥/助记词、地址、配置、PIN 设置将被删除，不可恢复）"):
            return
        if not messagebox.askyesno("再次确认", "此操作不可撤销，确定继续？"):
            return
        deadmanmod.wipe_all_data()
        messagebox.showinfo("已清空", "所有本地数据已清空。程序将退出。")
        try:
            self.app.root.quit()
        except Exception:
            pass
        self.win.destroy()

    def _save(self):
        config = load_config()
        try:
            port = int(self.port_entry.get())
        except ValueError:
            port = 8765
        config["spiderchat_api"] = {
            "host": self.host_entry.get(),
            "port": port,
            "api_key": self.key_entry.get(),
        }
        save_config(config)
        spiderchat_api.host = self.host_entry.get()
        spiderchat_api.port = port
        spiderchat_api.api_key = self.key_entry.get()
        self.win.destroy()


def main():
    app = SpiderWalletApp()
    app.run()


if __name__ == "__main__":
    main()

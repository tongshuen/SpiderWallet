"""
SpiderWallet — TK 降级界面（当 customtkinter 不可用时使用）。
"""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from wallet.core import Wallet
from wallet.storage import save_wallet, load_wallet, wallet_exists, save_config, load_config
from wallet.chains import registry
from wallet.api_client import spiderchat_api


class SpiderWalletTK:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("SpiderWallet")
        self.root.geometry("680x520")
        self.root.configure(bg="#1a1a2e")
        self.wallet = None
        self._build_ui()

    def _build_ui(self):
        # 标题
        title_frame = tk.Frame(self.root, bg="#16213e")
        title_frame.pack(fill="x", padx=5, pady=5)
        tk.Label(title_frame, text="SpiderWallet", bg="#16213e", fg="white",
                 font=("Arial", 16, "bold")).pack(side="left", padx=10, pady=8)

        btn_frame = tk.Frame(title_frame, bg="#16213e")
        btn_frame.pack(side="right", padx=5)
        tk.Button(btn_frame, text="创建", command=self._create_wallet, bg="#0f3460", fg="white").pack(side="left", padx=2)
        tk.Button(btn_frame, text="导入", command=self._import_wallet, bg="#0f3460", fg="white").pack(side="left", padx=2)
        tk.Button(btn_frame, text="设置", command=self._open_settings, bg="#0f3460", fg="white").pack(side="left", padx=2)

        # 链选择 Notebook
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=5, pady=5)

        self.addr_text = {}
        self.bal_text = {}
        for chain in registry.list_builtin():
            tab = tk.Frame(self.notebook, bg="#1a1a2e")
            self.notebook.add(tab, text=chain.symbol)
            self._build_tab(tab, chain)

        # 状态栏
        self.status = tk.Label(self.root, text="未加载钱包", bg="#1a1a2e", fg="gray")
        self.status.pack(pady=5)

    def _build_tab(self, tab, chain):
        tk.Label(tab, text=f"{chain.name} ({chain.symbol})", bg="#1a1a2e", fg="white",
                 font=("Arial", 11, "bold")).pack(anchor="w", padx=10, pady=5)

        addr_frame = tk.Frame(tab, bg="#16213e")
        addr_frame.pack(fill="x", padx=10, pady=5)
        self.addr_text[chain.chain_id] = tk.Label(addr_frame, text="地址: 未加载", bg="#16213e", fg="#aaa", wraplength=600)
        self.addr_text[chain.chain_id].pack(anchor="w", padx=10, pady=5)
        tk.Button(addr_frame, text="复制地址", command=lambda c=chain.chain_id: self._copy_addr(c),
                  bg="#0f3460", fg="white").pack(anchor="w", padx=10, pady=5)

        bal_frame = tk.Frame(tab, bg="#16213e")
        bal_frame.pack(fill="x", padx=10, pady=5)
        self.bal_text[chain.chain_id] = tk.Label(bal_frame, text="余额: --", bg="#16213e", fg="white", font=("Arial", 13, "bold"))
        self.bal_text[chain.chain_id].pack(anchor="w", padx=10, pady=5)

        # 转账
        send_frame = tk.Frame(tab, bg="#16213e")
        send_frame.pack(fill="x", padx=10, pady=10)
        tk.Label(send_frame, text="目标地址:", bg="#16213e", fg="white").pack(anchor="w", padx=10)
        to_entry = tk.Entry(send_frame)
        to_entry.pack(fill="x", padx=10, pady=2)
        tk.Label(send_frame, text=f"金额 ({chain.symbol}):", bg="#16213e", fg="white").pack(anchor="w", padx=10)
        amt_entry = tk.Entry(send_frame)
        amt_entry.pack(fill="x", padx=10, pady=2)
        tk.Button(send_frame, text="发送", command=lambda c=chain.chain_id, t=to_entry, a=amt_entry: self._send(c, t.get(), a.get()),
                  bg="#e94560", fg="white").pack(anchor="w", padx=10, pady=10)

    def _create_wallet(self):
        pw = simpledialog.askstring("创建", "密码:", show="*", parent=self.root)
        if not pw:
            return
        self.wallet = Wallet()
        mnemonic = self.wallet.create()
        save_wallet(self.wallet, pw)
        self._update_addrs()
        messagebox.showinfo("助记词", f"备份助记词:\n{mnemonic}")

    def _import_wallet(self):
        pw = simpledialog.askstring("导入", "密码:", show="*", parent=self.root)
        if not pw:
            return
        mnemonic = simpledialog.askstring("导入", "助记词:", parent=self.root)
        if mnemonic:
            self.wallet = Wallet()
            self.wallet.import_mnemonic(mnemonic)
            save_wallet(self.wallet, pw)
            self._update_addrs()

    def _update_addrs(self):
        if not self.wallet:
            return
        for cid, label in self.addr_text.items():
            addr = self.wallet.get_address(cid)
            label.config(text=f"地址: {addr}" if addr else "地址: 未派生")

    def _copy_addr(self, cid):
        if self.wallet:
            addr = self.wallet.get_address(cid)
            if addr:
                self.root.clipboard_clear()
                self.root.clipboard_append(addr)

    def _send(self, cid, to, amt):
        messagebox.showinfo("转账", f"{cid}: {to} {amt}\n(需链 SDK 支持)")

    def _open_settings(self):
        messagebox.showinfo("设置", "设置功能（TK 降级版简化）")

    def run(self):
        if wallet_exists():
            self.root.after(500, self._unlock)
        self.root.mainloop()

    def _unlock(self):
        pw = simpledialog.askstring("解锁", "密码:", show="*", parent=self.root)
        if pw:
            try:
                self.wallet = load_wallet(pw)
                self._update_addrs()
                self.status.config(text=f"已解锁: {self.wallet.name}")
            except Exception as e:
                messagebox.showerror("错误", str(e))


def main():
    app = SpiderWalletTK()
    app.run()


if __name__ == "__main__":
    main()

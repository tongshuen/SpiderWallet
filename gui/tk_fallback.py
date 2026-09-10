"""
SpiderWallet — TK 降级界面（当 customtkinter 不可用时使用）。

同样接入三套 PIN 策略：首次启动设置解锁 + 胁迫 PIN；
后续启动输入 PIN，命中胁迫/反向 PIN 时静默清空并表现为 PIN 错误。
"""

import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from wallet.core import Wallet
from wallet.storage import save_wallet, load_wallet, wallet_exists, save_config, load_config
from wallet.chains import registry
from wallet.api_client import spiderchat_api
from wallet import pin as pinmod
from wallet import deadman as deadmanmod


class SpiderWalletTK:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("SpiderWallet")
        self.root.geometry("680x520")
        self.root.configure(bg="#1a1a2e")
        self.wallet = None
        self.unlock_pin = None
        self._build_ui()
        self.root.after(100, self._startup_flow)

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
        self.status = tk.Label(self.root, text="正在启动...", bg="#1a1a2e", fg="gray")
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

    # ---------- 启动 / 解锁 / 初始化 ----------
    def _startup_flow(self):
        # 死人开关：超期静默清空（不发网络消息）
        if deadmanmod.check_expired():
            deadmanmod.wipe_all_data()
        if pinmod.pin_exists():
            self._unlock_flow()
        else:
            self._setup_flow()

    def _setup_flow(self):
        while True:
            u = simpledialog.askstring("初始化", "设置解锁 PIN (8/10/12/16 位纯数字):", show="*", parent=self.root)
            if u is None:
                self.root.quit()
                return
            ok, msg = pinmod.validate_pin_format(u)
            if not ok:
                messagebox.showerror("错误", msg)
                continue
            if pinmod.is_palindrome(u):
                messagebox.showerror("错误", "解锁 PIN 不可是回文数")
                continue
            u2 = simpledialog.askstring("初始化", "确认解锁 PIN:", show="*", parent=self.root)
            if u != u2:
                messagebox.showerror("错误", "两次解锁 PIN 不一致")
                continue
            d = simpledialog.askstring("初始化", "设置胁迫 PIN:", show="*", parent=self.root)
            if d is None:
                self.root.quit()
                return
            ok, msg = pinmod.validate_pin_format(d)
            if not ok:
                messagebox.showerror("错误", msg)
                continue
            ok, msg = pinmod.validate_duress_against_unlock(u, d)
            if not ok:
                messagebox.showerror("错误", msg)
                continue
            d2 = simpledialog.askstring("初始化", "确认胁迫 PIN:", show="*", parent=self.root)
            if d != d2:
                messagebox.showerror("错误", "两次胁迫 PIN 不一致")
                continue
            break

        ok, msg = pinmod.setup_pins(u, d)
        if not ok:
            messagebox.showerror("错误", msg)
            self._setup_flow()
            return

        self.wallet = Wallet()
        mnemonic = self.wallet.create()
        save_wallet(self.wallet, u)
        self.unlock_pin = u
        deadmanmod.update_last_unlock()
        self._update_addrs()
        self.status.config(text=f"钱包已创建: {self.wallet.name}")
        messagebox.showinfo("助记词", f"备份助记词:\n{mnemonic}")

    def _unlock_flow(self):
        while True:
            pw = simpledialog.askstring("解锁", "输入解锁 PIN:", show="*", parent=self.root)
            if pw is None:
                self.root.quit()
                return
            status = pinmod.authenticate(pw)
            if status == "unlock":
                try:
                    self.wallet = load_wallet(pw)
                    self.unlock_pin = pw
                    deadmanmod.update_last_unlock()
                    self._update_addrs()
                    self.status.config(text=f"已解锁: {self.wallet.name}")
                    return
                except Exception as e:
                    messagebox.showerror("错误", f"解锁失败: {e}")
                    self.root.quit()
                    return
            elif status == "duress":
                # 静默擦除，对外表现为 PIN 错误
                deadmanmod.wipe_all_data()
                messagebox.showerror("错误", "PIN 错误")
                self._setup_flow()
                return
            else:
                messagebox.showerror("错误", "PIN 错误")

    def _create_wallet(self):
        if not self.unlock_pin:
            messagebox.showinfo("提示", "请先解锁钱包")
            return
        self.wallet = Wallet()
        mnemonic = self.wallet.create()
        save_wallet(self.wallet, self.unlock_pin)
        self._update_addrs()
        messagebox.showinfo("助记词", f"备份助记词:\n{mnemonic}")

    def _import_wallet(self):
        if not self.unlock_pin:
            messagebox.showinfo("提示", "请先解锁钱包")
            return
        mnemonic = simpledialog.askstring("导入", "助记词:", parent=self.root)
        if mnemonic:
            self.wallet = Wallet()
            self.wallet.import_mnemonic(mnemonic)
            save_wallet(self.wallet, self.unlock_pin)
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
        # TK 降级版设置：死人开关 + 立即清空
        if not deadmanmod.is_enabled():
            if messagebox.askyesno("死人开关", "启用死人开关？"):
                days = simpledialog.askinteger("死人开关", "宽限天数:", initialvalue=7, parent=self.root) or 7
                deadmanmod.set_enabled(True)
                deadmanmod.set_grace_days(days)
                messagebox.showinfo("成功", "死人开关已启用")
        else:
            if messagebox.askyesno("死人开关", f"已启用，宽限 {deadmanmod.get_grace_days()} 天。\n是否立即清空所有数据？"):
                if messagebox.askyesno("确认", "将删除全部本地数据，不可恢复，继续？"):
                    deadmanmod.wipe_all_data()
                    messagebox.showinfo("已清空", "所有本地数据已清空。程序将退出。")
                    self.root.quit()

    def run(self):
        self.root.mainloop()


def main():
    app = SpiderWalletTK()
    app.run()


if __name__ == "__main__":
    main()

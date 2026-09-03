#!/usr/bin/env python3
"""
SpiderWallet — 加密货币钱包
默认使用 customtkinter，不可用时降级到 tkinter。
"""

import sys
import os

# 将项目根目录加入路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    try:
        import customtkinter
        from gui.main_window import SpiderWalletApp
        app = SpiderWalletApp()
        app.run()
    except ImportError:
        print("customtkinter 不可用，使用 tkinter 降级界面")
        from gui.tk_fallback import SpiderWalletTK
        app = SpiderWalletTK()
        app.run()


if __name__ == "__main__":
    main()

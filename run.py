#!/usr/bin/env python3
"""
RSPS Color Bot - Main entry point
"""
import tkinter as tk
from rspsbot.gui.main_window import BotGUI

def main():
    root = tk.Tk()
    app = BotGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()
#!/usr/bin/env python3
"""
RSPS Color Bot - Enhanced GUI Entry Point
"""
import tkinter as tk
from enhanced_gui import EnhancedBotGUI

def main():
    root = tk.Tk()
    app = EnhancedBotGUI(root, use_mock=False)
    root.mainloop()

if __name__ == "__main__":
    main()
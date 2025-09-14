#!/usr/bin/env python3
"""
RSPS Color Bot - Debug Mode Entry Point
This version uses mock data for testing the GUI without actual bot functionality
"""
import tkinter as tk
from enhanced_gui import EnhancedBotGUI

def main():
    root = tk.Tk()
    app = EnhancedBotGUI(root, use_mock=True)
    root.mainloop()

if __name__ == "__main__":
    main()
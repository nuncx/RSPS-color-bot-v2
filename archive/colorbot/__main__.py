from tkinter import Tk
from .gui import BotGUI

def main():
    root = Tk()
    app = BotGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()
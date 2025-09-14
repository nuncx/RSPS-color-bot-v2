# RSPS Color Bot

A color-based bot for RuneScape Private Servers that automates monster killing by detecting colors on the screen.

## Setup Instructions

### 1. Clone the Repository

```bash
git clone https://github.com/yourusername/rsps-color-bot.git
cd rsps-color-bot
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the Bot

```bash
python run.py
```

### 4. Debug Mode in VS Code

1. Open the project in VS Code
2. Press F5 to start the bot in debug mode
3. Use breakpoints to debug any issues

## Project Structure

```
rspsbot/
├── core/               # Core bot functionality
│   ├── __init__.py
│   ├── bot.py          # Main bot logic
│   ├── capture.py      # Screen capture utilities
│   ├── config.py       # Configuration classes
│   └── detector.py     # Color detection algorithms
├── gui/                # GUI components
│   ├── __init__.py
│   ├── main_window.py  # Main application window
│   └── overlay.py      # Debug overlay window
└── utils/              # Utility functions
    ├── __init__.py
    ├── colors.py       # Color processing utilities
    └── colors_multi.py # Multi-color detection
```

## Features

- Color-based detection for tiles and monsters
- Multiple monster colors support
- HP bar detection to prevent clicking during combat
- Debug overlay to visualize detection areas
- Profile system to save and load configurations
- Humanization features to avoid bot detection

## Hotkeys

- F7: Stop the bot
- F8: Pause/Resume the bot

## Troubleshooting

If you encounter any issues:

1. Make sure all dependencies are installed
2. Run in debug mode (F5 in VS Code) to see detailed error messages
3. Check the log window in the application for error messages
4. Verify your color settings match the game's colors
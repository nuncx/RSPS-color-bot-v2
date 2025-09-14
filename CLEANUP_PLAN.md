# Workspace Cleanup Plan

This plan classifies folders/files to KEEP, ARCHIVE (move to `archive/`), or REMOVE (safe to delete, caches only).

Important: profiles/ must be preserved.

## KEEP (active)

- rspsbot/                 # Active bot implementation (core/gui/utils)
- run.py                   # Main entry point
- requirements.txt         # Top-level dependencies
- README.md                # Docs
- profiles/                # User profiles (keep!)
- outputs/                 # Debug snapshots and logs (optional prune later)
- .venv/                   # Local virtualenv (keep)
- .vscode/                 # Editor settings (keep)
- todo.md                  # Your notes (optional keep)

## ARCHIVE (legacy/unused in current flow)

- colorbot/                # Older implementation; superseded by rspsbot/
- enhanced_gui.py          # Standalone experimental GUI; not used by run.py
- run_enhanced.py          # Entry for enhanced_gui.py
- debug_mode.py            # Debug entry for enhanced GUI
- colorbot/requirements.txt
- .snapshots/              # Old editor snapshots (if any)

These will be moved to `archive/` (kept for recovery).

## REMOVE (rebuildable caches)

- Any `__pycache__/` folders under the workspace

## Optional: Outputs pruning

- Optionally move older files from `outputs/` to `archive/outputs/`.

## How to execute safely

Use the helper script `tools/cleanup_workspace.py`:

Dry run (no changes):

    python tools/cleanup_workspace.py

Apply archive/remove actions:

    python tools/cleanup_workspace.py --apply

Optional prune outputs (move to archive/outputs/):

    python tools/cleanup_workspace.py --apply --prune-outputs

All actions avoid touching `profiles/`.

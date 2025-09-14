import os
import shutil
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

KEEP = {
    'rspsbot',
    'profiles',
    'outputs',
    '.venv',
    '.vscode',
}

ARCHIVE = {
    'colorbot',
    'enhanced_gui.py',
    'run_enhanced.py',
    'debug_mode.py',
    '.snapshots',
}

CACHE_PATTERNS = ['__pycache__']

ARCHIVE_DIR = ROOT / 'archive'


def find_dirs(name: str):
    for p in ROOT.rglob(name):
        if p.is_dir():
            yield p

def ensure_archive():
    ARCHIVE_DIR.mkdir(exist_ok=True)


def move_to_archive(rel_path: Path, dry_run: bool):
    src = ROOT / rel_path
    dst = ARCHIVE_DIR / rel_path
    if not src.exists():
        return
    if dry_run:
        print(f"[DRY] MOVE {src} -> {dst}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    print(f"[OK ] MOVED {src} -> {dst}")


def remove_path(rel_path: Path, dry_run: bool):
    src = ROOT / rel_path
    if not src.exists():
        return
    if dry_run:
        print(f"[DRY] RM {src}")
        return
    if src.is_dir():
        shutil.rmtree(src, ignore_errors=True)
    else:
        try:
            src.unlink()
        except Exception:
            pass
    print(f"[OK ] REMOVED {src}")


def main():
    ap = argparse.ArgumentParser(description='Cleanup workspace (safe). Profiles are preserved.')
    ap.add_argument('--apply', action='store_true', help='Apply changes (otherwise dry-run)')
    ap.add_argument('--prune-outputs', action='store_true', help='Move outputs/* to archive/outputs/')
    args = ap.parse_args()

    dry = not args.apply

    ensure_archive()

    # Archive legacy items
    for item in ARCHIVE:
        move_to_archive(Path(item), dry)

    # Remove caches (__pycache__)
    for pattern in CACHE_PATTERNS:
        for d in find_dirs(pattern):
            rel = d.relative_to(ROOT)
            remove_path(rel, dry)

    # Prune outputs if requested
    if args.prune_outputs:
        out_dir = ROOT / 'outputs'
        if out_dir.exists():
            for child in out_dir.iterdir():
                rel = child.relative_to(ROOT)
                # Move file or subdir to archive/outputs/
                dst_rel = Path('outputs') / child.name
                if dry:
                    print(f"[DRY] MOVE {rel} -> archive/{dst_rel}")
                else:
                    (ARCHIVE_DIR / 'outputs').mkdir(parents=True, exist_ok=True)
                    shutil.move(str(child), str(ARCHIVE_DIR / dst_rel))
                    print(f"[OK ] MOVED {rel} -> archive/{dst_rel}")

    # Report what remains at top-level
    print('\nRemaining top-level items:')
    for item in sorted(p.name for p in ROOT.iterdir()):
        print(' -', item)

if __name__ == '__main__':
    main()

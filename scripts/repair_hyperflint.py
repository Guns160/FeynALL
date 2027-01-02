#!/usr/bin/env python3
"""Repository entry point for the repair tool shipped in the plugin."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugins.feynall.scripts.repair_hyperflint import MANIFEST, cli, fetch_pinned

if __name__ == "__main__":
    cli()

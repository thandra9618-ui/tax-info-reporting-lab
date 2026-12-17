"""Paths and rule configuration."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "outputs"
CFG = yaml.safe_load((ROOT / "config" / "rules.yaml").read_text())
YEAR = CFG["tax_year"]

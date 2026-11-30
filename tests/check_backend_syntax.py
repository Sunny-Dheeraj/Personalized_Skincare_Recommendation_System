"""Lightweight source and required-file checks for SkinSense."""
from pathlib import Path
import ast
import json

root = Path(__file__).resolve().parents[1]
source = root / "backend" / "app" / "main.py"
ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
print("Backend Python syntax: OK")

required = [
    "frontend/package.json",
    "frontend/package-lock.json",
    "backend/requirements.txt",
    "model/acne_model.pth",
    "model/skin_type_model.pth",
    "model/skin_concern_model.pt",
]
missing = [rel for rel in required if not (root / rel).is_file()]
if missing:
    raise SystemExit("Missing required project files: " + ", ".join(missing))
json.loads((root / "frontend/package.json").read_text(encoding="utf-8"))
print("Required project files and package.json: OK")

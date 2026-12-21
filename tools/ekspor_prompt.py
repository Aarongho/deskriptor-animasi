#!/usr/bin/env python3
"""Ekspor prompt & skema dari deskripsi.py (dan contoh script) ke docs/ untuk versi web.

deskripsi.py adalah satu-satunya sumber prompt. Setiap kali prompt diubah, jalankan:
    python tools/ekspor_prompt.py
"""
import inspect
import json
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AKAR))
import deskripsi  # noqa: E402

data = {
    "prompt": {n[len("PROMPT_"):].lower(): v for n, v in vars(deskripsi).items() if n.startswith("PROMPT_")},
    "skema": {n[len("SKEMA_"):].lower(): v for n, v in vars(deskripsi).items() if n.startswith("SKEMA_")},
    "maks_karakter_potongan": inspect.signature(deskripsi.potong_script).parameters["maks_karakter"].default,
}
out = AKAR / "docs" / "prompts.json"
out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"{out}: {len(data['prompt'])} prompt, {len(data['skema'])} skema")

# contoh script untuk tombol "Pakai contoh" di versi web
(AKAR / "docs" / "contoh_script.txt").write_text(
    (AKAR / "contoh_script.txt").read_text(encoding="utf-8"), encoding="utf-8")

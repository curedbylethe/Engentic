from pathlib import Path

Path(__file__).with_name(".setup-ran").write_text("setup ran\n", encoding="utf-8")

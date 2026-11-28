#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf>=1.24"]
# ///
"""Проверка оформления студенческой работы (только оформление, не содержание).

Usage:
    uv run gost_review.py РАБОТА.docx [--kind lab|practice|course|thesis] [--png] [--out отчёт.md]
    python gost_review.py РАБОТА.pdf          # без uv: для PDF нужен пакет PyMuPDF

Поддерживаются .docx, .doc и .pdf. Файл .docx читается напрямую (стили, поля,
колонтитулы) и, если установлен Microsoft Word, рендерится через него, чтобы
узнать настоящие страницы; PDF читается как есть. Отчёт — на русском, в Markdown.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gostreview.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

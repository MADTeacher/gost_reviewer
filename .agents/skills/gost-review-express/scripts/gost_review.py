#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf>=1.24"]
# ///
"""Проверка оформления студенческой работы (только оформление, не содержание).

Usage:
    uv run --no-project --with pymupdf python -I gost_review.py extract РАБОТА.docx --work-dir КАТАЛОГ
    python -I gost_review.py РАБОТА.pdf --no-render     # без uv: для PDF нужен пакет PyMuPDF
    gost_review.py {find|zoom|journal|report|rules} …   # --help печатает всё

Поддерживаются .docx, .doc, .rtf и .pdf. Скрипт ничего не оценивает: он измеряет
листы (документ Word рендерится через установленный Word, PDF читается как есть),
пишет паспорт каждого листа, его изображение и указатели всей работы. Решения
принимает тот, кто проверяет, — по журналу, из которого собирается отчёт.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gostreview.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

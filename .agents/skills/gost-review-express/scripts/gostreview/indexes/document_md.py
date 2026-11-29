"""The work as ``document.md`` tells it: ``markdown`` writes the whole index the way the one
who reads it sees — the beginning, the overview, the numbers, the outline, the objects,
the sources, the traces. A mixin of ``Index``.
"""
from __future__ import annotations

from collections import defaultdict

from ..pagesheet import num, shown
from ..textutil import NOT_IN_TOC, pages_word
from .unit import cell, kinds


class Markdown:
    # ---- Markdown ---------------------------------------------------------------------------
    def markdown(self) -> str:
        out: list[str] = []
        for part in (self._md_beginning, self._md_overview, self._md_numbers, self._md_outline,
                     self._md_headings, self._md_contents, self._md_objects, self._md_sources, self._md_traces):
            out += part()
        return "\n".join(out).rstrip() + "\n"

    def _md_beginning(self) -> list[str]:
        out = ["## Начало работы", ""]
        book = kinds()
        given = {kind: label for kind, _phrases, label in book}
        if self.doc is not None and self.doc.kind:
            out.append(f"- Вид работы задан при запуске: {given.get(self.doc.kind, self.doc.kind)}.")
        if self.first_part <= len(self.pages) and self.first_part > 1:
            out.append(f"- До первой части работы — {pages_word(range(1, self.first_part))}.")
        for kind, _phrases, label in book:
            hints = sorted({(ph, p, n) for k, ph, p, n in self.start["hints"] if k == kind})
            if hints:
                out.append("- Первые листы называют работу: "
                           + "; ".join(f"«{ph}» (с. {p}, стр. {n})" for ph, p, n in hints)
                           + f" — похоже на: {label}.")
        front = self.start["front"]
        for kind, lines in self.start["sheets"].items():
            out.append(f"- {pages_word(front).capitalize()}, если это {given[kind]}: из строк бланка найдены "
                       f"«{'», «'.join(lines['found'])}»" + (f"; не найдены «{'», «'.join(lines['missing'])}»"
                                                             if lines["missing"] else "") + ".")
        return out + [""]

    def _md_overview(self) -> list[str]:
        o = self.overview
        out = ["## Листы, поля, шрифты, интервалы — по всей работе", ""]
        rendered = any(s.get("rendered") for s in self.sheets.values())
        if not rendered:
            return out + ["Страницы не отрендерены: измерений нет, есть только то, что объявлено в файле.", ""]
        out.append("- Листы: " + "; ".join(
            f"{num(w, 1)} × {num(h, 1)} см — {len(pages)}" + (f" ({pages_word(pages)})" if len(o["sizes"]) > 1 else "")
            for (w, h), pages in sorted(o["sizes"].items(), key=lambda item: -len(item[1]))) + ".")
        for name, table in (("слева", o["left"]), ("сверху", o["top"])):
            common = max(table, key=lambda k: len(table[k]))
            rest = [f"{num(k, 1)} см — {pages_word(v)}" for k, v in sorted(table.items()) if k != common]
            out.append(f"- Край текста {name}: {num(common, 1)} см — на {len(table[common])} листах"
                       + ("; иначе: " + "; ".join(rest) if rest else "") + ".")
        whole = sum(o["chars"].values()) or 1
        out.append("- Шрифты на листах: " + "; ".join(
            f"{name} — {round(100 * o['chars'][name] / whole)} % знаков" + self._hint(set(pages))
            for name, pages in sorted(o["fonts"].items(), key=lambda item: -o["chars"][item[0]])[:8]) + ".")
        out.append("- Шаг строк на листах (в долях одинарного интервала; 1,50 — полуторный): " + "; ".join(
            f"{name} — {o['rows'][name]} строк" + self._hint(set(pages))
            for name, pages in sorted(o["steps"].items(), key=lambda item: -o["rows"][item[0]])[:6]) + ".")
        if o["indents"]:
            def how(name: str, count: int, pages: list[int], few: int) -> str:
                return f"{name} — {count}" + (f" ({pages_word(pages)})" if len(pages) <= few else "")

            out.append("- Отступ первой строки (абзацы от двух строк вне таблиц, листингов, заголовков и подписей): "
                       + "; ".join(how(f"{num(k, 2)} см", len(v), v, 6)
                                   for k, v in sorted(o["indents"].items(), key=lambda item: -len(item[1]))) + ".")
            out.append("- Как легли те же абзацы: " + "; ".join(
                how(name, len(v), v, 8) for name, v in sorted(o["kinds"].items(), key=lambda item: -len(item[1])))
                + ".")
        if o["blank"]:
            out.append(f"- Листы без текста и рисунков: {pages_word(o['blank'])}.")
        short = sorted(p for p, share in o["shares"].items() if share < 0.5)
        if short:
            out.append("- Листы, заполненные меньше чем наполовину: "
                       + "; ".join(f"с. {p} — {round(o['shares'][p] * 100)} %, {self._after(p)}"
                                   for p in short) + ".")
        if o["empties"]:
            out.append("- Пустые абзацы подряд: " + "; ".join(
                f"с. {p} ¶{a}" + (f"–¶{b}" if b != a else "") + f" ({n})" for p, a, b, n in o["empties"]) + ".")
        if o["running"]:
            out.append("- Повторяющийся текст (колонтитулы): " + "; ".join(
                f"«{shown(t, 60)}» — {n} листов" for t, n in o["running"].most_common(5)) + ".")
        out.append(f"- Всего: {len(self.units)} абзацев, рисунков — {len(self.pictures)}, таблиц на листах — "
                   f"{len(self.page_tables)}, формул — {len(self.formulas)}, строк листингов — "
                   f"{sum(run[0].marks['listing_lines'] for run in self.listings)}.")
        return out + [""]

    def _md_numbers(self) -> list[str]:
        out = ["## Номера страниц", ""]
        if not any(s.get("rendered") for s in self.sheets.values()):
            return out + ["Страницы не отрендерены: номеров на листах не видно; номера листов в разделе "
                          "«Работа по страницам» — по разрывам файла, приблизительные.", ""]
        parts = []
        for run in self.numbers["runs"]:
            offset, _deco = run["state"]
            where = f"с. {run['from']}" if run["from"] == run["to"] else f"с. {run['from']}–{run['to']}"
            if offset is None:
                parts.append(f"{where} — номера нет")
            elif run["from"] == run["to"]:
                parts.append(f"{where} — «{run['last']['text']}»")
            else:
                parts.append(f"{where} — «{run['first']['text']}» … «{run['last']['text']}»"
                             + (" (равен номеру листа)" if offset == 0 else
                                f" (номер листа {'− ' + str(-offset) if offset < 0 else '+ ' + str(offset)})"))
        out.append("- " + "; ".join(parts) + ".")
        out.append("- Где стоит: " + "; ".join(
            ("нет" if place == "нет" else f"{place} {align}") + f" — {n}"
            for (place, align), n in self.numbers["places"].most_common()) + ".")
        if self.numbers["decorated"]:
            out.append("- Напечатан иначе, чем просто число: "
                       + "; ".join(f"с. {p} — «{t}»" for p, t in self.numbers["decorated"]) + ".")
        return out + [""]

    def _md_outline(self) -> list[str]:
        out = ["## Работа по страницам (одна строка — один лист)", ""]
        seen = any(s.get("rendered") for s in self.sheets.values())
        for line in self.outline():
            number = f"номер «{line['number']['text']}»" if line["number"] else (
                "номера нет" if seen else "номер не виден")
            bits = [f"**{line['label']}**"] if line["label"] else []
            if line["blank"]:
                bits.append("ничего, кроме номера" if line["number"] else "пустой лист")
            if line["begins"]:
                bits.append(f"начало: стр. {line['begins'][0]} «{shown(line['begins'][1], 50)}»")
            if line["ends"]:
                bits.append(f"конец: стр. {line['ends'][0]} «{shown(line['ends'][1], 50)}»")
            if line["marks"]:
                bits.append("ещё: " + "; ".join(f"стр. {n} — {name}" for n, name in line["marks"]))
            if line["pictures"]:
                bits.append("рисунки: стр. " + ", ".join(str(n) for n in line["pictures"]))
            if line["tables"]:
                bits.append(f"таблиц: {line['tables']}")
            if line["fill"] is not None and line["fill"] < 0.5:
                bits.append(f"заполнен на {round(line['fill'] * 100)} %")
            out.append(f"- **с. {line['page']}** ({number}) — " + "; ".join(cell(b) for b in bits) + ".")
        return out + [""]

    def _md_headings(self) -> list[str]:
        out = ["## Заголовки и части работы (в порядке работы)", ""]
        body = [u for u in self.headings if "toc" not in u.marks]
        for u in body:
            out.append(f"- с. {u.page} ¶{u.para}" + (f" стр. {u.top}" if u.top is not None else "") + " — "
                       + cell("; ".join(u.words) or self._short_name(u)))
        numbers = [u.marks["number"] for u in body if u.marks.get("number")]
        if numbers:
            out.append("- Номера по порядку: " + ", ".join(numbers) + ".")
        return out + [""]

    def _md_contents(self) -> list[str]:
        out = ["## Содержание и страницы", ""]
        if not self.entries:
            out.append("Строк содержания не найдено: нет поля TOC и нет строк с отточием после заголовка «СОДЕРЖАНИЕ».")
            return out + [""]
        out += ["| № | Запись содержания | Номер в содержании | Где стоит в работе | Записано |",
                "|---|---|---|---|---|"]
        for n, (entry, toc) in enumerate(self.toc_entries(), 1):
            where = ", ".join(f"с. {p}" for p in toc["where"]) or "—"
            shape = []
            if toc.get("leader_kind"):
                shape.append({"отточие": "отточие", "табуляция": "табуляция", "пробелы": "пробелы",
                              "ничего": "без отточия"}[toc["leader_kind"]])
            if toc.get("indent") is not None:
                shape.append(f"отступ {num(toc['indent'], 2)} см")
            if toc.get("number_edge") is not None:
                shape.append("номер у правого края" if toc["number_edge"] <= 0.5
                             else f"номер в {num(toc['number_edge'], 1)} см от правого края")
            out.append(f"| {n} | {cell(toc['text'])} | {toc['page'] if toc['page'] else '—'} | {where} | "
                       f"{cell(', '.join(shape))} |")
        lost = [u for u in self.headings if "toc" not in u.marks and id(u) not in self.in_contents
                and u.marks.get("struct") != "СОДЕРЖАНИЕ" and u.marks.get("struct") not in NOT_IN_TOC
                and ("struct" in u.marks or "appendix" in u.marks or u.marks.get("styled")
                     or u.marks.get("number"))]
        if lost:
            out += ["", "Похоже на заголовки и части работы, но в содержании не найдено:",
                    "; ".join(f"с. {u.page} ¶{u.para} «{shown(u.text, 40)}»" for u in lost)]
        return out + [""]

    def _md_objects(self) -> list[str]:
        out = ["## Рисунки, таблицы, формулы, приложения — и ссылки на них", ""]
        if self.figures:
            out.append("**Подписи рисунков**")
            out += [f"- с. {u.page} ¶{u.para} — «{cell(shown(u.text, 70))}»; "
                    + cell("; ".join(w for w in u.words if not w.startswith("похоже на подпись")))
                    for u in self.figures]
            out.append("- Номера по порядку: " + ", ".join(u.marks["number"] for u in self.figures) + ".")
            out.append("")
        loose = [p for p in self.pictures if p["caption"] is None]
        apart = [p for p in self.pictures if p["caption"] is not None and p["caption"][0] != p["page"]]
        if loose:
            out.append("- Рисунки, после которых подписи не найдено: "
                       + "; ".join(f"с. {p['page']} стр. {p['n']}" for p in loose) + ".")
        if apart:
            out.append("- Рисунок и подпись на разных листах: "
                       + "; ".join(f"с. {p['page']} стр. {p['n']} → с. {p['caption'][0]} стр. {p['caption'][1]}"
                                   for p in apart) + ".")
        if self.page_tables:
            out.append("**Таблицы**")
            for g in self.page_tables:
                first, parts = g["parts"][0], g["parts"]
                out.append(f"- Таблица {('«' + g['number'] + '»') if g['number'] else 'без распознанной подписи'}: "
                           + "; ".join(f"с. {p['page']} — {p['rows']} × {p['cols']}, "
                                       f"{'с линиями' if p['borders'] == 'lines' else 'без линий'}" for p in parts))
                if g["name"]:
                    where = "" if g["name"][0] == first["page"] else f" (осталась на с. {g['name'][0]})"
                    out.append(f"  - подпись{where}: «{cell(shown(g['name'][2], 70))}»")
                elif first.get("above"):
                    w, n, text = first["above"]
                    out.append(f"  - подписи над таблицей не найдено; строкой выше — с. {w} стр. {n} "
                               f"«{cell(shown(text, 50))}»")
                else:
                    out.append("  - подписи не найдено: таблица открывает лист, на листе перед ней текста нет")
                for p in parts[1:]:
                    if p.get("cont"):
                        out.append(f"  - с. {p['page']}: над продолжением — «{cell(shown(p['cont'][2], 40))}» "
                                   f"(стр. {p['cont'][1]})")
                    elif p.get("above"):
                        w, n, text = p["above"]
                        out.append(f"  - с. {p['page']}: строки «Продолжение таблицы …» над продолжением нет, "
                                   f"строкой выше — стр. {n} «{cell(shown(text, 50))}»")
                    else:
                        out.append(f"  - с. {p['page']}: таблица открывает лист, "
                                   f"строки «Продолжение таблицы …» над ней нет")
                known = self.file_tables.get(g.get("id"))
                if known is not None and known.get("header_repeat"):
                    out.append("  - повтор заголовка граф задан в файле")
            numbers = [u.marks["number"] for u in self.tables_named]
            if numbers:
                out.append("- Номера подписей по порядку: " + ", ".join(numbers) + ".")
            out.append("")
        if self.formulas:
            out.append("**Формулы**")
            out.append("- " + "; ".join(
                (f"({u.marks['formula']['number']})" if u.marks["formula"]["number"] else "без номера")
                + f" — с. {u.page} ¶{u.para}" for u in self.formulas) + ".")
            out.append("")
        if self.appendices:
            out.append("**Приложения**")
            out += [f"- с. {u.page} ¶{u.para} — {cell('; '.join(u.words))}" for u in self.appendices]
            said = sorted(self.first_said, key=self.first_said.get)
            if said:
                out.append("- По порядку первых упоминаний в тексте: "
                           + ", ".join(f"{letter} ({pages_word([self.first_said[letter]])})" for letter in said) + ".")
            out.append("")
        lost = [r for r in self.refs if not r["where"]]
        if lost:
            out.append("- Ссылки на то, чего в работе не найдено: " + "; ".join(
                f"{r['said']} ({pages_word([r['page']], 'с.')})" for r in lost) + ".")
        short = [r for r in self.refs if r["short"]]
        if short:
            words: dict[str, list[int]] = defaultdict(list)
            for r in short:
                words[r["said"]].append(r["page"])
            out.append("- Ссылки, написанные сокращённо: " + "; ".join(
                f"«{said}» — {pages_word(pages)}" for said, pages in words.items()) + ".")
        return out + [""]

    def _md_sources(self) -> list[str]:
        out = ["## Список использованных источников и ссылки на источники", ""]
        if not self.sources:
            out.append("Записей источников не найдено: нет части «СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ» с записями под ней.")
            return out + [""]
        out += ["| № | Где запись | Упомянут в тексте |", "|---|---|---|"]
        for u in self.sources:
            said = self.cited.get(("источник", str(u.marks["source"])), [])
            out.append(f"| {u.marks['source'] if u.marks['source'] is not None else '—'} | с. {u.page} ¶{u.para} | "
                       + (pages_word([r["page"] for r in said]) or "—") + " |")
        numbers = [u.marks["source"] for u in self.sources]
        out += ["", "- Номера записей по порядку: " + ", ".join(str(n) if n is not None else "—" for n in numbers) + "."]
        first: dict[int, int] = {}
        for r in self.refs:
            if r["kind"] == "источник" and r["where"]:
                first.setdefault(int(r["number"]), r["page"])
        if first:
            out.append("- По порядку первых упоминаний в тексте: "
                       + ", ".join(str(n) for n in sorted(first, key=first.get)) + ".")
        return out + [""]

    def _md_traces(self) -> list[str]:
        out = ["## Найденные признаки набора (места найдены поиском — проверить на странице)", ""]
        if not self.found:
            out.append("Ничего из искомых признаков не найдено" + (
                "" if any(u.typed for u in self.units)
                else " (искалось в тексте, прочитанном с листов: текста файла нет — работа в PDF)") + ".")
        for name, entry in sorted(self.found.items(), key=lambda item: -item[1]["count"]):
            out.append(f"- {name} — {entry['count']} ({pages_word(entry['pages'])}).")
        torn = [(u, t) for u in self.units for t in u.marks.get("torn", [])]
        if torn:
            out.append("- Единица измерения оторвана от числа концом строки — "
                       + "; ".join(f"с. {u.page} стр. {u.rows[n]}" for u, (n, _a, _b) in torn) + ".")
        return out + [""]

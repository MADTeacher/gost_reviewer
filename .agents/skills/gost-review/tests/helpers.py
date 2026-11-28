"""Synthetic documents for the tests: built in memory, standard library only.

The paragraphs are written the way Word writes them (paragraph and run properties
as XML), so the DOCX reader is exercised on realistic packages.
"""
from __future__ import annotations

import io
import struct
import zipfile
import zlib

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
DOC_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W_DOC = "application/vnd.openxmlformats-officedocument.wordprocessingml"
CM = 567                      # twips in a centimetre
EMU_CM = 360000               # EMU in a centimetre

SENTENCES = (
    "Рассматриваемая модель опирается на понятие состояния объекта и переходов между ними. ",
    "Каждый переход снабжён условием срабатывания и действием, которое выполняется при переходе. ",
    "Такое описание позволяет обнаружить недостижимые состояния и лишние переходы на раннем этапе. ",
    "Проверка свойств модели выполняется на множестве тестовых сценариев, подготовленных заранее. ",
    "По результатам проверки строится отчёт, в котором перечислены найденные особенности модели. ",
    "Дальнейшая работа связана с расширением набора сценариев и уточнением условий переходов. ",
)

XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
# (style id, name in an ordinary document, name in the official GUAP template)
HEAD1, HEAD2, STRUCT = "Heading1", "Heading2", "StructElem"
STYLE_NAMES = {HEAD1: ("heading 1", "Заголовок раздела"),
               HEAD2: ("heading 2", "Заголовок подраздела"),
               STRUCT: ("Structural element", "Структурный элемент (без содержания)")}
NORMAL_NAME = ("Normal", "Основной текст")
DOC_DEFAULTS = ('<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
                '<w:sz w:val="28"/><w:szCs w:val="28"/><w:lang w:val="en-US"/>'
                '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
                '<w:spacing w:line="360" w:lineRule="auto"/><w:ind w:firstLine="709"/><w:jc w:val="both"/>'
                '</w:pPr></w:pPrDefault></w:docDefaults>')


def styles(template: bool = False, defaults: str = DOC_DEFAULTS) -> str:
    """``styles.xml``: Times New Roman 14 pt, 1,5 spacing, 1,25 cm indent, justified — and the
    paragraph styles of a work done properly (headings with «page break before», «keep with next»).
    ``template`` gives the styles the names they carry in the official GUAP template."""
    column = 1 if template else 0
    out = [XML_HEAD + f'<w:styles xmlns:w="{W_NS}"><w:docDefaults><w:rPrDefault><w:rPr>{defaults}'
           f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
           f'<w:name w:val="{NORMAL_NAME[column]}"/></w:style>']
    for sid, (outline, page_break) in ((HEAD1, (0, True)), (HEAD2, (1, False))):
        out.append(f'<w:style w:type="paragraph" w:styleId="{sid}">'
                   f'<w:name w:val="{STYLE_NAMES[sid][column]}"/><w:basedOn w:val="Normal"/>'
                   f'<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/>'
                   + ('<w:pageBreakBefore/>' if page_break else '')
                   + f'<w:outlineLvl w:val="{outline}"/></w:pPr><w:rPr><w:b/></w:rPr></w:style>')
    out.append(f'<w:style w:type="paragraph" w:styleId="{STRUCT}">'
               f'<w:name w:val="{STYLE_NAMES[STRUCT][column]}"/><w:basedOn w:val="Normal"/>'
               '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/>'
               '<w:pageBreakBefore/><w:ind w:firstLine="0"/><w:jc w:val="center"/></w:pPr>'
               '<w:rPr><w:b/></w:rPr></w:style>')
    out.append("</w:styles>")
    return "".join(out)


STYLES = styles()
PAGE_SETUP = ('<w:pgSz w:w="11906" w:h="16838"/>'
              '<w:pgMar w:top="1134" w:right="850" w:bottom="1134" w:left="1701" '
              'w:header="708" w:footer="708" w:gutter="0"/>')


def footer(align: str = "center") -> str:
    """A footer with the page number: the PAGE field, set to ``align``."""
    return (XML_HEAD + f'<w:ftr xmlns:w="{W_NS}"><w:p><w:pPr><w:jc w:val="{align}"/>'
            '<w:ind w:firstLine="0"/></w:pPr>'
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            '<w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>2</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>')


FOOTER = footer()
FOOTER_EMPTY = XML_HEAD + f'<w:ftr xmlns:w="{W_NS}"><w:p/></w:ftr>'
CONTENT_TYPES = (
    XML_HEAD + f'<Types xmlns="{CT_NS}">'
    f'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="png" ContentType="image/png"/>'
    f'<Override PartName="/word/document.xml" ContentType="{W_DOC}.document.main+xml"/>'
    f'<Override PartName="/word/styles.xml" ContentType="{W_DOC}.styles+xml"/>'
    f'<Override PartName="/word/footer1.xml" ContentType="{W_DOC}.footer+xml"/>'
    f'<Override PartName="/word/footer2.xml" ContentType="{W_DOC}.footer+xml"/>'
    '</Types>')
ROOT_RELS = (
    XML_HEAD + f'<Relationships xmlns="{PKG_REL}">'
    f'<Relationship Id="rId1" Type="{DOC_REL}/officeDocument" Target="word/document.xml"/>'
    '</Relationships>')


def rels(*items: tuple[str, str, str]) -> str:
    """``items``: (id, type of the relationship under the document namespace, target)."""
    body = "".join(f'<Relationship Id="{rid}" Type="{DOC_REL}/{kind}" Target="{target}"/>'
                   for rid, kind, target in items)
    return XML_HEAD + f'<Relationships xmlns="{PKG_REL}">{body}</Relationships>'


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def run(text: str, bold: bool = False, font: str | None = None, size: float | None = None,
        underline: bool = False) -> str:
    props = ""
    if font:
        props += f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
    if bold:
        props += "<w:b/>"
    if underline:
        props += '<w:u w:val="single"/>'
    if size:
        props += f'<w:sz w:val="{int(size * 2)}"/><w:szCs w:val="{int(size * 2)}"/>'
    return f"<w:r>{'<w:rPr>' + props + '</w:rPr>' if props else ''}" \
           f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r>'


TAB = "<w:r><w:tab/></w:r>"
PAGE_BREAK = '<w:r><w:br w:type="page"/></w:r>'


def para(runs, align: str | None = None, indent: float | None = None, line: float | None = None,
         new_page: bool = False, style: str | None = None, keep_next: bool = False,
         tabs: bool = False, left: float | None = None) -> str:
    props = ""
    if style:
        props += f'<w:pStyle w:val="{style}"/>'
    if keep_next:
        props += "<w:keepNext/>"
    if new_page:
        props += "<w:pageBreakBefore/>"
    if tabs:
        props += '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9070"/></w:tabs>'
    if line:
        props += f'<w:spacing w:line="{int(line * 240)}" w:lineRule="auto"/>'
    if indent is not None or left is not None:
        edge = f' w:left="{int(left * CM)}"' if left is not None else ""
        props += f'<w:ind{edge} w:firstLine="{int((indent or 0) * CM)}"/>'
    if align:
        props += f'<w:jc w:val="{align}"/>'
    body = "".join(runs) if not isinstance(runs, str) else runs
    return f"<w:p>{'<w:pPr>' + props + '</w:pPr>' if props else ''}{body}</w:p>"


def centered(text: str, bold: bool = False, **kwargs) -> str:
    return para(run(text, bold=bold), align="center", indent=0, **kwargs)


def paragraph(n: int, **kwargs) -> str:
    """The ``n``-th paragraph of running text (four sentences of the filler text)."""
    return para(run("".join(SENTENCES[(n + j) % len(SENTENCES)] for j in range(4))), **kwargs)


def prose(count: int, **kwargs) -> list[str]:
    """Running text: justified paragraphs of 1,5 spacing with a paragraph indent (the defaults)."""
    return [paragraph(n, **kwargs) for n in range(count)]


def table(rows: list[list[str]], header: bool = True, font: str | None = None) -> str:
    """A bordered table (``font`` sets the face of every cell — a listing is pasted in Consolas)."""
    out = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>'
           '<w:top w:val="single" w:sz="4"/><w:left w:val="single" w:sz="4"/>'
           '<w:bottom w:val="single" w:sz="4"/><w:right w:val="single" w:sz="4"/>'
           '<w:insideH w:val="single" w:sz="4"/><w:insideV w:val="single" w:sz="4"/>'
           '</w:tblBorders></w:tblPr><w:tblGrid>'
           + '<w:gridCol w:w="4000"/>' * len(rows[0]) + '</w:tblGrid>']
    for n, cells in enumerate(rows):
        mark = "<w:tblHeader/>" if header and n == 0 else ""
        out.append(f"<w:tr><w:trPr>{mark}</w:trPr>")
        for cell in cells:
            out.append('<w:tc><w:tcPr><w:tcW w:w="4000" w:type="dxa"/></w:tcPr>'
                       + para(run(cell, font=font), indent=0,
                              align="center" if n == 0 and header else "left", line=1.0)
                       + "</w:tc>")
        out.append("</w:tr>")
    out.append("</w:tbl>")
    return "".join(out)


def picture(rel_id: str = "rId9", width_cm: float = 10.0, height_cm: float = 6.0) -> str:
    """A paragraph with one inline picture."""
    cx, cy = int(width_cm * EMU_CM), int(height_cm * EMU_CM)
    drawing = (
        f'<w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="1" name="Рисунок 1"/>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="image1.png"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing>')
    return '<w:p><w:pPr><w:jc w:val="center"/><w:ind w:firstLine="0"/></w:pPr>' \
           f"<w:r>{drawing}</w:r></w:p>"


def png(width: int = 1200, height: int = 720) -> bytes:
    """A plain grey PNG of the given size in pixels."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    row = b"\x00" + b"\x80\x80\x80" * width
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b""))


def package(parts: list[str], page_numbers: bool = True, footer_xml: str | None = None,
            number_on_title: bool = False, image: bytes | None = None, picture_rel: bool = True,
            styles_xml: str | None = None, extra: dict | None = None) -> bytes:
    """A .docx with the given body paragraphs, the styles and — by default — the page number in
    the centred footer of every page but the title sheet. ``image`` replaces the picture."""
    refs = tail = ""
    # the styles reach Word only through their relationship: without it the part is ignored
    links = [("rId1", "styles", "styles.xml")]
    links += [("rId9", "image", "media/image1.png")] if picture_rel else []
    members: dict = {}
    if page_numbers:
        refs = '<w:footerReference w:type="default" r:id="rId2"/>'
        links.append(("rId2", "footer", "footer1.xml"))
        members["word/footer1.xml"] = footer_xml or FOOTER
        if not number_on_title:
            refs += '<w:footerReference w:type="first" r:id="rId3"/>'
            tail = "<w:titlePg/>"
            links.append(("rId3", "footer", "footer2.xml"))
            members["word/footer2.xml"] = FOOTER_EMPTY
    sect = f"<w:sectPr>{refs}{PAGE_SETUP}<w:cols w:space=\"708\"/>{tail}</w:sectPr>"
    document = (XML_HEAD + f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}" xmlns:wp="{WP_NS}" '
                f'xmlns:a="{A_NS}" xmlns:pic="{PIC_NS}"><w:body>{"".join(parts)}{sect}</w:body>'
                '</w:document>')
    members["word/document.xml"] = document
    members["word/styles.xml"] = styles_xml or styles()
    members["word/_rels/document.xml.rels"] = rels(*links)
    if picture_rel:
        members["word/media/image1.png"] = image if image is not None else png()
    members.update(extra or {})
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", ROOT_RELS)
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


# ---- a correct work (a course work by default), as a list of paragraphs -------------------------
HEADER = ("МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ",
          "ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ АВТОНОМНОЕ ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДЕНИЕ ВЫСШЕГО ОБРАЗОВАНИЯ",
          "САНКТ-ПЕТЕРБУРГСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ АЭРОКОСМИЧЕСКОГО ПРИБОРОСТРОЕНИЯ")
WORK_TYPE = {"course": "ПОЯСНИТЕЛЬНАЯ ЗАПИСКА", "lab": "ОТЧЕТ ПО ЛАБОРАТОРНОЙ РАБОТЕ",
             "practice": "ПРАКТИЧЕСКАЯ РАБОТА", "thesis": "БАКАЛАВРСКАЯ РАБОТА"}
# the lines of the blank below the header, in the order the blank keeps them
TITLE_LINES = {
    "course": ("Кафедра № 51", "КУРСОВАЯ РАБОТА (ПРОЕКТ) ЗАЩИЩЕНА С ОЦЕНКОЙ", "Руководитель: Петров П. П.",
               "ПО ДИСЦИПЛИНЕ «Моделирование»", "на тему: «Модель состояния объекта»",
               "Работу выполнил: студент группы 4513 Иванов И. И."),
    "lab": ("Кафедра № 51", "ОТЧЕТ ЗАЩИЩЕН С ОЦЕНКОЙ", "Преподаватель: Петров П. П.",
            "по дисциплине «Моделирование»", "Работу выполнил: студент группы 4513 Иванов И. И."),
    "practice": ("Кафедра № 51", "ОТЧЕТ ЗАЩИЩЕН С ОЦЕНКОЙ", "Руководитель: Петров П. П.",
                 "по дисциплине «Моделирование»", "Работу выполнил: студент группы 4513 Иванов И. И."),
    "thesis": ("ДОПУСТИТЬ К ЗАЩИТЕ", "Заведующий кафедрой: Петров П. П.",
               "на тему: «Модель состояния объекта»",
               "по направлению подготовки 09.03.04 «Программная инженерия»",
               "Студент группы 4513 Иванов И. И.", "Руководитель: Петров П. П."),
}
ASSIGNMENT_LINES = (
    "УТВЕРЖДАЮ", "Заведующий кафедрой: Петров П. П.",
    "ЗАДАНИЕ НА ВЫПОЛНЕНИЕ ВЫПУСКНОЙ КВАЛИФИКАЦИОННОЙ РАБОТЫ",
    "на тему: «Модель состояния объекта»", "Студент группы 4513 Иванов И. И.", "Руководитель: Петров П. П.",
    "ЦЕЛЬ РАБОТЫ — построить модель состояния объекта.",
    "ЗАДАЧИ — описать состояния, переходы и проверку свойств.",
    "СОДЕРЖАНИЕ РАБОТЫ — обзор, модель, проверка.",
    "СРОК СДАЧИ — май 2026 г.", "ЗАДАНИЕ ПРИНЯЛ",
)


def title_page(kind: str = "course", new_page: bool = False) -> list[str]:
    """The title sheet on the GUAP blank (``new_page``: the sheet opens a page)."""
    lines = [centered(line) for line in HEADER] + [""]
    head, rest = TITLE_LINES[kind][0], TITLE_LINES[kind][1:]
    if kind == "thesis":
        lines += [centered(head), centered(rest[0]), "", centered(WORK_TYPE[kind])] + \
                 [centered(line) for line in rest[1:]]
    else:
        lines += [centered(head), "", centered(WORK_TYPE[kind])] + [centered(line) for line in rest]
    lines += ["", centered("Санкт-Петербург 2026")]
    out = [line or "<w:p/>" for line in lines]
    if new_page:
        out[0] = centered(HEADER[0], new_page=True)
    return out


def assignment_sheet() -> list[str]:
    """The assignment sheet that follows the title sheet of a thesis."""
    return [centered(line, new_page=n == 0) for n, line in enumerate(ASSIGNMENT_LINES)]


# the assignment sheet of the older blanks, page by page: «Задание на дипломную работу» in place of
# «Задание на выполнение», numbered sections. The middle page carries none of the words the sheet
# begins and ends with. The header lines of the university stand on every page here — more than the
# blank has, to make sure they do not turn the next pages of the sheet into title sheets.
OLD_ASSIGNMENT_PAGES = (
    ("УТВЕРЖДАЮ", "Заведующий кафедрой: Петров П. П.", "ЗАДАНИЕ НА ДИПЛОМНУЮ РАБОТУ",
     "студенту группы 4513 Иванову И. И.", "на тему: «Модель состояния объекта»",
     "1 Основные исходные данные — модель объекта.",
     "2 Перечень и примерное содержание обязательных разделов — обзор, модель."),
    ("3 Задание на научно-библиографический поиск — обзор источников.",
     "4 Задачи по разделу экономики и организации производства — расчёт затрат.",
     "5 Задачи по разделу охраны труда и окружающей среды — требования."),
    ("6 Перечень обязательных чертежей и плакатов — схема, таблицы.",
     "Срок сдачи работы — май 2026 г.", "Руководитель", "Задание принял к исполнению"),
)
SIGNATURE_TABLE = [["", ""], ["подпись, дата", "инициалы, фамилия"]]


def old_assignment_sheet() -> list[str]:
    out: list[str] = []
    for n, page in enumerate(OLD_ASSIGNMENT_PAGES):
        lines = HEADER + page
        out += [centered(line, new_page=(m == 0)) for m, line in enumerate(lines)]
        if n == len(OLD_ASSIGNMENT_PAGES) - 1:
            out.insert(len(out) - 1, table(SIGNATURE_TABLE))
    return out


def referat_title() -> list[str]:
    """The title sheet of a реферат as the GUAP blank keeps it: «РЕФЕРАТ» stands on it, together
    with the table of the blank."""
    parts = [centered(line) for line in HEADER]
    parts += [centered("Кафедра № 51"), centered("ОЦЕНКА РЕФЕРАТА"), centered("Руководитель: Петров П. П."),
              table(SIGNATURE_TABLE), centered("РЕФЕРАТ", bold=True),
              para(run("по дисциплине: Моделирование")), para(run("Объём реферата: 10 страниц.")),
              centered("РЕФЕРАТ ВЫПОЛНИЛ"), centered("Студент группы 4513 Иванов И. И."),
              centered("Санкт-Петербург 2026")]
    return parts


TOC_ENTRIES = (("ВВЕДЕНИЕ", 3, 0), ("1 Название раздела", 4, 0), ("1.1 Название подраздела", 4, 1),
               ("ЗАКЛЮЧЕНИЕ", 6, 0), ("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", 7, 0))


def toc(entries=TOC_ENTRIES, field: bool = True) -> list[str]:
    """A collected table of contents: the TOC field with its entries as Word keeps them
    (a dotted tab leader; the entries of subsections stand one indent further right).
    Without ``field`` the same lines are typed by hand."""
    out = []
    for n, (title, page, level) in enumerate(entries):
        runs = []
        first, last = field and n == 0, field and n == len(entries) - 1
        if first:
            runs.append('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                        '<w:r><w:instrText xml:space="preserve"> TOC \\o "1-3" \\h \\z \\u '
                        '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>')
        runs += [run(title), TAB, run(str(page))]
        if last:
            runs.append('<w:r><w:fldChar w:fldCharType="end"/></w:r>')
        out.append(para(runs, indent=0, align="left", line=1.5, tabs=True, left=level * 0.7))
    return out


SOURCES = ("1. Иванов, И. И. Моделирование состояний : учебное пособие / И. И. Иванов. – "
           "Санкт-Петербург : Издательство, 2020. – 100 с.",
           "2. Петров, П. П. Проверка моделей : учебник / П. П. Петров. – Москва : Наука, 2019. – "
           "150 с.")


def part(text: str, template: bool = False, **kwargs) -> str:
    """A structural element («СОДЕРЖАНИЕ», «ВВЕДЕНИЕ»…): typed directly or, with ``template``,
    by the style of the GUAP template that carries all of it."""
    if template:
        return para(run(text), style=STRUCT)
    return centered(text, bold=True, new_page=True, **kwargs)


def work(kind: str = "course", template: bool = False) -> list[str]:
    """A work done properly from title sheet to list of sources (a course work by default)."""
    parts = title_page(kind)
    if kind == "thesis":
        parts += assignment_sheet()
        entries = tuple((title, page + 1, level) for title, page, level in TOC_ENTRIES)
    else:
        entries = TOC_ENTRIES                      # the sheet of the thesis adds a page before
    parts += [part("СОДЕРЖАНИЕ", template)] + toc(entries)
    parts += [part("ВВЕДЕНИЕ", template)]
    parts += prose(3)
    parts += [para(run("Цель работы раскрыта в источнике [1]. Методика взята из источника [2]."))]
    parts += [para(run("1 Название раздела"), style=HEAD1)] + prose(2)
    parts += [para(run("1.1 Название подраздела"), style=HEAD2)] + prose(1)
    parts += [para(run("Схема объекта показана на рисунке 1. Данные сведены в таблицу 1.")),
              picture(),
              centered("Рисунок 1 — Схема объекта"),
              para(run("Таблица 1 — Данные объекта"), indent=0, align="left", keep_next=True),
              table([["Параметр", "Значение"], ["Скорость", "10"], ["Ускорение", "20"]])]
    parts += [part("ЗАКЛЮЧЕНИЕ", template)] + prose(2)
    parts += [part("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", template)]
    parts += [para(run(text)) for text in SOURCES]
    return parts


def course_work(template: bool = False) -> list[str]:
    """A course work (explanatory note) done properly, paragraph by paragraph."""
    return work("course", template)


def course_work_bytes(template: bool = False, **kwargs) -> bytes:
    return package(course_work(template), styles_xml=styles(template), **kwargs)


def work_bytes(kind: str = "course", template: bool = False, **kwargs) -> bytes:
    return package(work(kind, template), styles_xml=styles(template), **kwargs)


PARA_END = "</w:t></w:r></w:p>"


def ends(text: str) -> str:
    """An anchor for ``swapped``/``without``: the paragraph whose text ends with ``text``."""
    return text + PARA_END


def swapped(parts: list[str], old: str, new: str) -> list[str]:
    """The paragraphs with those that contain ``old`` replaced by ``new``.

    ``old`` is looked up in the XML of a paragraph; ``ends(text)`` names the paragraph that
    ends with this text (not the line of the contents that continues with the page number).
    """
    return [new if old in part else part for part in parts]


def without(parts: list[str], *old: str) -> list[str]:
    """The paragraphs without those that contain any of ``old`` (see ``swapped``)."""
    return [part for part in parts if not any(one in part for one in old)]


def at(parts: list[str], anchor: str) -> int:
    """Where the paragraph that contains ``anchor`` stands."""
    return next(n for n, part in enumerate(parts) if anchor in part)


def moved(parts: list[str], anchor: str, delta: int) -> list[str]:
    """The paragraphs with the one that contains ``anchor`` shifted ``delta`` places."""
    n = at(parts, anchor)
    out = list(parts)
    out.insert(n + delta, out.pop(n))
    return out


def with_contents(parts: list[str], entries=TOC_ENTRIES, field: bool = True) -> list[str]:
    """The work with another table of contents under its «СОДЕРЖАНИЕ»."""
    rest = without(parts, 'w:leader="dot"')
    n = at(rest, ends("СОДЕРЖАНИЕ")) + 1
    return rest[:n] + toc(entries, field=field) + rest[n:]


# ---- running the checks on a synthetic document ------------------------------------------------
def read_docx(data: bytes, name: str = "work.docx"):
    """The classified model of an in-memory .docx."""
    import tempfile
    from pathlib import Path

    from gostreview.classify import classify
    from gostreview.docx_model import DocxReader

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / name
        path.write_bytes(data)
        return classify(DocxReader(str(path)).read())


def reviewed(data: bytes, kind: str | None = None, **options):
    """(document, context of the checks) for a synthetic .docx; ``kind`` is what --kind would say."""
    from gostreview import checks
    from gostreview.spec import load

    doc = read_docx(data)
    if kind is not None:
        doc.kind, doc.kind_source = kind, "argument"
    return doc, checks.run_all(doc, load(), **options)


def reviewed_file(path, kind: str | None = None, **options):
    """(document, context of the checks) for a file on the disk, read as the command reads it."""
    from gostreview import checks
    from gostreview.classify import classify
    from gostreview.pdf_model import PdfReader
    from gostreview.spec import load

    doc = classify(PdfReader(str(path)).read())
    if kind is not None:
        doc.kind, doc.kind_source = kind, "argument"
    return doc, checks.run_all(doc, load(), **options)


def found(ctx) -> set[str]:
    """Rules that fired, with their weight: «M FT-01» for a breach, «m TYP-01» for a remark."""
    return {("M " if item.severity == "major" else "m ") + item.rule for item in ctx.find.unique()}


def majors(ctx) -> set[str]:
    return {rule[2:] for rule in found(ctx) if rule.startswith("M")}


def minors(ctx) -> set[str]:
    return {rule[2:] for rule in found(ctx) if rule.startswith("m")}


def text_of(part: str) -> str:
    """The text between the tags of a paragraph, for tests that look for one in the document."""
    import re
    return " ".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", part))

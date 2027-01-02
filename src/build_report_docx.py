# -*- coding: utf-8 -*-
"""
build_report_docx.py — 把 report/主报告.md 转成排版好的 Word 文档

支持的 Markdown 子集：# / ## / ### 标题；段落；- 无序列表；1. 有序列表；
| 管道表格 |；![alt](path) 图片；``` 代码块；〔公式〕行；**加粗**、`代码` 行内样式。
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "report" / "主报告.md"
OUT = ROOT.parent / "AI_Agent自主学习与基金估值模型自我迭代方案_012920.docx"


def _data_dates():
    import csv, json
    nav_latest = "—"
    try:
        with open(ROOT / "data" / "nav.csv", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if rows:
            nav_latest = max(r["date"] for r in rows)[:10]
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    quote_latest = "—"
    try:
        meta = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8")).get("meta", {})
        quote_latest = meta.get("quotes_date") or "—"
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    return nav_latest, quote_latest

NAVY = RGBColor(0x1F, 0x3B, 0x57)
DARK = RGBColor(0x22, 0x22, 0x22)
GREY = RGBColor(0x66, 0x66, 0x66)
BODY_FONT = "宋体"
HEAD_FONT = "微软雅黑"
ASCII_FONT = "Times New Roman"
MONO_FONT = "Consolas"

INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")
URL_RE = re.compile(r"(https?://|www\.|[\w.-]+\.(?:com|cn|org|net)/|arxiv\.org)")


# ----------------------------------------------------------------------------- helpers
def set_run_font(run, east=BODY_FONT, ascii_font=ASCII_FONT, size=None, bold=None, color=None, italic=None):
    run.font.name = ascii_font
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:eastAsia"), east)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def shade(element_pr, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    element_pr.append(shd)


def add_runs(par, text, size=10.5, color=DARK, base_bold=False, east=BODY_FONT, ascii_font=ASCII_FONT):
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            r = par.add_run(part[2:-2])
            set_run_font(r, east, ascii_font, size, True, color)
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            r = par.add_run(part[1:-1])
            set_run_font(r, "宋体", MONO_FONT, max(size - 0.8, 7.5), base_bold, RGBColor(0x8B, 0x30, 0x1F))
        else:
            r = par.add_run(part)
            set_run_font(r, east, ascii_font, size, base_bold, color)


def para_fmt(par, before=0, after=4, line=1.38, first_indent=None, align=None, keep_next=False):
    pf = par.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = line
    if first_indent is not None:
        pf.first_line_indent = Cm(first_indent)
    if align is not None:
        par.alignment = align
    pf.keep_with_next = keep_next


def add_bottom_border(par, color="1F3B57", size=8):
    ppr = par._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), color)
    pbdr.append(bottom)
    ppr.append(pbdr)


def add_field(par, instr, size=8.5, color=GREY):
    run = par.add_run()
    fld_begin = OxmlElement("w:fldChar"); fld_begin.set(qn("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText"); instr_el.set(qn("xml:space"), "preserve"); instr_el.text = f" {instr} "
    fld_sep = OxmlElement("w:fldChar"); fld_sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t"); txt.text = "1"
    fld_end = OxmlElement("w:fldChar"); fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin); run._r.append(instr_el); run._r.append(fld_sep); run._r.append(txt); run._r.append(fld_end)
    set_run_font(run, BODY_FONT, ASCII_FONT, size, False, color)


# ----------------------------------------------------------------------------- document setup
def build_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.2)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.header_distance = Cm(1.2)
    sec.footer_distance = Cm(1.2)

    normal = doc.styles["Normal"]
    normal.font.name = ASCII_FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = DARK
    normal.element.get_or_add_rPr()
    rfonts = normal.element.rPr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts"); normal.element.rPr.append(rfonts)
    rfonts.set(qn("w:ascii"), ASCII_FONT); rfonts.set(qn("w:hAnsi"), ASCII_FONT); rfonts.set(qn("w:eastAsia"), BODY_FONT)

    # 页眉
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hr = hp.add_run("AI Agent 自主学习与基金估值模型自我迭代方案 · 012920")
    set_run_font(hr, HEAD_FONT, "Arial", 8, False, GREY)
    add_bottom_border(hp, "BFBFBF", 4)

    # 页脚（页码）
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("第 "); set_run_font(r, BODY_FONT, ASCII_FONT, 8.5, False, GREY)
    add_field(fp, "PAGE")
    r = fp.add_run(" 页 / 共 "); set_run_font(r, BODY_FONT, ASCII_FONT, 8.5, False, GREY)
    add_field(fp, "NUMPAGES")
    r = fp.add_run(" 页"); set_run_font(r, BODY_FONT, ASCII_FONT, 8.5, False, GREY)
    return doc


def cover(doc):
    for _ in range(5):
        p = doc.add_paragraph(); para_fmt(p, after=0, line=1.0)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; para_fmt(p, after=6, line=1.2)
    r = p.add_run("研究方案 · 内部参考"); set_run_font(r, HEAD_FONT, "Arial", 11, False, GREY)

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; para_fmt(p, before=6, after=4, line=1.25)
    r = p.add_run("让 AI Agent 自主学习并自我迭代的\n基金估值模型")
    set_run_font(r, HEAD_FONT, "Arial", 24, True, NAVY)

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; para_fmt(p, before=4, after=30, line=1.3)
    r = p.add_run("——调研、方案与 012920 实证")
    set_run_font(r, HEAD_FONT, "Arial", 16, False, NAVY)

    for text in [
        "实例基金：易方达全球成长精选混合（QDII）A（012920）",
        f"数据截至：净值 {_data_dates()[0]}（QDII 为 T+1 披露）；行情与汇率 {_data_dates()[1]}",
        "成果：M0–M5 估值模型族、逐日闭环原型、知识库与可复现回测",
        "日期：2026-12-31",
    ]:
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; para_fmt(p, after=6, line=1.3)
        r = p.add_run(text); set_run_font(r, BODY_FONT, ASCII_FONT, 11, False, DARK)

    for _ in range(4):
        p = doc.add_paragraph(); para_fmt(p, after=0, line=1.0)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; para_fmt(p, before=8, after=0, line=1.3)
    r = p.add_run("本报告基于公开披露数据与自建回测完成；模型输出为 T 日净值涨跌幅的统计估算，\n不是官方净值，不构成投资建议，也不参与基金正式估值。")
    set_run_font(r, BODY_FONT, ASCII_FONT, 8.5, False, GREY)

    doc.add_page_break()


# ----------------------------------------------------------------------------- parsing blocks
def parse_markdown(md_text: str):
    lines = md_text.splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1; continue
        if s == "---":
            i += 1; continue
        if s.startswith("```"):
            j = i + 1; buf = []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                buf.append(lines[j]); j += 1
            blocks.append(("code", buf)); i = j + 1; continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            blocks.append(("h", (len(m.group(1)), m.group(2).strip()))); i += 1; continue
        if s.startswith("!["):
            m = re.match(r"^!\[(.*?)\]\((.*?)\)$", s)
            blocks.append(("img", (m.group(1), m.group(2)))); i += 1; continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows)); continue
        if s.startswith("- "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:].strip()); i += 1
            blocks.append(("ul", items)); continue
        if re.match(r"^\d+\.\s+", s):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                m = re.match(r"^(\d+)\.\s+(.*)$", lines[i].strip())
                items.append((m.group(1), m.group(2))); i += 1
            blocks.append(("ol", items)); continue
        # paragraph: merge consecutive non-empty lines until next block marker
        buf = [s]; i += 1
        while i < len(lines):
            t = lines[i].strip()
            if (not t) or t.startswith(("#", "|", "- ", "```", "![")) or t == "---" or re.match(r"^\d+\.\s+", t):
                break
            buf.append(t); i += 1
        blocks.append(("p", "".join(buf)))
    return blocks


# ----------------------------------------------------------------------------- renderers
def add_heading(doc, level, text, first_h1=[True]):
    if level == 1:
        p = doc.add_paragraph(); para_fmt(p, before=6, after=10, line=1.25, align=WD_ALIGN_PARAGRAPH.LEFT, keep_next=True)
        r = p.add_run(text); set_run_font(r, HEAD_FONT, "Arial", 19, True, NAVY)
        add_bottom_border(p, "1F3B57", 10)
    elif level == 2:
        p = doc.add_paragraph(); para_fmt(p, before=14, after=6, line=1.25, keep_next=True)
        r = p.add_run(text); set_run_font(r, HEAD_FONT, "Arial", 15, True, NAVY)
        add_bottom_border(p, "9DB3C8", 6)
    elif level == 3:
        p = doc.add_paragraph(); para_fmt(p, before=9, after=3, line=1.25, keep_next=True)
        r = p.add_run(text); set_run_font(r, HEAD_FONT, "Arial", 12, True, NAVY)
    else:
        p = doc.add_paragraph(); para_fmt(p, before=6, after=2, line=1.25, keep_next=True)
        r = p.add_run(text); set_run_font(r, HEAD_FONT, "Arial", 10.5, True, DARK)
    return p


def add_paragraph(doc, text):
    p = doc.add_paragraph()
    if text.startswith("〔公式〕"):
        para_fmt(p, before=2, after=2, line=1.3, align=WD_ALIGN_PARAGRAPH.CENTER)
        r = p.add_run(text.replace("〔公式〕", "", 1).strip())
        set_run_font(r, BODY_FONT, ASCII_FONT, 10, False, RGBColor(0x1F, 0x3B, 0x57), italic=True)
        ppr = p._p.get_or_add_pPr()
        shade(ppr, "EEF3F8")
        return p
    has_url = bool(URL_RE.search(text))
    para_fmt(p, before=0, after=5, line=1.4, first_indent=0.74,
             align=WD_ALIGN_PARAGRAPH.LEFT if has_url else WD_ALIGN_PARAGRAPH.JUSTIFY)
    add_runs(p, text)
    return p


def add_bullets(doc, items, numbered=False):
    for k, it in enumerate(items, 1):
        p = doc.add_paragraph()
        probe = it[1] if numbered else it
        has_url = bool(URL_RE.search(probe))
        para_fmt(p, before=0, after=3, line=1.38,
                 align=WD_ALIGN_PARAGRAPH.LEFT if has_url else WD_ALIGN_PARAGRAPH.JUSTIFY)
        p.paragraph_format.left_indent = Cm(0.75)
        p.paragraph_format.first_line_indent = Cm(-0.45)
        if numbered:
            num, body = it
            r = p.add_run(f"{num}. "); set_run_font(r, BODY_FONT, ASCII_FONT, 10.5, True, NAVY)
            add_runs(p, body)
        else:
            r = p.add_run("• "); set_run_font(r, BODY_FONT, ASCII_FONT, 10.5, True, NAVY)
            add_runs(p, it)


def add_code(doc, lines):
    for ln in lines:
        p = doc.add_paragraph(); para_fmt(p, before=0, after=0, line=1.2)
        p.paragraph_format.left_indent = Cm(0.4)
        shade(p._p.get_or_add_pPr(), "F2F4F6")
        r = p.add_run(ln if ln else " ")
        set_run_font(r, "宋体", MONO_FONT, 8.5, False, RGBColor(0x33, 0x33, 0x33))
    sp = doc.add_paragraph(); para_fmt(sp, after=2, line=1.0)


def add_image(doc, alt, path_str):
    img = (MD.parent / path_str).resolve()
    if not img.exists():
        raise FileNotFoundError(img)
    p = doc.add_paragraph(); para_fmt(p, before=4, after=4, line=1.0, align=WD_ALIGN_PARAGRAPH.CENTER, keep_next=True)
    width = Cm(11.5) if "scatter" in img.name else Cm(16.4)
    p.add_run().add_picture(str(img), width=width)


def add_table(doc, rows):
    nrow, ncol = len(rows), max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    size = 8.0 if ncol >= 7 else (8.3 if ncol >= 5 else 8.8)
    table = doc.add_table(rows=nrow, cols=ncol)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    usable = 16.6
    for ri, row in enumerate(rows):
        tr = table.rows[ri]
        if ri == 0:
            trpr = tr._tr.get_or_add_trPr()
            hdr = OxmlElement("w:tblHeader"); hdr.set(qn("w:val"), "true"); trpr.append(hdr)
        for ci, cell_text in enumerate(row):
            cell = tr.cells[ci]
            cell.width = Cm(usable / ncol)
            par = cell.paragraphs[0]
            para_fmt(par, before=1, after=1, line=1.15,
                     align=WD_ALIGN_PARAGRAPH.CENTER if (ri == 0 or len(cell_text) <= 12) else WD_ALIGN_PARAGRAPH.LEFT)
            if ri == 0:
                shade(cell._tc.get_or_add_tcPr(), "DCE6F1")
                add_runs(par, cell_text, size=size, color=NAVY, base_bold=True, east=HEAD_FONT, ascii_font="Arial")
            else:
                add_runs(par, cell_text, size=size, color=DARK)
    # 表格后留白
    sp = doc.add_paragraph(); para_fmt(sp, before=0, after=2, line=1.0)


def main():
    md_text = MD.read_text(encoding="utf-8")
    blocks = parse_markdown(md_text)
    doc = build_document()
    cover(doc)
    # 跳过正文开头的标题/副标题/日期（封面已包含），从第一个“摘要”开始
    start = 0
    for k, (kind, payload) in enumerate(blocks):
        if kind == "h" and payload[0] == 2 and payload[1].strip() == "摘要":
            start = k
            break
    for kind, payload in blocks[start:]:
        if kind == "h":
            lvl, text = payload
            if lvl == 1:   # 封面已含主标题与副标题
                continue
            add_heading(doc, lvl, text)
        elif kind == "p":
            add_paragraph(doc, payload)
        elif kind == "ul":
            add_bullets(doc, payload)
        elif kind == "ol":
            add_bullets(doc, payload, numbered=True)
        elif kind == "code":
            add_code(doc, payload)
        elif kind == "img":
            add_image(doc, payload[0], payload[1])
        elif kind == "table":
            add_table(doc, payload)
    doc.save(OUT)
    print("saved:", OUT, f"({OUT.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()

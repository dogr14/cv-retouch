"""Small reusable DOCX building layer for the COMP9517 concept booklet."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Sequence

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BODY_FONT = "DengXian"
HEAD_FONT = "Microsoft YaHei"
CODE_FONT = "Consolas"

NAVY = RGBColor(0x14, 0x23, 0x3A)
TEAL = RGBColor(0x1E, 0x8C, 0x7E)
TEAL_DARK = RGBColor(0x14, 0x65, 0x5C)
AMBER = RGBColor(0xD9, 0x7B, 0x2E)
GRAY = RGBColor(0x5A, 0x66, 0x78)
SOFT_GRAY = RGBColor(0x84, 0x91, 0xA2)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PALE = "F4F8FA"
PALE_TEAL = "F1F8F5"
PALE_AMBER = "FFF7EA"
BORDER = "D8E0E8"

STATUS_COLORS = {
    "直接使用": TEAL_DARK,
    "推理使用": TEAL_DARK,
    "间接相关": AMBER,
    "课程知识": GRAY,
}

# Ordered child tags used by the small custom OOXML helpers. Word requires these
# sequences; keeping them correct also avoids repair prompts when the DOCX is opened.
PPR_ORDER = [
    "w:pStyle", "w:keepNext", "w:keepLines", "w:pageBreakBefore", "w:framePr",
    "w:widowControl", "w:numPr", "w:suppressLineNumbers", "w:pBdr", "w:shd",
    "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
    "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN",
    "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
    "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
    "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl",
    "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
]
TCPR_ORDER = [
    "w:cnfStyle", "w:tcW", "w:gridSpan", "w:hMerge", "w:vMerge",
    "w:tcBorders", "w:shd", "w:noWrap", "w:tcMar", "w:textDirection",
    "w:tcFitText", "w:vAlign", "w:hideMark", "w:headers", "w:cellIns",
    "w:cellDel", "w:cellMerge", "w:tcPrChange",
]
TBLPR_ORDER = [
    "w:tblStyle", "w:tblpPr", "w:tblOverlap", "w:bidiVisual",
    "w:tblStyleRowBandSize", "w:tblStyleColBandSize", "w:tblW", "w:jc",
    "w:tblCellSpacing", "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout",
    "w:tblCellMar", "w:tblLook", "w:tblCaption", "w:tblDescription",
    "w:tblPrChange",
]
RPR_ORDER = [
    "w:rStyle", "w:rFonts", "w:b", "w:bCs", "w:i", "w:iCs", "w:caps",
    "w:smallCaps", "w:strike", "w:dstrike", "w:outline", "w:shadow",
    "w:emboss", "w:imprint", "w:noProof", "w:snapToGrid", "w:vanish",
    "w:webHidden", "w:color", "w:spacing", "w:w", "w:kern", "w:position",
    "w:sz", "w:szCs", "w:highlight", "w:u", "w:effect", "w:bdr", "w:shd",
    "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang",
    "w:eastAsianLayout", "w:specVanish", "w:oMath",
]


def _insert_ordered(parent, child, order: Sequence[str]) -> None:
    """Insert child into parent at its schema position, replacing an existing same-tag child."""
    tag = child.tag
    for existing in list(parent):
        if existing.tag == tag:
            parent.remove(existing)
    names = [qn(x) for x in order]
    if tag not in names:
        parent.append(child)
        return
    idx = names.index(tag)
    for existing in list(parent):
        if existing.tag in names and names.index(existing.tag) > idx:
            existing.addprevious(child)
            return
    parent.append(child)


def _set_rfonts(rpr, ascii_name: str, east_asia: str) -> None:
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(attr), None)
    rfonts.set(qn("w:ascii"), ascii_name)
    rfonts.set(qn("w:hAnsi"), ascii_name)
    rfonts.set(qn("w:eastAsia"), east_asia)
    rfonts.set(qn("w:cs"), ascii_name)


def _style_font(style, name: str, east_asia: str, size: float, color: RGBColor,
                bold: bool = False, italic: bool = False) -> None:
    style.font.name = name
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = italic
    style.font.color.rgb = color
    _set_rfonts(style.element.get_or_add_rPr(), name, east_asia)


def _run_font(run, name: str, east_asia: str, size: float, color: RGBColor | None = None,
              bold: bool | None = None, italic: bool | None = None) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    _set_rfonts(run._element.get_or_add_rPr(), name, east_asia)


def _cell_shade(tcpr, fill: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    _insert_ordered(tcpr, shd, TCPR_ORDER)


def _para_shade(paragraph, fill: str) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    _insert_ordered(ppr, shd, PPR_ORDER)


def _para_border(paragraph, color: str = "D8E0E8", sides: str = "bottom",
                 sz: int = 8, space: int = 2) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = ppr.find(qn("w:pBdr"))
    if pbdr is None:
        pbdr = OxmlElement("w:pBdr")
        _insert_ordered(ppr, pbdr, PPR_ORDER)
    for side in sides.split(","):
        tag = qn(f"w:{side.strip()}")
        edge = OxmlElement(f"w:{side.strip()}")
        edge.set(qn("w:val"), "single")
        edge.set(qn("w:sz"), str(sz))
        edge.set(qn("w:space"), str(space))
        edge.set(qn("w:color"), color)
        pbdr.append(edge)


def _font_scale(size: float) -> float:
    return size


def _add_field(paragraph, instr: str, placeholder: str = "1", size: float = 8.0,
               color: RGBColor = GRAY) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._r.append(begin)
    run2 = paragraph.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    run2._r.append(it)
    run3 = paragraph.add_run()
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run3._r.append(sep)
    run4 = paragraph.add_run(placeholder)
    _run_font(run4, HEAD_FONT, HEAD_FONT, size, color)
    run5 = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run5._r.append(end)


class Book:
    def __init__(self, *, content_width_cm: float = 17.2):
        self.doc = Document()
        self.content_width_cm = content_width_cm
        self._setup_page()
        self._setup_styles()
        self._setup_header_footer()

    # ------------------------------------------------------------------ setup
    def _setup_page(self) -> None:
        sec = self.doc.sections[0]
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.left_margin = Cm(1.9)
        sec.right_margin = Cm(1.9)
        sec.top_margin = Cm(2.05)
        sec.bottom_margin = Cm(1.75)
        sec.header_distance = Cm(0.9)
        sec.footer_distance = Cm(0.85)
        sec.different_first_page_header_footer = True

    def _setup_styles(self) -> None:
        styles = self.doc.styles

        normal = styles["Normal"]
        _style_font(normal, BODY_FONT, BODY_FONT, 10.5, RGBColor(0x20, 0x2A, 0x36))
        pf = normal.paragraph_format
        pf.line_spacing = 1.36
        pf.space_before = Pt(0)
        pf.space_after = Pt(4)

        for name, size, color in [
            ("Heading 1", 20, NAVY),
            ("Heading 2", 13.2, TEAL_DARK),
            ("Heading 3", 11, NAVY),
        ]:
            st = styles[name]
            _style_font(st, HEAD_FONT, HEAD_FONT, size, color, bold=True)
            st.paragraph_format.keep_with_next = True
            if name == "Heading 1":
                st.paragraph_format.space_before = Pt(0)
                st.paragraph_format.space_after = Pt(8)
                st.paragraph_format.line_spacing = 1.05
            elif name == "Heading 2":
                st.paragraph_format.space_before = Pt(12)
                st.paragraph_format.space_after = Pt(3)
                st.paragraph_format.line_spacing = 1.1
            else:
                st.paragraph_format.space_before = Pt(8)
                st.paragraph_format.space_after = Pt(2)
                st.paragraph_format.line_spacing = 1.1

        def add_style(name: str, *, based_on: str = "Normal", font: str = BODY_FONT,
                      size: float = 10.5, color: RGBColor = RGBColor(0x20, 0x2A, 0x36),
                      bold: bool = False, italic: bool = False):
            if name in styles:
                st = styles[name]
            else:
                st = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            st.base_style = styles[based_on]
            _style_font(st, font, font, size, color, bold=bold, italic=italic)
            return st

        body = add_style("Body", size=10.5)
        body.paragraph_format.first_line_indent = Cm(0.74)
        body.paragraph_format.space_after = Pt(4)
        body.paragraph_format.line_spacing = 1.38

        lead = add_style("Lead", size=11, color=NAVY)
        lead.paragraph_format.space_after = Pt(6)
        lead.paragraph_format.line_spacing = 1.38

        bullet = add_style("Bullet", size=10.5)
        bullet.paragraph_format.left_indent = Cm(0.58)
        bullet.paragraph_format.first_line_indent = Cm(-0.36)
        bullet.paragraph_format.space_after = Pt(2)
        bullet.paragraph_format.line_spacing = 1.28

        num = add_style("Number", size=10.5)
        num.paragraph_format.left_indent = Cm(0.58)
        num.paragraph_format.first_line_indent = Cm(-0.36)
        num.paragraph_format.space_after = Pt(2)
        num.paragraph_format.line_spacing = 1.28

        caption = add_style("Caption", size=8.6, color=GRAY)
        caption.paragraph_format.space_before = Pt(3)
        caption.paragraph_format.space_after = Pt(8)
        caption.paragraph_format.line_spacing = 1.16

        table_text = add_style("TableText", size=8.6)
        table_text.paragraph_format.space_before = Pt(1)
        table_text.paragraph_format.space_after = Pt(1)
        table_text.paragraph_format.line_spacing = 1.08

        formula = add_style("Formula", font=CODE_FONT, size=9.6, color=NAVY)
        formula.paragraph_format.left_indent = Cm(0.35)
        formula.paragraph_format.space_before = Pt(2)
        formula.paragraph_format.space_after = Pt(5)
        formula.paragraph_format.line_spacing = 1.15

        meta = add_style("Meta", size=8.6, color=GRAY)
        meta.paragraph_format.space_before = Pt(0)
        meta.paragraph_format.space_after = Pt(5)

        small = add_style("Small", size=9.0, color=GRAY)
        small.paragraph_format.space_after = Pt(3)

        hint = add_style("Hint", size=8.7, color=GRAY)
        hint.paragraph_format.space_before = Pt(2)
        hint.paragraph_format.space_after = Pt(2)
        hint.paragraph_format.line_spacing = 1.22

        toc = add_style("TOC", size=10.5, color=NAVY)
        toc.paragraph_format.space_after = Pt(5)
        toc.paragraph_format.line_spacing = 1.15

        callout_title = add_style("CalloutTitle", size=9.8, color=TEAL_DARK, bold=True)
        callout_title.paragraph_format.space_after = Pt(2)
        callout_title.paragraph_format.line_spacing = 1.1

        callout_body = add_style("CalloutBody", size=9.3)
        callout_body.paragraph_format.space_after = Pt(2)
        callout_body.paragraph_format.line_spacing = 1.25

        cell_bullet = add_style("CellBullet", size=9.3)
        cell_bullet.paragraph_format.left_indent = Cm(0.43)
        cell_bullet.paragraph_format.first_line_indent = Cm(-0.28)
        cell_bullet.paragraph_format.space_after = Pt(1)
        cell_bullet.paragraph_format.line_spacing = 1.22

        ref = add_style("Ref", size=8.8, color=GRAY)
        ref.paragraph_format.left_indent = Cm(0.52)
        ref.paragraph_format.first_line_indent = Cm(-0.52)
        ref.paragraph_format.space_after = Pt(3)
        ref.paragraph_format.line_spacing = 1.2

        cover_over = add_style("CoverOverline", font=HEAD_FONT, size=10, color=TEAL, bold=True)
        cover_over.paragraph_format.space_after = Pt(8)

        cover_title = add_style("CoverTitle", font=HEAD_FONT, size=30, color=NAVY, bold=True)
        cover_title.paragraph_format.line_spacing = 1.0
        cover_title.paragraph_format.space_after = Pt(10)

        cover_sub = add_style("CoverSubtitle", font=HEAD_FONT, size=18, color=TEAL_DARK, bold=True)
        cover_sub.paragraph_format.space_after = Pt(6)

        cover_meta = add_style("CoverMeta", size=10.2, color=GRAY)
        cover_meta.paragraph_format.space_after = Pt(4)

        cover_small = add_style("CoverSmall", size=8.7, color=SOFT_GRAY)
        cover_small.paragraph_format.space_after = Pt(2)

        # Make sure default table cells do not inherit an unexpected indent.
        # (Table and callout paragraphs use explicit styles below.)

    def _setup_header_footer(self) -> None:
        sec = self.doc.sections[0]
        # Header: only from page 2 onward because different_first_page_header_footer is on.
        hp = sec.header.paragraphs[0]
        hp.paragraph_format.space_after = Pt(0)
        hp.paragraph_format.tab_stops.add_tab_stop(Cm(self.content_width_cm), WD_TAB_ALIGNMENT.RIGHT)
        r = hp.add_run("UNSW COMP9517 · 概念篇")
        _run_font(r, HEAD_FONT, HEAD_FONT, 7.6, GRAY)
        r = hp.add_run("\t从图像形成到 2.5D 动态壁纸")
        _run_font(r, HEAD_FONT, HEAD_FONT, 7.6, SOFT_GRAY)
        _para_border(hp, color="DCE5EA", sides="bottom", sz=4, space=4)

        fp = sec.footer.paragraphs[0]
        fp.paragraph_format.space_after = Pt(0)
        fp.paragraph_format.tab_stops.add_tab_stop(Cm(self.content_width_cm), WD_TAB_ALIGNMENT.RIGHT)
        r = fp.add_run("独立学习资料 · 非 UNSW 官方讲义")
        _run_font(r, HEAD_FONT, HEAD_FONT, 7.4, SOFT_GRAY)
        r = fp.add_run("\t第 ")
        _run_font(r, HEAD_FONT, HEAD_FONT, 7.4, GRAY)
        _add_field(fp, "PAGE", placeholder="1", size=7.4, color=GRAY)
        r = fp.add_run(" 页 / 共 ")
        _run_font(r, HEAD_FONT, HEAD_FONT, 7.4, GRAY)
        _add_field(fp, "NUMPAGES", placeholder="1", size=7.4, color=GRAY)
        r = fp.add_run(" 页")
        _run_font(r, HEAD_FONT, HEAD_FONT, 7.4, GRAY)

    # --------------------------------------------------------------- text API
    def p(self, text: str = "", *, style: str = "Body", align: WD_ALIGN_PARAGRAPH | None = None,
          keep_with_next: bool = False, size: float | None = None, color: RGBColor | None = None,
          font: str | None = None):
        p = self.doc.add_paragraph(style=style)
        if align is not None:
            p.alignment = align
        p.paragraph_format.keep_with_next = keep_with_next
        if text:
            self._inline(p, text, size=size, color=color, font=font)
        return p

    def _inline(self, p, text: str, *, size: float | None = None,
                color: RGBColor | None = None, font: str | None = None) -> None:
        # Supports **bold** and `code` inline.
        tokens = re.split(r"(\*\*.*?\*\*|`[^`]+`)", text)
        for token in tokens:
            if not token:
                continue
            if token.startswith("**") and token.endswith("**") and len(token) >= 4:
                run = p.add_run(token[2:-2])
                if font is not None:
                    _set_rfonts(run._element.get_or_add_rPr(), font, font)
                    run.font.name = font
                if size is not None:
                    run.font.size = Pt(size)
                if color is not None:
                    run.font.color.rgb = color
                run.bold = True
            elif token.startswith("`") and token.endswith("`") and len(token) >= 2:
                run = p.add_run(token[1:-1])
                run.font.name = CODE_FONT
                _set_rfonts(run._element.get_or_add_rPr(), CODE_FONT, HEAD_FONT)
                if size is not None:
                    run.font.size = Pt(size - 0.4)
                run.font.color.rgb = TEAL_DARK
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), "EEF5F3")
                _insert_ordered(run._element.get_or_add_rPr(), shd, RPR_ORDER)
            else:
                run = p.add_run(token)
                if font is not None:
                    _set_rfonts(run._element.get_or_add_rPr(), font, font)
                    run.font.name = font
                if size is not None:
                    run.font.size = Pt(size)
                if color is not None:
                    run.font.color.rgb = color

    def h1(self, title: str, *, page_break: bool = True, kicker: str | None = None,
           bottom_border: bool = True):
        p = self.doc.add_paragraph(style="Heading 1")
        if page_break:
            p.paragraph_format.page_break_before = True
        if kicker:
            # Optional small kicker at the top of the page.
            kp = self.doc.add_paragraph(style="Meta")
            if page_break:
                kp.paragraph_format.page_break_before = True
            kp.paragraph_format.space_after = Pt(3)
            r = kp.add_run(kicker)
            _run_font(r, HEAD_FONT, HEAD_FONT, 8.0, TEAL, bold=True)
            # The heading is added after the kicker; unhook its page break in this branch.
            p.paragraph_format.page_break_before = False
        run = p.add_run(title)
        _run_font(run, HEAD_FONT, HEAD_FONT, 20, NAVY, bold=True)
        if bottom_border:
            _para_border(p, color="9ECCC5", sides="bottom", sz=10, space=4)
        return p

    def h2(self, title: str):
        p = self.doc.add_paragraph(style="Heading 2")
        r = p.add_run(title)
        _run_font(r, HEAD_FONT, HEAD_FONT, 13.2, TEAL_DARK, bold=True)
        return p

    def h3(self, title: str):
        p = self.doc.add_paragraph(style="Heading 3")
        r = p.add_run(title)
        _run_font(r, HEAD_FONT, HEAD_FONT, 11, NAVY, bold=True)
        return p

    def lead(self, text: str):
        return self.p(text, style="Lead")

    def bullets(self, items: Sequence[str], *, style: str = "Bullet") -> None:
        for item in items:
            p = self.doc.add_paragraph(style=style)
            r = p.add_run("•  ")
            _run_font(r, BODY_FONT, BODY_FONT, 10.2, TEAL)
            self._inline(p, item)

    def numbers(self, items: Sequence[str]) -> None:
        for i, item in enumerate(items, 1):
            p = self.doc.add_paragraph(style="Number")
            r = p.add_run(f"{i}.  ")
            _run_font(r, BODY_FONT, BODY_FONT, 10.2, TEAL_DARK, bold=True)
            self._inline(p, item)

    def small(self, text: str, *, align: WD_ALIGN_PARAGRAPH | None = None):
        return self.p(text, style="Small", align=align)

    def hint(self, text: str):
        return self.p(text, style="Hint")

    def meta(self, course: str, status: str, *, status_color: RGBColor | None = None):
        p = self.doc.add_paragraph(style="Meta")
        r = p.add_run("课程对齐：" + course + "　｜　项目状态：")
        _run_font(r, HEAD_FONT, HEAD_FONT, 8.6, GRAY)
        r2 = p.add_run(status)
        _run_font(r2, HEAD_FONT, HEAD_FONT, 8.6, status_color or STATUS_COLORS.get(status, GRAY), bold=True)
        return p

    def rule(self, *, color: str = "9ECCC5", sides: str = "bottom", sz: int = 8,
             space: int = 4):
        p = self.doc.add_paragraph(style="Small")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(6)
        _para_border(p, color=color, sides=sides, sz=sz, space=space)
        return p

    def spacer(self, points: float = 6):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(points)
        return p

    def formula(self, text: str):
        p = self.doc.add_paragraph(style="Formula")
        run = p.add_run(text)
        _run_font(run, CODE_FONT, HEAD_FONT, 9.6, NAVY)
        _para_shade(p, PALE)
        _para_border(p, color="CDE3DE", sides="left", sz=14, space=7)
        return p

    def callout(self, title: str, blocks: Iterable[tuple[str, str | Sequence[str]]], *,
                kind: str = "teal", title_color: RGBColor | None = None):
        """Add a 1-cell shaded callout. blocks: ('p', text) or ('b', [items])."""
        if kind == "amber":
            fill, border_hex, default_title = PALE_AMBER, "D97B29", AMBER
        elif kind == "gray":
            fill, border_hex, default_title = "F4F6F8", "5A6678", GRAY
        else:
            fill, border_hex, default_title = PALE_TEAL, "1E8C7E", TEAL_DARK
        tbl = self.doc.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        tbl.columns[0].width = Cm(self.content_width_cm)
        cell = tbl.cell(0, 0)
        cell.width = Cm(self.content_width_cm)
        tcPr = cell._tc.get_or_add_tcPr()
        _cell_shade(tcPr, fill)
        tcBorders = OxmlElement("w:tcBorders")
        for side, val, sz, col in [
            ("top", "nil", 0, "auto"), ("left", "single", 24, border_hex), ("bottom", "nil", 0, "auto"),
            ("right", "nil", 0, "auto"),
        ]:
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), val)
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), col)
            tcBorders.append(el)
        _insert_ordered(tcPr, tcBorders, TCPR_ORDER)
        mar = OxmlElement("w:tcMar")
        for side, w in (("top", "120"), ("left", "190"), ("bottom", "90"), ("right", "170")):
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:w"), w)
            e.set(qn("w:type"), "dxa")
            mar.append(e)
        _insert_ordered(tcPr, mar, TCPR_ORDER)
        row_pr = tbl.rows[0]._tr.get_or_add_trPr()
        row_pr.append(OxmlElement("w:cantSplit"))
        paragraphs = cell.paragraphs
        p0 = paragraphs[0]
        p0.style = self.doc.styles["CalloutTitle"]
        r = p0.add_run(title)
        _run_font(r, HEAD_FONT, HEAD_FONT, 9.8, title_color or default_title, bold=True)
        for idx, (kind_b, content) in enumerate(blocks):
            if kind_b == "p":
                p = cell.add_paragraph(style="CalloutBody")
                self._inline(p, str(content), size=9.3)
            elif kind_b == "b":
                for item in content:  # type: ignore[union-attr]
                    p = cell.add_paragraph(style="CellBullet")
                    r = p.add_run("•  ")
                    _run_font(r, BODY_FONT, BODY_FONT, 9.2, default_title)
                    self._inline(p, str(item), size=9.3)
            elif kind_b == "hint":
                p = cell.add_paragraph(style="Hint")
                self._inline(p, str(content), size=8.7)
        return tbl

    def learning_box(self, items: Sequence[str]):
        return self.callout("学习目标", [("b", items)], kind="teal")

    def project_box(self, status: str, text: str, *, more: Sequence[str] = ()) -> None:
        color = STATUS_COLORS.get(status, TEAL_DARK)
        self.callout(f"项目连线 · {status}", [("p", text), *[("p", x) for x in more]], kind="teal",
                     title_color=color)

    def selfcheck_box(self, questions: Sequence[str], hints: Sequence[str]):
        return self.callout("先答后看", [("b", questions), ("hint", "检查点：" + " ".join(hints))],
                            kind="amber")

    def table(self, headers: Sequence[str], rows: Sequence[Sequence[str]], widths_cm: Sequence[float], *,
              caption: str | None = None, font_size: float = 8.6, header_fill: str = "20364F",
              zebra: bool = True):
        if caption:
            cp = self.p(caption, style="Caption", align=WD_ALIGN_PARAGRAPH.LEFT, keep_with_next=True)
            cp.paragraph_format.space_after = Pt(3)
        tbl = self.doc.add_table(rows=1 + len(rows), cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        tblPr = tbl._tbl.tblPr
        for i, width in enumerate(widths_cm):
            tbl.columns[i].width = Cm(width)
        tblBorders = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), "4")
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), BORDER)
            tblBorders.append(el)
        _insert_ordered(tblPr, tblBorders, TBLPR_ORDER)

        for i, header in enumerate(headers):
            c = tbl.rows[0].cells[i]
            c.width = Cm(widths_cm[i])
            _cell_shade(c._tc.get_or_add_tcPr(), header_fill)
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = c.paragraphs[0]
            p.style = self.doc.styles["TableText"]
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            self._inline(p, str(header), size=font_size, color=WHITE, font=HEAD_FONT)
            for run in p.runs:
                run.bold = True
        tbl.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for ri, row in enumerate(rows, start=1):
            tr = tbl.rows[ri]
            tr._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for ci, value in enumerate(row):
                c = tr.cells[ci]
                c.width = Cm(widths_cm[ci])
                c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                if zebra and ri % 2 == 0:
                    _cell_shade(c._tc.get_or_add_tcPr(), "F5F8FA")
                p = c.paragraphs[0]
                p.style = self.doc.styles["TableText"]
                self._inline(p, str(value), size=font_size)
        return tbl

    def figure(self, path: Path, caption: str, *, width_cm: float = 16.4, space_before: int = 4):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.keep_with_next = True
        run = p.add_run()
        run.add_picture(str(path), width=Cm(width_cm))
        cp = self.p(caption, style="Caption", align=WD_ALIGN_PARAGRAPH.CENTER)
        cp.paragraph_format.space_after = Pt(8)
        return p

    def save(self, path: Path) -> None:
        self.doc.core_properties.title = "从图像形成到 2.5D 动态壁纸：COMP9517 概念篇"
        self.doc.core_properties.subject = "COMP9517 Computer Vision 概念学习手册"
        self.doc.core_properties.author = "Independent study notes"
        self.doc.core_properties.keywords = "COMP9517, computer vision, 2.5D, Blender, wallpaper"
        self.doc.core_properties.comments = "概念篇，非 UNSW 官方讲义。"
        self.doc.save(path)

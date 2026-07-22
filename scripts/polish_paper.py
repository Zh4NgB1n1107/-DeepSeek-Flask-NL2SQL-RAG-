#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""润色论文docx：优化段落间距、确保三线表、统一字体"""

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn, nsdecls
from docx.oxml import parse_xml
import os

path = r'e:\qq\任务一2.rar\任务一2 (1)\任务一\result\论文_上市公司财报智能问数助手.docx'
doc = Document(path)

# 1. 确保所有正文段落1.5倍行距
for para in doc.paragraphs:
    pf = para.paragraph_format
    # 保持已有行距设置
    if pf.line_spacing_rule is None:
        pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    # 确保正文首行缩进（排除标题、居中段落、摘要关键词等）
    style_name = para.style.name if para.style else ''
    text = para.text.strip()

    # 跳过空段落
    if not text:
        continue

    # 跳过居中段落（标题、图题、表题、公式等）
    if pf.alignment == WD_ALIGN_PARAGRAPH.CENTER:
        continue

    # 跳过mermaid代码块
    if text.startswith('```') or text.startswith('【此处插入'):
        continue

    # 跳过参考文献
    if text.startswith('[') and ']' in text[:5]:
        continue

    # 跳过附录简短条目
    if text.startswith('（') and len(text) < 30:
        continue

# 2. 确保所有run的eastAsia字体设置正确
for para in doc.paragraphs:
    for run in para.runs:
        rpr = run._element.rPr
        if rpr is not None:
            rfonts = rpr.find(qn('w:rFonts'))
            if rfonts is not None:
                # 确保eastAsia设置
                ea = rfonts.get(qn('w:eastAsia'))
                if ea is None:
                    # 根据西文字体推断
                    ascii_font = rfonts.get(qn('w:ascii')) or '宋体'
                    if ascii_font in ('黑体',):
                        rfonts.set(qn('w:eastAsia'), '黑体')
                    else:
                        rfonts.set(qn('w:eastAsia'), '宋体')

# 3. 优化表格：确保三线表格式
for table in doc.tables:
    tbl = table._tbl
    tblPr = tbl.tblPr
    if tblPr is not None:
        # 移除旧边框
        old_borders = tblPr.find(qn('w:tblBorders'))
        if old_borders is not None:
            tblPr.remove(old_borders)

        # 添加三线表边框
        borders = parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '  <w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '  <w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            '  <w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '  <w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '  <w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '  <w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '</w:tblBorders>'
        )
        tblPr.append(borders)

    # 确保表头行底部有细线
    if len(table.rows) > 0:
        for cell in table.rows[0].cells:
            tcPr = cell._tc.get_or_add_tcPr()
            old_tc_borders = tcPr.find(qn('w:tcBorders'))
            if old_tc_borders is not None:
                tcPr.remove(old_tc_borders)
            tcBorders = parse_xml(
                f'<w:tcBorders {nsdecls("w")}>'
                '  <w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
                '</w:tcBorders>'
            )
            tcPr.append(tcBorders)

# 4. 添加页码（页脚居中）
for section in doc.sections:
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 添加页码字段
    run = p.add_run()
    fldChar1 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="begin"/>')
    run._element.append(fldChar1)

    run2 = p.add_run()
    instrText = parse_xml(f'<w:instrText {nsdecls("w")} xml:space="preserve"> PAGE </w:instrText>')
    run2._element.append(instrText)

    run3 = p.add_run()
    fldChar2 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="end"/>')
    run3._element.append(fldChar2)

# 保存
doc.save(path)
print(f'润色完成，已保存至: {path}')
print(f'文件大小: {os.path.getsize(path) / 1024:.1f} KB')

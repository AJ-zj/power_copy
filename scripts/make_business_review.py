"""生成业务验证评审包（Word）。

给业务人员批量读文案、按维度打分、得出"能不能用"的结论。
用现有 5 分制和 ≥4.0 通过线，但简化成每篇一个表。
"""
import sqlite3
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

ROOT = Path(r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05')
DB = ROOT / 'storage' / 'content.db'

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
# 取真实文案（排除 Mock），按主题去重，优先字数多的
rows = conn.execute('''
    SELECT a.article_id, a.topic, a.title, a.status, a.char_count, a.model_name,
           a.created_at, v.body
    FROM articles a JOIN article_versions v ON a.final_version_id = v.version_id
    WHERE a.mode != 'mock' AND a.char_count > 100
    ORDER BY a.created_at DESC
''').fetchall()

# 按主题去重：绿电交易取最新的，辅助服务、市场注册各取一篇，调频取一篇
seen = set()
articles = []
for r in rows:
    d = dict(r)
    t = d['title']
    if '绿电' in t: key = '绿电交易'
    elif '辅助服务' in t or '调频' in t: key = '辅助服务'
    elif '市场注册' in t or '进入电力市场前' in t: key = '市场注册'
    else: key = t[:10]
    if key in seen: continue
    seen.add(key)
    articles.append((key, d))
    if len(articles) >= 4: break
conn.close()

doc = Document()

# 中文字体
style = doc.styles['Normal']
style.font.name = 'Microsoft YaHei'
style.font.size = Pt(10.5)
from docx.oxml.ns import qn
style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

# 标题
h = doc.add_heading('AI 文案业务验证评审包', level=0)
p = doc.add_paragraph()
p.add_run('生成日期：2026-11-29　|　模型：gpt-6-luna / gpt-5.5 / deepseek-v4.1-flash')
p = doc.add_paragraph()
r = p.add_run('说明：以下是 AI 基于本地政策库生成的待审核草稿。请业务人员按维度打分，'
              '判断能否用于公众号发布和给数字人制作口播稿。')
r.font.color.rgb = RGBColor(0x80, 0x80, 0x80)

doc.add_paragraph()
doc.add_heading('填写说明', level=1)
for line in [
    '1. 评分标准：5=优秀，4=良好，3=及格（小改可用），2=需大改，1=不可用。',
    '2. 每篇文案读完后，在打分表中勾选对应分值。',
    '3. 加权总分 ≥ 4.0 且无否决项 → 判定"可用"；否则判定"不可用"或"需修改"。',
    '4. 否决项：政策名称写错、条款号/数字编造、无中生有的事实——命中任一即不可用。',
]:
    doc.add_paragraph(line)

doc.add_paragraph()
doc.add_heading('汇总打分表（先填这张）', level=1)
t = doc.add_table(rows=1, cols=5)
t.style = 'Light Grid Accent 1'
hdr = t.rows[0].cells
for i, x in enumerate(['#', '主题', '事实准确(30%)', '证据支持(30%)', '可读性(40%)']):
    hdr[i].text = x
for i, (key, d) in enumerate(articles, 1):
    c = t.add_row().cells
    c[0].text = str(i)
    c[1].text = key
    c[2].text = '☐5 ☐4 ☐3 ☐2 ☐1'
    c[3].text = '☐5 ☐4 ☐3 ☐2 ☐1'
    c[4].text = '☐5 ☐4 ☐3 ☐2 ☐1'
p = doc.add_paragraph()
p.add_run('总体结论：☐ 可正式使用　☐ 需修改后使用　☐ 不可用').bold = True

doc.add_page_break()

for i, (key, d) in enumerate(articles, 1):
    doc.add_heading(f'文案 {i}：{d["title"]}', level=1)
    p = doc.add_paragraph()
    p.add_run(f'主题类别：{key}　|　字数：{d["char_count"]}　|　模型：{d["model_name"]}').italic = True

    doc.add_heading('评分', level=2)
    t = doc.add_table(rows=1, cols=3)
    t.style = 'Light Grid Accent 1'
    for j, x in enumerate(['维度', '评分', '备注']):
        t.rows[0].cells[j].text = x
    for dim, note in [
        ('事实准确性 30%', '政策名称/条款号/数字/主体是否正确'),
        ('证据支持性 30%', '每条陈述是否有原文支撑，有无断章取义'),
        ('可读性 40%', '通俗、通顺、适合公众号读者'),
    ]:
        c = t.add_row().cells
        c[0].text = dim
        c[1].text = '☐5 ☐4 ☐3 ☐2 ☐1'
        c[2].text = note
    p = doc.add_paragraph()
    p.add_run('否决项检查：☐ 无　☐ 政策名称错误　☐ 条款/数字编造　☐ 无中生有').bold = True

    doc.add_heading('文案正文', level=2)
    for para in (d['body'] or '').split('\n'):
        if para.strip():
            doc.add_paragraph(para.strip())

    doc.add_paragraph()
    doc.add_heading('业务人员意见', level=2)
    doc.add_paragraph('需要修改的地方：')
    doc.add_paragraph('_' * 60)
    doc.add_paragraph('_' * 60)
    doc.add_paragraph('总体评价：')
    doc.add_paragraph('_' * 60)

    if i < len(articles):
        doc.add_page_break()

out = ROOT / 'docs' / 'review' / '业务验证评审包-2026-11-29.docx'
doc.save(out)
print('已生成:', out)
for key, d in articles:
    print(f'  {key}: {d["char_count"]}字 | {d["title"][:40]}')

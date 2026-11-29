"""把老板版开发计划生成为 Word 文档。"""
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

OUT = r"D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05\docs\plan\开发计划-老板版.docx"

doc = Document()

# ---- 全局中文字体 ----
style = doc.styles["Normal"]
style.font.name = "微软雅黑"
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

for hname, size in [("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11)]:
    hs = doc.styles[hname]
    hs.font.name = "微软雅黑"
    hs.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    hs.font.size = Pt(size)
    hs.font.color.rgb = RGBColor(0x00, 0x31, 0x8D)  # 深蓝


def add_table(headers, rows, widths=None):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Light Grid Accent 1"
    for col, h in enumerate(headers):
        cell = table.rows[0].cells[col]
        cell.text = h
        for run in cell.paragraphs[0].runs:
            run.font.bold = True
            run.font.size = Pt(10)
    for r_i, row in enumerate(rows, 1):
        for c_i, val in enumerate(row):
            cell = table.rows[r_i].cells[c_i]
            cell.text = str(val)
            for run in cell.paragraphs[0].runs:
                run.font.size = Pt(10)
    return table


def para(text, bold=False, size=None):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    if size:
        run.font.size = Pt(size)
    return p


# ================= 封面标题 =================
title = doc.add_heading("PowerCopy 文案系统 · 开发计划", level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

sub = doc.add_paragraph()
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = sub.add_run("两周冲刺（2026-11-28 ~ 12-12） · 总费用约 ¥200–250")
run.font.size = Pt(12)
run.font.color.rgb = RGBColor(0x51, 0x51, 0x51)

lead = doc.add_paragraph()
lead.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = lead.add_run("一句话：让系统每天自动看政府网站、把新政策写成给客户看的科普文案，人只做最后把关。")
run.bold = True
run.font.size = Pt(11)

doc.add_paragraph()

# ================= 一、现状 =================
doc.add_heading("一、现在已经做到哪了（钱已经花了，不用再花）", level=1)
add_table(
    ["功能", "状态"],
    [
        ["自动盯政府网站抓新政策", "✅ 能用，3 个官方源"],
        ["政策存库（含扫描件识别）", "✅ 已存 12 份、15 万字"],
        ["AI 写文案", "✅ 全流程跑通，实测一篇 4 次调用、约 4 块钱"],
        ["花钱记账（每天花了多少 API 费）", "✅ 每笔都有账"],
        ["质量把关", "✅ 每篇自动查引用真伪+违规宣传，AI 审完人再审"],
    ],
)

doc.add_paragraph()
p = doc.add_paragraph()
run = p.add_run("已经实测产出一篇：")
run.bold = True
p.add_run("《安徽电力调频辅助服务市场怎么参与？》——1339 字、11 条要点、每条都能追溯到政策原文。产自我们自动抓来的政策，不是编的。")

# ================= 二、四周计划 =================
doc.add_heading("二、接下来两周：做什么、多久、多少钱、效果", level=1)

doc.add_heading("第 1 步：把采集修顺", level=2)
para("时间：3 天（11-28 ~ 11-30）　费用：0 元（纯开发，不调付费接口）", bold=True)
para("做什么：修一个失效的政府网页地址；让系统每天早上 9 点自动抓新政策（现在还要人手动点）。")
para("做完的效果：新政策发布后第二天就自动进我们的库，不用任何人盯着。")

doc.add_heading("第 2 步：文案能批量出", level=2)
para("时间：5 天（12-01 ~ 12-05）　费用：约 ¥100（5 天 × 每天 10 篇 × 4 元/篇，含重跑）", bold=True)
para("做什么：现在一次只能写一篇，改成一次排 5 篇；把字数管住（现在会超，要人工删）；每天自动出一份\u201c昨天花了多少钱、写了几篇\u201d的报表。")
para("做完的效果：每天稳定出 5 篇文案，字数达标（600-800），每天一张费用日报。")

doc.add_heading("第 3 步：给数字人那边交稿", level=2)
para("时间：2 天（12-08 ~ 12-09）　费用：0 元（我们只出文件，数字人费用在她的预算里）", bold=True)
para("做什么：把写好的文案导出成口播稿（纯文本+预计朗读时长），给数字人环节直接用。")
para("做完的效果：同事拿到第一批稿子，直接进她的视频流程；她那边换什么工具都不影响我们。")

doc.add_heading("第 4 步：真实验收", level=2)
para("时间：3 天（12-10 ~ 12-12）　费用：约 ¥40（验收期间的生成费）", bold=True)
para("做什么：拿 10 篇给业务的人读，按打分表验收；有问题就修。")
para("做完的效果：拿到验收结论——这套东西能不能正式用。")

# ================= 三、总账 =================
doc.add_heading("三、总账", level=1)
add_table(
    ["项", "金额"],
    [
        ["两周总费用（全部）", "约 ¥200 ~ 250"],
        ["AI 写文案的 API 费", "¥160-225"],
        ["抓数据/存库/识别扫描件", "¥0（不调付费接口，本机跑）"],
        ["数字人", "¥0（同事预算，我们只出文案文件）"],
        ["AI 编程工具订阅费", "¥____（按实际订阅填）"],
    ],
)

doc.add_paragraph()
p = doc.add_paragraph()
run = p.add_run("单篇文案成本 ≈ 4 块钱。一天出 5 篇 = 20 块。")
run.bold = True
run.font.size = Pt(12)
run.font.color.rgb = RGBColor(0xC0, 0x50, 0x00)
p.add_run("费用不是这个项目的瓶颈，人看稿的时间才是。")

# ================= 四、每周产出 =================
doc.add_heading("四、每周能看到的产出", level=1)
add_table(
    ["时间", "你能看到什么"],
    [
        ["第 1 周末（12-05）", "打开一个文件夹，里面是这周自动生成的 25 篇文案 + 一张费用日报"],
        ["第 2 周三（12-09）", "同事的数字人环节开始用我们的稿子"],
        ["第 2 周末（12-12）", "10 篇业务验收打分表 + \u201c能不能正式用\u201d的结论"],
    ],
)

# ================= 五、做不到的 =================
doc.add_heading("五、说清楚做不到的", level=1)
items = [
    ("文案不能自动发布", "每篇必须人看过才能用，系统只把不该发的拦掉，不替人拍板"),
    ("扫描版 PDF 识别有错字", "OCR 认出来的字可能有错（比如括号样式），这部分内容已标记，引用时会提示"),
    ("字数控制还在改", "AI 写字数不稳定，两周内改善但可能偶尔超，超了人工删"),
]
for title_text, desc in items:
    p = doc.add_paragraph(style="List Bullet")
    run = p.add_run(title_text + "：")
    run.bold = True
    p.add_run(desc)

doc.save(OUT)
print("已生成:", OUT)

# ---- 验证 ----
check = Document(OUT)
headings = [p.text for p in check.paragraphs if p.style.name.startswith("Heading")]
print("标题结构:")
for h in headings:
    print("  ", h)
print("表格数:", len(check.tables))

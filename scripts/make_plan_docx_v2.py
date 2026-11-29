"""把 V2 计划生成为 Word 文档。"""
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

OUT = r"D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05\docs\plan\开发计划-老板版V2.docx"

doc = Document()
style = doc.styles["Normal"]
style.font.name = "微软雅黑"
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

for hname, size in [("Heading 1", 15), ("Heading 2", 12), ("Heading 3", 11)]:
    hs = doc.styles[hname]
    hs.font.name = "微软雅黑"
    hs.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    hs.font.size = Pt(size)
    hs.font.color.rgb = RGBColor(0x00, 0x31, 0x8D)


def add_table(headers, rows, highlight=None):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Light Grid Accent 1"
    for col, h in enumerate(headers):
        cell = table.rows[0].cells[col]
        cell.text = h
        for run in cell.paragraphs[0].runs:
            run.font.bold = True
            run.font.size = Pt(9.5)
    for r_i, row in enumerate(rows, 1):
        for c_i, val in enumerate(row):
            cell = table.rows[r_i].cells[c_i]
            cell.text = str(val)
            for run in cell.paragraphs[0].runs:
                run.font.size = Pt(9.5)
                if highlight and r_i in highlight:
                    run.font.color.rgb = RGBColor(0xC0, 0x50, 0x00)
                    run.font.bold = True
    return table


def para(text, bold=False, color=None, size=10.5):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if color:
        run.font.color.rgb = color
    return p


title = doc.add_heading("PowerCopy 文案系统 · 开发计划（V2）", level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
sub = doc.add_paragraph()
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = sub.add_run("两周冲刺（11-28 ~ 12-12） · 总费用约 ¥200–250 · 单篇文案约 ¥4")
run.font.size = Pt(11)
run.font.color.rgb = RGBColor(0x51, 0x51, 0x51)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run("本版补充：①政策抓取渠道清单（含待项总确认项）②每个环节用什么AI、调用几次")
run.font.size = Pt(10)
run.italic = True

doc.add_paragraph()

# ================= 一、渠道 =================
doc.add_heading("一、政策从哪里抓（渠道清单）", level=1)
para("已接入 3 个官方网站渠道，真实可用：", bold=True)
add_table(
    ["渠道", "官网域名", "抓什么", "状态"],
    [
        ["国家发改委", "zfxxgk.ndrc.gov.cn", "市场运行规则正文+政策列表", "⚠️ 列表页失效404，需换地址"],
        ["国家能源局", "zfxxgk.nea.gov.cn", "注册基本规则正文", "✅ 正常"],
        ["能源局华东监管局", "hdj.nea.gov.cn", "华东规范性文件+安徽动态", "✅ 正常，已入库10篇"],
    ],
)
doc.add_paragraph()
para("采集方式：程序定时访问官方网站公开页面，只读、不登录、不绕过限制；每个渠道需操作员书面确认后才启动采集。", size=10)

doc.add_heading("⚠️ 待项总确认（周一开会）", level=2)
questions = [
    "业务四省中江西、广东、山西的政策从哪个官网抓？（现在只有安徽，三省没源就写不了文案）",
    "除政府官网，要不要抓交易中心公告？（安徽/广东电力交易中心——实际价格、比例常发在那边）",
    "国家能源局综合司发的文件（如容量电价）要不要单独接入入口？",
    "华东列表页只到近期，历史存量政策是否有单独入口？",
    "抓取频率：列表每天、正文每周，够不够？",
    "5 篇扫描版 PDF 允许 OCR 识别入库吗？（有错字，会带机器识别标记）",
]
for i, q in enumerate(questions, 1):
    p = doc.add_paragraph(style="List Number")
    run = p.add_run(q)
    run.font.color.rgb = RGBColor(0xC0, 0x50, 0x00)
para("以上未确认前，系统不会去抓——宁可少抓不乱抓。", bold=True, size=10)

doc.add_heading("采集数据的处理（用什么处理）", level=2)
add_table(
    ["处理环节", "用什么", "是否AI"],
    [
        ["抓网页字节", "Python HTTP，限速2秒/次", "❌"],
        ["HTML解析正文", "BeautifulSoup（每站配一次规则）", "❌"],
        ["PDF文字提取", "pypdf（有文字层的）", "❌"],
        ["扫描件PDF识别", "RapidOCR（本机CPU，不联网不花钱）", "✅ 本地视觉模型"],
        ["内容去重/版本", "内容哈希SHA256比对", "❌"],
    ],
)
para("采集环节费用 0 元：全部本机运行，唯一用AI的OCR也是本地推理。", bold=True, size=10)

# ================= 二、AI 分工 =================
doc.add_heading("二、写文案用什么AI（模型分工）", level=1)
para("主模型：GLM-5.3（易拓AI平台）。单价：输入 $22.4/1M、输出 $78.4/1M tokens。", bold=True)
add_table(
    ["环节", "用什么", "调用次数/篇"],
    [
        ["1. 主题拆成检索问题", "GLM-5.3", "1"],
        ["2. 检索政策原文", "不用AI——本机索引（BGE向量，本地CPU）", "0"],
        ["3. 提取关键事实", "GLM-5.3", "1–2"],
        ["4. 核验引用真实性", "不用AI——哈希比对，模型骗不了", "0"],
        ["5. 写文案（主生成）", "GLM-5.3", "1"],
        ["6. 逐条核对文案是否有据", "GLM-5.3（可关）", "1"],
        ["7. 自动修订", "GLM-5.3（最多1次）", "0–1"],
        ["8. 违禁宣传词检测", "不用AI——程序规则匹配", "0"],
    ],
)
doc.add_paragraph()
para("为什么要留三个环节不用AI：", bold=True)
para("检索用本机索引（不花钱、结果精确可追溯）；核验用哈希比对（不会被模型骗）；违禁词用规则（不会漏检）。这三类占流程一半，是成本能压到 4 元/篇的原因。", size=10)

doc.add_heading("视频数量 ↔ AI 调用 ↔ 费用", level=2)
add_table(
    ["做几个视频", "文案篇数", "LLM调用", "费用"],
    [
        ["1 个", "1 篇", "4 次", "≈ ¥4"],
        ["5 个", "5 篇", "20 次", "≈ ¥20"],
        ["25 个/周", "25 篇", "100 次", "≈ ¥100"],
        ["50 个/两周", "50 篇", "200 次", "≈ ¥200"],
    ],
    highlight={1, 2, 3, 4},
)
para("公式：做 N 个视频 ≈ 4N 次 LLM 调用 ≈ ¥4N。实测单篇 4 次/15,957 tokens。", size=10)

# ================= 三、排期 =================
doc.add_heading("三、两周排期", level=1)
add_table(
    ["步骤", "时间", "费用", "做完的效果"],
    [
        ["1. 修采集+确认渠道\n（整理6个问题给项总）", "3 天\n11-28~30", "¥0", "新政策自动进库；渠道待确认项一目了然"],
        ["2. 文案批量生产\n（字数管住+费用日报）", "5 天\n12-01~05", "≈¥100", "日产5篇、600-800字达标、每天一张花了多少钱的报表"],
        ["3. 数字人交稿接口\n（口播稿+朗读时长）", "2 天\n12-08~09", "¥0", "同事直接拿到可用稿子；800字≈3.5分钟视频"],
        ["4. 业务验收\n（10篇打分+修问题）", "3 天\n12-10~12", "≈¥40", "拿到\u201c能不能正式用\u201d的结论"],
    ],
)

doc.add_heading("总账", level=2)
add_table(
    ["项", "金额"],
    [
        ["两周总费用", "约 ¥200–250"],
        ["单篇文案", "约 ¥4"],
        ["做 N 个视频的文案成本", "≈ ¥4 × N"],
        ["采集/OCR/索引", "¥0"],
        ["AI 编程订阅费", "¥____（按实际填）"],
    ],
    highlight={1, 2},
)

# ================= 四、产出 =================
doc.add_heading("四、每周能看到的产出", level=1)
add_table(
    ["时间", "产出"],
    [
        ["12-05", "本周自动生成的 25 篇文案文件夹 + 费用日报"],
        ["12-09", "数字人环节开始用我们的稿子"],
        ["12-12", "10 篇业务验收打分表 + \u201c能否正式用\u201d结论"],
    ],
)

# ================= 五、限制 =================
doc.add_heading("五、做不到的（如实说）", level=1)
for t, d2 in [
    ("文案不能自动发布", "必须人审核后才能用"),
    ("OCR 有错字", "扫描件内容带机器识别标记"),
    ("字数偶尔超", "两周内改善，超了人工删"),
    ("三省证据为零", "江西/广东/山西等项总确认源后才开工，确认前写不了这三个省"),
]:
    p = doc.add_paragraph(style="List Bullet")
    run = p.add_run(t + "：")
    run.bold = True
    p.add_run(d2)

doc.save(OUT)
print("已生成:", OUT)

check = Document(OUT)
print("标题结构:")
for h in [p.text for p in check.paragraphs if p.style.name.startswith("Heading")]:
    print("  ", h)
print("表格数:", len(check.tables))

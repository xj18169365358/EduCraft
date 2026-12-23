from functools import lru_cache
from html import escape
from io import BytesIO
from os import environ
from pathlib import Path

from .net import https_link
from .planning import SECTION_LABELS
from .teaching_export import STATUS_LABELS


VALIDITY_LABELS = {"current": "现行", "revised": "已修订", "repealed": "已废止", "expired": "已失效", "pending": "效力待核验"}
TRUST_LABELS = {"accepted": "恢复可引用", "pending": "待复核", "unavailable": "来源失效", "superseded": "版本过期", "disputed": "存在争议"}


def goal_sources(view: dict, check: dict):
    for index in check["references"]:
        reference = view["evidence"]["references"][index]
        passage = reference["passage"]
        section = passage["section"].split("／")[-1] if passage["pdf_page"] else passage["section"]
        label = f"{reference['document']['title']} · {section}"
        if passage["pdf_page"]:
            label += f" · PDF 第 {passage['pdf_page']} 页"
        if passage["print_page"]:
            label += f" · 印刷页 {passage['print_page']}"
        status = plan_reference_status(reference)
        if check["warnings"] and reference["status"] == "verified":
            status = "原文已核验，目标关联待复核"
        yield label, passage["original_url"], status


def export_blocks(view: dict):
    data = view["data"]
    yield "title", data["title"], None
    yield "meta", f"{view['subject']}，{data['grade']}，{data['duration']} 分钟，保存版本 {view['version']}", None
    yield "meta", f"{view['scope']}。{data['lesson_type'] or '课型待填写'}。", None
    system = {"six-three": "六三学制", "five-four": "五四学制", "other": "其他学制"}.get(data["school_system"], "实际班级学制待核对")
    district = {"national": "全国", "beijing": "北京市", "other": data["region_name"]}[data["region"]]
    yield "meta", f"{district} · {system}", None
    yield "heading", "教材与班级条件", None
    textbook = "，".join(value for value in (data["textbook"], data["volume"], data["unit"]) if value)
    if textbook:
        status = "教师已核对版次" if data["textbook_confirmed"] else "教师提供，版次待核对"
        yield "body", f"教材记录（{status}） {textbook}", None
    else:
        yield "body", "缺项：教材版本、册次和单元待核对。", None
    if book := view["evidence"].get("textbook"):
        yield "link", f"教材目录　{book['title']} · {book['edition']}", book["url"]
    if original := view["evidence"].get("material_original"):
        yield "meta", f"教师私有节选来源　{original['name']}", None
    if data["audience"]:
        yield "body", f"授课对象 {data['audience']}", None
    for key, label in (("prior_knowledge", "已有知识"), ("learning_experience", "学习经验"), ("observed_difficulties", "观察到的困难")):
        if data[key]:
            yield "body", f"{label}（教师记录） {data[key]}", None
    if not any(data[key] for key in ("prior_knowledge", "learning_experience", "observed_difficulties")):
        yield "body", "缺项：暂无教师提供的实际班级学情。", None

    for key, label in SECTION_LABELS.items():
        yield "heading", label, None
        yield "body", data[key] or "待教师补充。", None
        if data["suggestion_origins"].get(key) == "ai":
            yield "meta", "本段包含 AI 辅助草稿，请教师复核。", None
    yield "heading", "教学过程", None
    if data["pathway"] in view["paths"]:
        yield "body", view["paths"][data["pathway"]], None
    if data["activity_origin"] == "ai":
        yield "meta", "教学过程含 AI 辅助设计，需教师核对并复核原文关联。", None
    if data["generated_path_note"]:
        yield "body", data["generated_path_note"], None
    for step in data["activities"]:
        yield "subheading", f"{step['name'] or '待补充的活动'}（{step['minutes']} 分钟）", None
        for field, label in (("teacher", "教师活动"), ("learner", "学生活动"), ("outcome", "预期产出"), ("risk", "实施调整")):
            if step[field]:
                yield "body", f"{label}　{step[field]}", None
    if data["alignments"]:
        yield "heading", "目标与评价对应", None
        yield "meta", "任务与判据为教学设计建议，需结合教材与学情复核。", None
        for i, (row, check) in enumerate(zip(data["alignments"], view["evidence"]["goal_checks"], strict=True)):
            yield "subheading", row["goal"] or "学习目标待填写", None
            yield "goal-line", "课堂环节　" + (row["activity"] or "待选择"), None
            yield "goal-line", "评价任务　" + (row["task"] or "待填写"), None
            yield "goal-line" if check["references"] else "body", "达成判据　" + (row["criterion"] or "待填写"), None
            for label, url, status in goal_sources(view, check):
                yield "goal-link", f"目标依据　{label} · {status}", url
            if review := view["evidence"].get("goal_reviews", {}).get(str(i)):
                yield "meta", f"目标关联复核记录　版本 {review['version']} · {review['at']}", None
            for warning in check["warnings"]:
                yield "meta", f"待复核　{warning}", None
    else:
        yield "meta", "缺项：未建立逐项目标与活动、评价的对应关系。", None

    yield "heading", "教学依据及缺项", None
    if version := view["evidence"]["chain_version"]:
        yield "meta", f"关联《夏日绝句》教学依据链版本 {version}。", None
    for layer in view["evidence"]["layers"]:
        if layer["status"] == "缺少可用依据":
            yield "meta", f"{layer['label']} · {layer['action']}", None
    for gap in view["evidence"]["gaps"]:
        yield "body", gap, None
    by_passage = {}
    for entry in view["evidence"]["references"]:
        by_passage.setdefault((entry["document"]["id"], entry["passage"]["id"]), []).append(entry)
    for references in by_passage.values():
        entry = references[0]
        quote, source = entry["passage"], entry["document"]
        position = f"{quote['section']}，PDF 第 {quote['pdf_page']} 页" if quote["pdf_page"] else quote["section"]
        if quote["print_page"]:
            position += f"，印刷页 {quote['print_page']}"
        yield "subheading", "、".join(dict.fromkeys(item["use"] for item in references)), None
        yield "link", f"{source['title']}，{position}", quote["original_url"]
        yield "excerpt", quote["body"], None
        if attribution := excerpt_attribution(source):
            credit, license_url = attribution
            yield "link", credit, license_url
        if state := entry.get("policy_classification"):
            yield "meta", f"政策状态：{VALIDITY_LABELS[state]}。", None
        if trust := entry.get("trust_classification"):
            yield "meta", f"资料可信度：{TRUST_LABELS[trust]}。{entry.get('trust_note', '')}", None
        if entry.get("access") == "unavailable":
            yield "meta", "最近一次联网检查未能取得原文。", None
        for item in references:
            yield "meta", f"{item['use']}：{plan_reference_status(item)}。{item['reason']}", None
    yield "review-title", "质量检查记录", None
    yield "meta", f"{data['title']} · 保存版本 {view['version']} · 以下为结构检查，课堂适切性由教师判断。", None
    for item in view["quality"]:
        yield "subheading", f"{item['dimension']}（{item['result']}）", None
        yield "body", f"{item['issue']} {item['reason']} {item['suggestion']}", None
    yield "heading", "匿名试用记录（选填）", None
    yield "meta", "仅记录班级整体表现。请勿填写个人姓名、联系方式或学生身份信息。未试教的项目请留空。", None
    yield "body", "试用角色 __________　阶段（备课 / 试讲 / 实际授课）__________　用时 ______ 分钟", None
    yield "body", "抽查的目标、依据页码与问题 __________________________________________________", None
    yield "body", "课堂产出和判断依据 __________________________________________________________", None
    yield "body", "与规则检查不同的判断、修改建议 ______________________________________________", None


def valid_link(url: str) -> bool:
    return https_link(url)


def plan_reference_status(reference: dict) -> str:
    if reference["status"] == "verified" and reference["document"]["kind"] != "curriculum":
        return "原文关联已核对"
    return STATUS_LABELS[reference["status"]]


def excerpt_attribution(source: dict) -> tuple[str, str] | None:
    profile = source.get("source_profile") or {}
    if license_name := profile.get("license_name"):
        credit = " · ".join((profile["author"], source["organization"], source["edition"], license_name))
        return credit, profile["license_url"]
    return None


def citation_detail(link: dict, status: str = "") -> str:
    credit = ""
    if attribution := excerpt_attribution(link["document"]):
        label, license_url = attribution
        credit_label = escape(label)
        if valid_link(license_url):
            credit_label = f'<a href="{escape(license_url, quote=True)}" rel="noreferrer">{credit_label}</a>'
        credit = f'<p class="note">{credit_label}</p>'
    trust = TRUST_LABELS.get(link.get("trust_classification"), "")
    validity = VALIDITY_LABELS.get(link.get("policy_classification"), "")
    access = "最近一次联网检查未能取得原文" if link.get("access") == "unavailable" else ""
    detail = " · ".join(part for part in (link["use"], status or plan_reference_status(link), validity,
                                         trust, link.get("trust_note"), access, link["reason"]) if part)
    return f'<blockquote>{escape(link["passage"]["body"])}</blockquote>{credit}<p>{escape(detail)}</p>'


def evidence_html(view: dict) -> str:
    title = escape(view["data"]["title"])
    sources = view["evidence"]["references"]
    sections = []
    layers = list(view["evidence"]["layers"])
    included = {index for layer in layers for index in layer["references"]}
    other = [index for index in range(len(sources)) if index not in included]
    if other:
        layers.append({"references": other, "label": "其他教学环节的原文", "note": "",
                       "status": "补充关联", "action": "请逐条核对用途与来源状态。"})
    for layer in layers:
        items = []
        for index in layer["references"]:
            link = sources[index]
            passage, source = link["passage"], link["document"]
            position = f" · PDF 第 {passage['pdf_page']} 页" if passage["pdf_page"] else ""
            if passage["print_page"]:
                position += f" · 印刷页 {passage['print_page']}"
            heading = escape(source["title"] + " · " + passage["section"] + position)
            url = passage["original_url"]
            origin = f'<a href="{escape(url, quote=True)}" rel="noreferrer">{heading}</a>' if valid_link(url) else heading
            items.append(f'<article><h3>{origin}</h3>{citation_detail(link)}</article>')
        sections.append(f'<section><h2>{escape(layer["label"])}</h2><p class="note">{escape(layer["status"])} · '
                        f'{escape(layer["action"])}</p><p>{escape(layer["note"])}</p>{"".join(items)}</section>')
    alignments = []
    for i, (row, check) in enumerate(zip(view["data"]["alignments"], view["evidence"]["goal_checks"], strict=True)):
        details = [f'<h3>{escape(row["goal"] or "目标待填写")}</h3>']
        for key, name in (("activity", "课堂环节"), ("task", "评价任务"), ("criterion", "达成判据")):
            details.append(f'<p>{name}　{escape(row[key] or "待填写")}</p>')
        for index, (label, url, status) in zip(check["references"], goal_sources(view, check), strict=True):
            link = f'<a href="{escape(url, quote=True)}" rel="noreferrer">{escape(label)}</a>' if valid_link(url) else escape(label)
            details.append(f'<p>目标依据　{link}</p>{citation_detail(sources[index], status)}')
        if review := view["evidence"].get("goal_reviews", {}).get(str(i)):
            details.append(f'<p class="note">目标关联复核记录　版本 {review["version"]} · {escape(review["at"])}</p>')
        details.extend(f'<p>待复核　{escape(message)}</p>' for message in check["warnings"])
        alignments.append("<li>" + "".join(details) + "</li>")
    remaining = "".join(f"<li>{escape(gap)}</li>" for gap in view["evidence"]["gaps"])
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>{title} · 教学依据链</title>
<style>
body {{ font: 1rem/1.65 system-ui, "Microsoft YaHei", sans-serif; color:#173330; max-width:48rem; padding:1.5rem; margin:auto; overflow-wrap:anywhere; }}
header {{ border-bottom:3px solid #327269; }} section {{ padding:0 0 .8rem; border-bottom:1px solid #d5e2dd; }}
a {{ color:#205f59; }} blockquote {{ margin:1rem 0; padding:.7rem 1rem; background:#eff6f3; }} .note {{ color:#455955; }}
</style></head><body><header><h1>{title}</h1><p>教学依据链 · 保存版本 {view['version']}</p></header>
<h2>目标与评价对应</h2><p class="note">任务与判据为教学设计建议，需结合教材与学情复核。</p>
<ol>{''.join(alignments) or '<li>待补充对应关系。</li>'}</ol>{''.join(sections)}
<h2>待复核事项</h2><ul>{remaining}</ul></body></html>"""


def docx_export(view: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.shared import Cm, Pt, RGBColor

    document = Document()
    document.core_properties.title = view["data"]["title"]
    document.core_properties.author = "EduCraft"
    page = document.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin, page.right_margin = Cm(2.2), Cm(2.2)
    page.top_margin, page.bottom_margin = Cm(2.0), Cm(2.0)
    base = document.styles["Normal"]
    base.paragraph_format.line_spacing = 1.18
    base.paragraph_format.space_after = Pt(5)
    for name, size in (("Title", 19), ("Heading 1", 15), ("Heading 2", 12), ("Normal", 11)):
        style = document.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string("162C24")
        fonts = style.element.get_or_add_rPr().rFonts
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attr}"), None)
        fonts.set(qn("w:eastAsia"), "微软雅黑")
        for border in style.element.xpath("./w:pPr/w:pBdr/w:bottom"):
            border.set(qn("w:val"), "nil")

    styles = {"title": "Title", "heading": "Heading 1", "subheading": "Heading 2", "review-title": "Heading 1"}
    for block, text, url in export_blocks(view):
        paragraph = document.add_paragraph(style=styles.get(block, "Normal"))
        if block == "review-title":
            paragraph.paragraph_format.page_break_before = True
        if block in {"link", "excerpt", "goal-line"}:
            paragraph.paragraph_format.keep_with_next = True
        if url and valid_link(url):
            link = OxmlElement("w:hyperlink")
            link.set(qn("r:id"), paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True))
            run = OxmlElement("w:r")
            properties = OxmlElement("w:rPr")
            style = OxmlElement("w:rStyle")
            style.set(qn("w:val"), "Hyperlink")
            properties.append(style)
            run.append(properties)
            value = OxmlElement("w:t")
            value.text = text
            run.append(value)
            link.append(run)
            paragraph._p.append(link)
        else:
            paragraph.add_run(text)
    footer = page.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


@lru_cache(maxsize=1)
def pdf_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont, TTFError

    windows = Path(environ.get("WINDIR", "C:/Windows")) / "Fonts"
    paths = [windows / "msyh.ttc", windows / "simsun.ttc"]
    if supplied := environ.get("EDUCRAFT_PDF_FONT"):
        paths.insert(0, Path(supplied))
    for path in paths:
        if path.is_file():
            try:
                metrics = TTFont("EduCraftCJK", str(path), subfontIndex=0)
                if ord("课") in metrics.face.charWidths:
                    pdfmetrics.registerFont(metrics)
                    return "EduCraftCJK"
            except TTFError:
                continue
    raise ValueError("未找到可用于 PDF 的中文 TrueType 字体。请安装中文字体，或先导出 Word。")


def pdf_export(view: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

    font = pdf_font()
    common = {"fontName": font, "wordWrap": "CJK", "textColor": colors.HexColor("#162c24")}
    body = ParagraphStyle("Body", **common, fontSize=10.5, leading=16, spaceAfter=4)
    styles = {
        "title": ParagraphStyle("Title", parent=body, fontSize=19, leading=26, spaceAfter=9, keepWithNext=True),
        "heading": ParagraphStyle("Heading", parent=body, fontSize=14, leading=20, spaceBefore=8, keepWithNext=True),
        "subheading": ParagraphStyle("Subheading", parent=body, fontSize=11.5, leading=17, spaceBefore=5, keepWithNext=True),
        "link": ParagraphStyle("Link", parent=body, keepWithNext=True),
        "goal-line": ParagraphStyle("GoalLine", parent=body, spaceAfter=2, keepWithNext=True),
        "goal-link": ParagraphStyle("GoalLink", parent=body, fontSize=9, leading=13),
        "excerpt": ParagraphStyle("Excerpt", parent=body, keepWithNext=True),
        "meta": ParagraphStyle("Meta", parent=body, textColor=colors.HexColor("#4b6157"), fontSize=9.5),
    }
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=19*mm, rightMargin=19*mm,
                            topMargin=15*mm, bottomMargin=16*mm, title=view["data"]["title"], author="EduCraft")
    contents = []
    for kind, text, url in export_blocks(view):
        if kind == "review-title":
            contents.append(PageBreak())
            kind = "heading"
        safe = escape(text).replace("\n", "<br/>")
        if url and valid_link(url):
            safe = f'<link href="{escape(url, quote=True)}" color="#205b47"><u>{safe}</u></link>'
        contents.append(Paragraph(safe, styles.get(kind, body)))

    def page_number(canvas, _document):
        canvas.setFont(font, 9)
        canvas.drawCentredString(A4[0] / 2, 10 * mm, str(canvas.getPageNumber()))

    doc.build(contents, onFirstPage=page_number, onLaterPages=page_number)
    return stream.getvalue()

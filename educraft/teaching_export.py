from datetime import datetime
from html import escape


STATUS_LABELS = {
    "verified": "课标关联已核对",
    "needs_review": "设计已修改，关联待复核",
    "changed": "官方原文有变化，待复核",
    "unavailable": "已保存的依据版本当前不可用",
}


def evidence_html(chain: dict) -> str:
    def content(value: str) -> str:
        return escape(value).replace("\n", "<br>")

    def reference(link: dict) -> str:
        passage, doc = link["passage"], link["document"]
        location = passage["section"]
        if passage["pdf_page"]:
            location += f' · PDF 第 {passage["pdf_page"]} 页'
        if passage["print_page"]:
            location += f' · 印刷页 {passage["print_page"]}'
        checked = f' · 摘录核验 {escape(passage["reviewed_at"][:10])}' if passage["reviewed_at"] else ""
        unavailable = " · 最近一次检查未能访问官网" if link["latest_check_unavailable"] else ""
        return f'''<section class="reference">
          <h3>{escape(doc["title"])}</h3>
          <p class="meta">{escape(doc["organization"])} · {escape(doc["edition"])}{checked}</p>
          <p>{escape(location)}</p>
          <blockquote>{content(passage["body"])}</blockquote>
          <p><b>关联说明</b> {content(link["reason"])}</p>
          <p class="meta">{STATUS_LABELS[link["status"]]}{unavailable}</p>
          <p><a href="{escape(passage["original_url"], quote=True)}" target="_blank" rel="noopener noreferrer">打开官方原文</a></p>
        </section>'''

    def node_html(key: str, node: dict) -> str:
        relations = "、".join(chain["nodes"][parent]["label"] for parent in node["depends_on"])
        related = f'<p class="meta">衔接 {escape(relations)}</p>' if relations else ""
        gaps = "".join(f"<li>{content(gap)}</li>" for gap in node["gaps"])
        return f'''<section class="node" id="{key}">
          <h2>{escape(node["label"])}</h2>{related}
          <p>{content(node["content"])}</p>
          <ul class="gaps" aria-label="缺项与待复核">{gaps}</ul>
          {"".join(reference(link) for link in node["links"])}
        </section>'''

    textbook = content(chain["textbook_note"]) or "未提供教材版本、单元和课文页码。"
    learner = content(chain["learner_note"]) or "未提供真实学情。"
    textbook_status = "教师记录（待核验）" if chain["textbook_note"] else "缺少依据"
    learner_status = "教师提供" if chain["learner_note"] else "缺少依据"
    saved = datetime.fromisoformat(chain["saved_at"]).astimezone().strftime("%Y-%m-%d %H:%M %z")
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(chain["title"])} · 教学依据链</title>
<style>
*{{box-sizing:border-box}} body{{margin:0 auto;max-width:940px;padding:32px 20px;color:#172b24;background:#f6f7f3;
font:16px/1.65 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif}} h1,h2,h3{{margin:0;line-height:1.35}}
h1{{font-size:clamp(28px,7vw,41px)}} h2{{font-size:22px}} h3{{font-size:16px}} p{{margin:.5em 0}}
a{{color:#205b47;text-underline-offset:3px}} .meta{{color:#4d6257;font-size:14px}} .node,.context{{background:#fff;
border:1px solid #dbe5de;border-radius:10px;padding:19px 23px;margin:17px 0}} .gaps{{padding:9px 29px;background:#fbf4e5;color:#6b4d19}}
.reference{{border-top:1px solid #dbe5de;margin:16px 0 0;padding-top:14px;overflow-wrap:anywhere}}
blockquote{{border-left:3px solid #9ebca9;margin:9px 0;padding-left:13px}} nav{{margin-top:10px}} nav a{{margin-right:15px}}
@media print{{body{{background:white;max-width:none;padding:0}}.reference{{break-inside:avoid}} a{{color:inherit}}}}
</style>
</head>
<body>
<header><h1>{escape(chain["title"])} · 教学依据链</h1><p>{escape(chain["scope"])}</p>
<p class="meta">保存版本 {chain["version"]} · {escape(saved)}</p>
<nav aria-label="依据链章节"><a href="#goal">教学目标</a><a href="#activity">教学活动</a><a href="#assessment">课堂评价</a></nav></header>
<main>
<section class="context"><h2>课例条件</h2><p><b>教材 · {textbook_status}</b> {textbook}</p>
<p><b>学情 · {learner_status}</b> {learner}</p></section>
{"".join(node_html(key, node) for key, node in chain["nodes"].items())}
</main>
</body>
</html>
'''

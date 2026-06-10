from __future__ import annotations

import html
from dataclasses import replace
from datetime import datetime

from literature_push import Paper, short_summary


def summarize_zh_placeholder(paper: Paper) -> str:
    """Temporary Chinese digest until a real translation/summarization backend is connected."""
    if not paper.abstract:
        return "PubMed 未提供摘要，建议打开原文页面查看详情。"
    return (
        "中文摘要待自动翻译模块生成。当前版本保留英文摘要，并预留中文摘要区域；"
        "后续可接入 OpenAI、DeepL 或本地模型生成中文解读。"
    )


def paper_with_demo_chinese(paper: Paper, chinese_abstract: str) -> Paper:
    return replace(paper, abstract=paper.abstract, reasons=(*paper.reasons, f"中文摘要：{chinese_abstract}"))


def reason_without_chinese(reasons: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(reason for reason in reasons if not reason.startswith("中文摘要："))


def chinese_from_reasons(paper: Paper) -> str:
    for reason in paper.reasons:
        if reason.startswith("中文摘要："):
            return reason.removeprefix("中文摘要：")
    return summarize_zh_placeholder(paper)


def render_email_html(
    papers: list[Paper],
    config: dict,
    generated_at: datetime,
    unsubscribe_url: str | None = None,
) -> str:
    profile = config["profile"]
    search = config["search"]
    query = " ".join(search["pubmed_query"].split())
    paper_cards = "\n".join(render_paper_card(idx, paper) for idx, paper in enumerate(papers, start=1))
    unsubscribe = (
        f'<p class="footer-line"><a href="{html.escape(unsubscribe_url)}">退订本推送</a></p>'
        if unsubscribe_url
        else ""
    )

    if not paper_cards:
        paper_cards = """
        <section class="empty">
          <h2>本次没有发现新的匹配文献</h2>
          <p>系统已完成检索，但没有找到此前未推送过的新结果。</p>
        </section>
        """

    return f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>个性化文献推送</title>
    <style>
      body {{
        margin: 0;
        padding: 0;
        background: #eef3f0;
        color: #1d2522;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", Arial, sans-serif;
        line-height: 1.58;
      }}
      .outer {{
        width: 100%;
        padding: 24px 12px;
      }}
      .container {{
        max-width: 760px;
        margin: 0 auto;
      }}
      .header {{
        padding: 26px 28px;
        border-radius: 10px;
        background: #ffffff;
        border: 1px solid #dce5df;
      }}
      .eyebrow {{
        margin: 0 0 6px;
        color: #1f6f5b;
        font-size: 12px;
        font-weight: 800;
        letter-spacing: 0;
        text-transform: uppercase;
      }}
      h1 {{
        margin: 0;
        font-size: 28px;
        line-height: 1.2;
      }}
      .meta-grid {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 10px;
        margin-top: 18px;
      }}
      .meta-item {{
        padding: 10px 12px;
        border-radius: 8px;
        background: #f6faf8;
        border: 1px solid #dce5df;
      }}
      .meta-label {{
        display: block;
        color: #64726d;
        font-size: 12px;
        font-weight: 700;
      }}
      .meta-value {{
        display: block;
        margin-top: 2px;
        color: #1d2522;
        font-size: 14px;
        font-weight: 800;
      }}
      .query {{
        margin-top: 14px;
        padding: 12px;
        border-radius: 8px;
        background: #fbfcfb;
        border: 1px dashed #cfd9d3;
        color: #4e5f59;
        font-size: 12px;
        word-break: break-word;
      }}
      .paper {{
        margin-top: 16px;
        padding: 22px 24px;
        border-radius: 10px;
        background: #ffffff;
        border: 1px solid #dce5df;
      }}
      .rank {{
        display: inline-block;
        min-width: 30px;
        padding: 4px 8px;
        border-radius: 999px;
        background: #1f6f5b;
        color: #ffffff;
        font-size: 12px;
        font-weight: 800;
        text-align: center;
      }}
      .score {{
        display: inline-block;
        margin-left: 8px;
        padding: 4px 8px;
        border-radius: 999px;
        background: #edf8f3;
        color: #174e42;
        font-size: 12px;
        font-weight: 800;
      }}
      h2 {{
        margin: 12px 0 10px;
        font-size: 20px;
        line-height: 1.35;
      }}
      h2 a {{
        color: #14231f;
        text-decoration: underline;
        text-decoration-color: #1f6f5b;
      }}
      .paper-meta {{
        margin: 0 0 14px;
        color: #64726d;
        font-size: 13px;
      }}
      .section-title {{
        margin: 14px 0 6px;
        color: #174e42;
        font-size: 14px;
        font-weight: 900;
      }}
      .abstract {{
        margin: 0;
        color: #27332f;
        font-size: 14px;
      }}
      .tags {{
        margin-top: 14px;
      }}
      .tag {{
        display: inline-block;
        margin: 0 6px 6px 0;
        padding: 4px 8px;
        border-radius: 999px;
        background: #edf4f0;
        color: #174e42;
        font-size: 12px;
        font-weight: 700;
      }}
      .empty {{
        margin-top: 16px;
        padding: 24px;
        border-radius: 10px;
        background: #ffffff;
        border: 1px solid #dce5df;
      }}
      .footer {{
        padding: 18px 6px 0;
        color: #64726d;
        font-size: 12px;
        text-align: center;
      }}
      .footer a {{
        color: #1f6f5b;
      }}
      .footer-line {{
        margin: 4px 0;
      }}
      @media screen and (max-width: 620px) {{
        .outer {{
          padding: 12px 8px;
        }}
        .header,
        .paper,
        .empty {{
          padding: 18px 16px;
          border-radius: 8px;
        }}
        h1 {{
          font-size: 23px;
        }}
        h2 {{
          font-size: 18px;
        }}
        .meta-grid {{
          grid-template-columns: 1fr;
        }}
        .query {{
          font-size: 11px;
        }}
      }}
    </style>
  </head>
  <body>
    <div class="outer">
      <main class="container">
        <header class="header">
          <p class="eyebrow">Open Literature Push</p>
          <h1>{html.escape(profile["stage"])} 个性化文献推送</h1>
          <div class="meta-grid">
            <div class="meta-item">
              <span class="meta-label">生成时间</span>
              <span class="meta-value">{html.escape(generated_at.astimezone().strftime("%Y-%m-%d %H:%M"))}</span>
            </div>
            <div class="meta-item">
              <span class="meta-label">检索范围</span>
              <span class="meta-value">最近 {html.escape(str(search["days_back"]))} 天 PubMed</span>
            </div>
            <div class="meta-item">
              <span class="meta-label">本次推送</span>
              <span class="meta-value">{len(papers)} 篇</span>
            </div>
            <div class="meta-item">
              <span class="meta-label">排序方式</span>
              <span class="meta-value">关键词命中 + 期刊偏好 + 去重</span>
            </div>
          </div>
          <div class="query">
            <strong>检索方式：</strong>{html.escape(query)}
          </div>
        </header>
        {paper_cards}
        <footer class="footer">
          <p class="footer-line">本邮件由 Open Literature Push 自动生成。</p>
          {unsubscribe}
        </footer>
      </main>
    </div>
  </body>
</html>"""


def render_paper_card(idx: int, paper: Paper) -> str:
    english = short_summary(paper.abstract, max_chars=900)
    chinese = chinese_from_reasons(paper)
    reasons = reason_without_chinese(paper.reasons)
    tags = "".join(f'<span class="tag">{html.escape(reason)}</span>' for reason in reasons)
    doi = f" DOI: {html.escape(paper.doi)}." if paper.doi else ""
    return f"""
        <article class="paper">
          <span class="rank">#{idx}</span>
          <span class="score">Score {html.escape(str(paper.score))}</span>
          <h2><a href="{html.escape(paper.url)}">{html.escape(paper.title)}</a></h2>
          <p class="paper-meta">
            <strong>作者：</strong>{html.escape(paper.authors)}<br>
            <strong>期刊：</strong>{html.escape(paper.journal)}<br>
            <strong>发表日期：</strong>{html.escape(paper.pub_date)}<br>
            <strong>PMID：</strong>{html.escape(paper.pmid)}.{doi}
          </p>
          <p class="section-title">中文摘要</p>
          <p class="abstract">{html.escape(chinese)}</p>
          <p class="section-title">English Abstract</p>
          <p class="abstract">{html.escape(english)}</p>
          <div class="tags">{tags}</div>
        </article>
    """


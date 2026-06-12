from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from dataclasses import replace

from email_renderer import render_email_html
from literature_push import Paper


DEMO_CONFIG = {
    "profile": {"stage": "细胞生物学"},
    "search": {
        "days_back": 7,
        "pubmed_query": (
            "(细胞生物学[Title/Abstract] OR autophagy[Title/Abstract] "
            "OR lysosome[Title/Abstract] OR mitochondria[Title/Abstract]) "
            "AND (Journal Article[Publication Type] OR Review[Publication Type])"
        ),
    },
}


DEMO_PUSH_SUMMARY = (
    "本次推送集中在细胞器质量控制、炎症应激和组织修复相关细胞状态三个方向。"
    "\n优先阅读第 1 篇可快速了解溶酶体-线粒体互作在炎症刺激中的机制线索；"
    "第 2 篇适合关注单细胞技术如何解析组织修复过程中的动态状态。"
)


def demo_papers() -> list[Paper]:
    papers = [
        Paper(
            pmid="00000001",
            title="Lysosomal control of mitochondrial quality in inflammatory stress responses",
            journal="Nature Cell Biology",
            pub_date="2026 Jun 8",
            authors="Zhang L, Wang Y, Chen X, et al.",
            doi="10.0000/demo.2026.001",
            url="https://pubmed.ncbi.nlm.nih.gov/00000001/",
            score=24,
            reasons=("+5 lysosome", "+5 mitochondria", "+5 inflammation", "+2 Nature Cell Biology"),
            abstract=(
                "Lysosomes and mitochondria coordinate cellular stress responses through reciprocal "
                "metabolic and signaling interactions. This study identifies a lysosome-dependent "
                "quality-control mechanism that limits mitochondrial damage during inflammatory "
                "stimulation and preserves cellular homeostasis."
            ),
        ),
        Paper(
            pmid="00000002",
            title="Single-cell mapping reveals autophagy-linked cell states during tissue repair",
            journal="Cell Reports",
            pub_date="2026 Jun 5",
            authors="Li H, Sun J, Huang Q, et al.",
            doi="10.0000/demo.2026.002",
            url="https://pubmed.ncbi.nlm.nih.gov/00000002/",
            score=21,
            reasons=("+5 single-cell", "+5 autophagy", "+5 cell state", "+2 Cell Reports"),
            abstract=(
                "Single-cell transcriptomic profiling of injured tissue reveals dynamic cell states "
                "associated with autophagy activation. Perturbation experiments suggest that these "
                "states support tissue repair by balancing stress adaptation and inflammatory signaling."
            ),
        ),
    ]
    translations = [
        (
            "炎症应激反应中溶酶体对线粒体质量的调控",
            "溶酶体和线粒体通过相互的代谢与信号互作协调细胞应激反应。该研究识别出一种溶酶体依赖的质量控制机制，可在炎症刺激期间限制线粒体损伤并维持细胞稳态。",
        ),
        (
            "单细胞图谱揭示组织修复过程中的自噬相关细胞状态",
            "受损组织的单细胞转录组分析揭示了与自噬激活相关的动态细胞状态。扰动实验提示，这些状态可能通过平衡应激适应和炎症信号来支持组织修复。",
        ),
    ]
    return [
        replace(paper, translated_title=title, translated_abstract=abstract)
        for paper, (title, abstract) in zip(papers, translations)
    ]


def main() -> int:
    output = Path("reports/email_demo.html")
    output.parent.mkdir(parents=True, exist_ok=True)
    html = render_email_html(
        demo_papers(),
        DEMO_CONFIG,
        datetime.now(timezone.utc),
        "http://127.0.0.1:5000/unsubscribe/demo-token",
        DEMO_PUSH_SUMMARY,
    )
    output.write_text(html, encoding="utf-8")
    print(f"Demo written: {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from email_renderer import paper_with_demo_chinese, render_email_html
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
    chinese = [
        "该研究揭示溶酶体与线粒体在炎症应激中的协同调控关系，提出溶酶体依赖的线粒体质量控制可能是维持细胞稳态的重要机制。",
        "该研究利用单细胞转录组技术描绘组织修复过程中的细胞状态变化，提示自噬相关状态可能通过调节应激适应和炎症信号促进修复。",
    ]
    return [paper_with_demo_chinese(paper, zh) for paper, zh in zip(papers, chinese)]


def main() -> int:
    output = Path("reports/email_demo.html")
    output.parent.mkdir(parents=True, exist_ok=True)
    html = render_email_html(
        demo_papers(),
        DEMO_CONFIG,
        datetime.now(timezone.utc),
        "http://127.0.0.1:5000/unsubscribe/demo-token",
    )
    output.write_text(html, encoding="utf-8")
    print(f"Demo written: {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


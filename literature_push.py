from __future__ import annotations

import argparse
import html
import os
import smtplib
import sqlite3
import sys
import textwrap
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Iterable

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore


NCBI_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
UTC = timezone.utc


@dataclass(frozen=True)
class Paper:
    pmid: str
    title: str
    journal: str
    pub_date: str
    abstract: str
    authors: str
    doi: str
    url: str
    score: int = 0
    reasons: tuple[str, ...] = ()
    translated_title: str = ""
    translated_abstract: str = ""


def load_config(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(
            f"Config not found: {path}. Copy config.example.toml to config.toml first."
        )
    with path.open("rb") as f:
        return tomllib.load(f)


def http_get(url: str, params: dict[str, str | int], retries: int = 3) -> bytes:
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                full_url,
                headers={"User-Agent": "personal-literature-push/0.1"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {full_url}: {last_error}")


def search_pubmed(query: str, days_back: int, max_results: int) -> list[str]:
    params = {
        "db": "pubmed",
        "term": query,
        "retmax": max_results,
        "retmode": "xml",
        "sort": "pub date",
        "datetype": "pdat",
        "reldate": days_back,
    }
    data = http_get(f"{NCBI_BASE}/esearch.fcgi", params)
    root = ET.fromstring(data)
    return [node.text for node in root.findall(".//Id") if node.text]


def fetch_pubmed_details(pmids: list[str]) -> list[Paper]:
    if not pmids:
        return []
    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "xml",
    }
    data = http_get(f"{NCBI_BASE}/efetch.fcgi", params)
    root = ET.fromstring(data)
    return [parse_pubmed_article(article) for article in root.findall(".//PubmedArticle")]


def text_of(node: ET.Element | None, default: str = "") -> str:
    if node is None:
        return default
    return " ".join("".join(node.itertext()).split())


def parse_pubmed_article(article: ET.Element) -> Paper:
    pmid = text_of(article.find(".//MedlineCitation/PMID"))
    title = text_of(article.find(".//ArticleTitle"), "Untitled")
    journal = text_of(article.find(".//Journal/Title"), "Unknown journal")
    abstract_parts = [text_of(n) for n in article.findall(".//Abstract/AbstractText")]
    abstract = "\n".join(part for part in abstract_parts if part)

    year = text_of(article.find(".//PubDate/Year"))
    month = text_of(article.find(".//PubDate/Month"))
    day = text_of(article.find(".//PubDate/Day"))
    medline_date = text_of(article.find(".//PubDate/MedlineDate"))
    pub_date = " ".join(part for part in [year, month, day] if part) or medline_date or "Unknown date"

    author_names: list[str] = []
    for author in article.findall(".//AuthorList/Author")[:6]:
        last = text_of(author.find("LastName"))
        initials = text_of(author.find("Initials"))
        collective = text_of(author.find("CollectiveName"))
        name = collective or " ".join(part for part in [last, initials] if part)
        if name:
            author_names.append(name)
    if len(article.findall(".//AuthorList/Author")) > 6:
        author_names.append("et al.")
    authors = ", ".join(author_names) or "Unknown authors"

    doi = ""
    for article_id in article.findall(".//ArticleIdList/ArticleId"):
        if article_id.attrib.get("IdType") == "doi":
            doi = text_of(article_id)
            break
    url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""
    return Paper(pmid, title, journal, pub_date, abstract, authors, doi, url)


def score_paper(paper: Paper, ranking: dict) -> Paper:
    haystack = f"{paper.title}\n{paper.abstract}\n{paper.journal}".lower()
    score = 0
    reasons: list[str] = []

    for term in ranking.get("must_have", []):
        if term.lower() in haystack:
            score += 5
            reasons.append(f"+5 {term}")
    for term in ranking.get("nice_to_have", []):
        if term.lower() in haystack:
            score += 2
            reasons.append(f"+2 {term}")
    for term in ranking.get("avoid", []):
        if term.lower() in haystack:
            score -= 6
            reasons.append(f"-6 {term}")

    if paper.abstract:
        score += 1
    if paper.doi:
        score += 1
    return Paper(**{**paper.__dict__, "score": score, "reasons": tuple(reasons)})


def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_papers (
            pmid TEXT PRIMARY KEY,
            first_seen_utc TEXT NOT NULL,
            title TEXT NOT NULL
        )
        """
    )
    return conn


def filter_unseen(conn: sqlite3.Connection, papers: Iterable[Paper]) -> list[Paper]:
    unseen: list[Paper] = []
    for paper in papers:
        exists = conn.execute(
            "SELECT 1 FROM seen_papers WHERE pmid = ?",
            (paper.pmid,),
        ).fetchone()
        if exists is None:
            unseen.append(paper)
    return unseen


def mark_seen(conn: sqlite3.Connection, papers: Iterable[Paper]) -> None:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    conn.executemany(
        "INSERT OR IGNORE INTO seen_papers (pmid, first_seen_utc, title) VALUES (?, ?, ?)",
        [(paper.pmid, now, paper.title) for paper in papers],
    )
    conn.commit()


def short_summary(abstract: str, max_chars: int = 360) -> str:
    if not abstract:
        return "PubMed did not provide an abstract."
    clean = " ".join(abstract.split())
    return textwrap.shorten(clean, width=max_chars, placeholder="...")


def render_markdown(
    papers: list[Paper],
    config: dict,
    generated_at: datetime,
    push_summary: str = "",
) -> str:
    profile = config["profile"]
    search = config["search"]
    lines = [
        f"# {profile['stage']}个性化文献推送",
        "",
        f"- 生成时间：{generated_at.astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}",
        f"- 检索范围：最近 {search['days_back']} 天 PubMed",
        f"- 检索式：`{' '.join(search['pubmed_query'].split())}`",
        f"- 课题组网页：{profile['lab_website']}",
        "",
    ]
    if not papers:
        lines.extend(["本次没有发现新的匹配文献。", ""])
        return "\n".join(lines)

    if push_summary:
        lines.extend(["## AI 推送小结", "", push_summary, ""])

    for idx, paper in enumerate(papers, start=1):
        doi_line = f" DOI: {paper.doi}." if paper.doi else ""
        reasons = ", ".join(paper.reasons) if paper.reasons else "baseline match"
        translated_title = paper.translated_title.strip()
        translated_abstract = paper.translated_abstract.strip()
        lines.extend(
            [
                f"## {idx}. {paper.title}",
                "",
                *([f"**译题：** {translated_title}", ""] if translated_title else []),
                f"- 期刊/日期：{paper.journal}, {paper.pub_date}",
                f"- 作者：{paper.authors}",
                f"- PMID：[{paper.pmid}]({paper.url}).{doi_line}",
                f"- 个性化分数：{paper.score} ({reasons})",
                *([f"- 摘要译文：{short_summary(translated_abstract, max_chars=520)}"] if translated_abstract else []),
                f"- 摘要速览：{short_summary(paper.abstract)}",
                "",
            ]
        )
    return "\n".join(lines)


def markdown_to_html(markdown: str) -> str:
    body: list[str] = []
    for line in markdown.splitlines():
        escaped = html.escape(line)
        if line.startswith("# "):
            body.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("- "):
            body.append(f"<li>{html.escape(line[2:])}</li>")
        elif not line.strip():
            body.append("<br>")
        else:
            body.append(f"<p>{escaped}</p>")
    return "<html><body>" + "\n".join(body) + "</body></html>"


def send_email(markdown: str, config: dict) -> None:
    email_cfg = config["email"]
    password = os.environ.get(email_cfg["password_env"])
    if not password:
        raise RuntimeError(
            f"Email is enabled, but env var {email_cfg['password_env']} is not set."
        )

    today = datetime.now().strftime("%Y-%m-%d")
    msg = EmailMessage()
    msg["Subject"] = f"{email_cfg['subject_prefix']} {today}"
    msg["From"] = email_cfg["from_addr"]
    msg["To"] = ", ".join(email_cfg["to_addrs"])
    msg.set_content(markdown)
    msg.add_alternative(markdown_to_html(markdown), subtype="html")

    with smtplib.SMTP(email_cfg["smtp_host"], int(email_cfg["smtp_port"])) as smtp:
        smtp.starttls()
        smtp.login(email_cfg["username"], password)
        smtp.send_message(msg)


def run(config_path: Path, dry_run: bool = False) -> Path:
    config = load_config(config_path)
    report_cfg = config["report"]
    db_path = Path(report_cfg["database_path"])
    output_dir = Path(report_cfg["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)

    pmids = search_pubmed(
        config["search"]["pubmed_query"],
        int(config["search"]["days_back"]),
        int(config["search"]["max_results"]),
    )
    papers = fetch_pubmed_details(pmids)
    ranked = sorted(
        (score_paper(paper, config["ranking"]) for paper in papers),
        key=lambda p: (p.score, p.pub_date, p.pmid),
        reverse=True,
    )

    conn = init_db(db_path)
    selected = filter_unseen(conn, ranked)[: int(report_cfg["top_n"])]
    generated_at = datetime.now(UTC)
    markdown = render_markdown(selected, config, generated_at)
    report_path = output_dir / f"literature_push_{generated_at.astimezone().strftime('%Y%m%d_%H%M%S')}.md"
    report_path.write_text(markdown, encoding="utf-8")

    if not dry_run:
        mark_seen(conn, selected)
        if config["email"].get("enabled", False):
            send_email(markdown, config)
    return report_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Personalized scheduled literature push.")
    parser.add_argument("--config", default="config.toml", help="Path to TOML config.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate a report without marking papers as seen or sending email.",
    )
    args = parser.parse_args()

    try:
        report_path = run(Path(args.config), dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Report written: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

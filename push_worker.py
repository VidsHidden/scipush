from __future__ import annotations

import argparse
import os
import smtplib
import sys
from datetime import datetime, timezone
from email.message import EmailMessage

from email_renderer import render_email_html
from literature_push import (
    fetch_pubmed_details,
    render_markdown,
    score_paper,
    search_pubmed,
)
from subscription_store import list_active_subscriptions, mark_seen, unseen_pmids


UTC = timezone.utc


def dotenv_value(key: str) -> str:
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(env_path):
        return ""
    with open(env_path, encoding="utf-8") as env_file:
        for line in env_file:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            name = name.strip().lstrip("\ufeff")
            if name == key:
                return value.strip().strip('"').strip("'")
    return ""


def env_value(key: str) -> str:
    value = os.environ.get(key, "")
    if value:
        return value
    value = dotenv_value(key)
    if value or sys.platform != "win32":
        return value
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env_key:
            registry_value, _ = winreg.QueryValueEx(env_key, key)
            return str(registry_value)
    except OSError:
        return ""


def smtp_config() -> dict[str, str | int]:
    required = {
        "SMTP_HOST": env_value("SMTP_HOST"),
        "SMTP_USERNAME": env_value("SMTP_USERNAME"),
        "SMTP_PASSWORD": env_value("SMTP_PASSWORD"),
        "SMTP_FROM": env_value("SMTP_FROM"),
    }
    missing = [key for key, value in required.items() if not value]
    if missing:
        raise RuntimeError(f"Missing SMTP environment variables: {', '.join(missing)}")
    return {
        **required,
        "SMTP_PORT": int(env_value("SMTP_PORT") or "587"),
        "SMTP_USE_SSL": env_value("SMTP_USE_SSL").lower() in {"1", "true", "yes"},
        "PUBLIC_BASE_URL": env_value("PUBLIC_BASE_URL") or "http://127.0.0.1:5000",
    }


def send_push_email(to_addr: str, subject: str, markdown: str, html_body: str) -> None:
    cfg = smtp_config()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = str(cfg["SMTP_FROM"])
    msg["To"] = to_addr
    msg.set_content(markdown)
    msg.add_alternative(html_body, subtype="html")

    smtp_cls = smtplib.SMTP_SSL if cfg["SMTP_USE_SSL"] else smtplib.SMTP
    with smtp_cls(str(cfg["SMTP_HOST"]), int(cfg["SMTP_PORT"])) as smtp:
        if not cfg["SMTP_USE_SSL"]:
            smtp.starttls()
        smtp.login(str(cfg["SMTP_USERNAME"]), str(cfg["SMTP_PASSWORD"]))
        smtp.send_message(msg)


def push_once(dry_run: bool = False) -> int:
    sent = 0
    for subscription in list_active_subscriptions():
        config = subscription.config
        pmids = search_pubmed(
            config["search"]["pubmed_query"],
            int(config["search"]["days_back"]),
            int(config["search"]["max_results"]),
        )
        new_pmids = unseen_pmids(subscription.id, pmids)
        if not new_pmids:
            continue

        papers = fetch_pubmed_details(new_pmids)
        ranked = sorted(
            (score_paper(paper, config["ranking"]) for paper in papers),
            key=lambda p: (p.score, p.pub_date, p.pmid),
            reverse=True,
        )[: int(config["report"]["top_n"])]
        if not ranked:
            continue

        markdown = render_markdown(ranked, config, datetime.now(UTC))
        base_url = (env_value("PUBLIC_BASE_URL") or "http://127.0.0.1:5000").rstrip("/")
        unsubscribe_url = f"{base_url}/unsubscribe/{subscription.token}"
        markdown += f"\n\n---\n退订：{unsubscribe_url}\n"
        html_body = render_email_html(ranked, config, datetime.now(UTC), unsubscribe_url)
        subject = f"[文献推送] {config['profile']['stage']} {datetime.now().strftime('%Y-%m-%d')}"

        if dry_run:
            print(f"DRY RUN: would send {len(ranked)} papers to {subscription.email}")
        else:
            send_push_email(subscription.email, subject, markdown, html_body)
            mark_seen(subscription.id, [paper.pmid for paper in ranked])
            sent += 1
    return sent


def main() -> int:
    parser = argparse.ArgumentParser(description="Run scheduled literature pushes.")
    parser.add_argument("--dry-run", action="store_true", help="Do not send email or mark papers seen.")
    args = parser.parse_args()
    sent = push_once(dry_run=args.dry_run)
    print(f"Push jobs completed. Emails sent: {sent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

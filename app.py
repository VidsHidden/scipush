from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime, timezone

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from demo_email import DEMO_CONFIG, DEMO_PUSH_SUMMARY, demo_papers
from email_renderer import render_email_html
from literature_push import fetch_pubmed_details, render_markdown, score_paper, search_pubmed
from push_worker import push_once, push_subscription
from subscription_store import (
    create_user,
    deactivate_user_subscription,
    get_user_subscription,
    get_user_by_email,
    get_user_by_id,
    list_user_subscriptions,
    save_subscription,
    update_user_subscription,
    unsubscribe as deactivate_subscription,
)


DEFAULT_CONFIG = {
    "profile": {
        "name": "Cell Biology Student",
        "stage": "细胞生物学",
        "lab_website": "https://www.ismsz.cn/Web/KXYJKYTDPage?Id=20&PageId=14124",
        "timezone": "Asia/Shanghai",
    },
    "search": {
        "days_back": 7,
        "max_results": 40,
        "language": "english",
        "pubmed_query": (
            "(cell biology[Title/Abstract] OR autophagy[Title/Abstract] "
            "OR lysosome[Title/Abstract] OR mitochondria[Title/Abstract] "
            "OR immune cell[Title/Abstract] OR inflammation[Title/Abstract] "
            "OR single-cell[Title/Abstract] OR spatial transcriptomics[Title/Abstract]) "
            "AND (mechanism[Title/Abstract] OR signaling[Title/Abstract] "
            "OR disease[Title/Abstract] OR therapy[Title/Abstract])"
        ),
    },
    "ranking": {
        "must_have": [
            "cell biology",
            "mechanism",
            "signaling",
            "immune",
            "inflammation",
            "single-cell",
            "spatial transcriptomics",
        ],
        "nice_to_have": [
            "autophagy",
            "lysosome",
            "mitochondria",
            "organelle",
            "cell death",
            "tumor microenvironment",
            "systems biology",
            "bioinformatics",
        ],
        "avoid": ["protocol only", "case report", "conference abstract"],
    },
    "report": {"top_n": 12, "output_dir": "reports", "database_path": "data/literature_push.sqlite3"},
    "language": {"target": "zh-CN", "bilingual": True},
    "ai": {"summary_enabled": False},
}


app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

FIELD_PRESETS = {
    "细胞生物学": {
        "细胞结构与细胞器": ["organelle", "lysosome", "mitochondria", "endoplasmic reticulum", "Golgi apparatus", "cytoskeleton", "membrane trafficking"],
        "细胞命运与应激": ["autophagy", "apoptosis", "cell death", "senescence", "DNA damage response", "oxidative stress", "unfolded protein response"],
        "信号转导与调控": ["cell signaling", "protein phosphorylation", "transcriptional regulation", "epigenetic regulation", "metabolism", "cell cycle"],
        "组学与成像": ["single-cell", "spatial transcriptomics", "live-cell imaging", "super-resolution microscopy", "CRISPR screen"],
    },
    "分子生物学": {
        "基因表达调控": ["transcription", "transcription factor", "enhancer", "promoter", "chromatin remodeling", "epigenetic regulation"],
        "RNA 生物学": ["RNA splicing", "RNA modification", "mRNA stability", "non-coding RNA", "microRNA", "RNA-binding protein"],
        "蛋白质与翻译": ["translation", "ribosome", "protein folding", "post-translational modification", "ubiquitination", "proteasome"],
        "分子技术": ["CRISPR", "proteomics", "CLIP-seq", "ChIP-seq", "ATAC-seq", "reporter assay"],
    },
    "遗传学与基因组学": {
        "遗传变异": ["genetic variant", "GWAS", "QTL", "rare variant", "copy number variation"],
        "功能基因组": ["functional genomics", "CRISPR screen", "single-cell genomics", "perturb-seq"],
        "表观遗传组": ["DNA methylation", "histone modification", "chromatin accessibility", "3D genome"],
    },
    "免疫学": {
        "免疫细胞": ["T cell", "B cell", "macrophage", "dendritic cell", "NK cell", "neutrophil"],
        "免疫过程": ["innate immunity", "adaptive immunity", "inflammation", "cytokine", "antigen presentation"],
        "疾病免疫": ["autoimmunity", "tumor immunity", "infection", "immunotherapy", "immune checkpoint"],
    },
    "发育生物学": {
        "发育过程": ["embryogenesis", "cell fate", "stem cell", "differentiation", "morphogenesis"],
        "模型系统": ["organoid", "zebrafish", "mouse model", "Drosophila", "C. elegans"],
        "时空调控": ["lineage tracing", "spatial transcriptomics", "single-cell", "patterning"],
    },
    "神经生物学": {
        "神经细胞": ["neuron", "astrocyte", "microglia", "oligodendrocyte", "synapse"],
        "神经功能": ["neural circuit", "synaptic plasticity", "neurotransmitter", "axon guidance"],
        "神经疾病": ["neurodegeneration", "Alzheimer disease", "Parkinson disease", "neuroinflammation"],
    },
    "微生物学": {
        "微生物机制": ["bacteria", "virus", "fungi", "pathogenesis", "host-pathogen interaction"],
        "群落与生态": ["microbiome", "metagenomics", "microbial ecology", "biofilm"],
        "感染与免疫": ["infection", "antiviral immunity", "antibiotic resistance", "vaccine"],
    },
    "肿瘤生物学": {
        "肿瘤机制": ["oncogene", "tumor suppressor", "metastasis", "therapy resistance", "cancer metabolism"],
        "微环境": ["tumor microenvironment", "immune evasion", "cancer-associated fibroblast", "angiogenesis"],
        "转化研究": ["biomarker", "targeted therapy", "immunotherapy", "patient-derived organoid"],
    },
    "生物化学与结构生物学": {
        "生物化学": ["enzyme", "metabolism", "protein complex", "signal transduction", "lipid biology"],
        "结构方法": ["cryo-EM", "X-ray crystallography", "NMR", "AlphaFold", "molecular dynamics"],
        "分子互作": ["protein-protein interaction", "ligand binding", "allostery", "structure-function"],
    },
    "系统与合成生物学": {
        "系统分析": ["systems biology", "network biology", "mathematical model", "multi-omics"],
        "合成设计": ["synthetic biology", "gene circuit", "cell engineering", "biosensor"],
        "计算方法": ["bioinformatics", "machine learning", "data integration", "causal inference"],
    },
}

ARTICLE_TYPES = {
    "研究论文": "Journal Article[Publication Type]",
    "综述": "Review[Publication Type]",
    "系统综述": "Systematic Review[Publication Type]",
    "Meta 分析": "Meta-Analysis[Publication Type]",
}

JOURNAL_OPTIONS = {
    "综合顶刊": [
        "Nature",
        "Science",
        "Cell",
        "Nature Communications",
        "PNAS",
        "Science Advances",
    ],
    "细胞与分子生物学": [
        "Molecular Cell",
        "Developmental Cell",
        "Cell Reports",
        "Nature Cell Biology",
        "Journal of Cell Biology",
        "EMBO Journal",
    ],
    "免疫与炎症": [
        "Nature Immunology",
        "Immunity",
        "Cell Host & Microbe",
        "Journal of Experimental Medicine",
        "Science Immunology",
    ],
    "组学与方法": [
        "Nature Methods",
        "Nature Biotechnology",
        "Genome Biology",
        "Nature Genetics",
        "Cell Genomics",
    ],
    "肿瘤方向": [
        "Cancer Cell",
        "Nature Cancer",
        "Cancer Discovery",
        "Clinical Cancer Research",
    ],
}

DEFAULT_SELECTED_TERMS = [
    "cell signaling",
    "organelle",
    "autophagy",
    "lysosome",
    "mitochondria",
    "immune cell",
    "inflammation",
    "single-cell",
    "spatial transcriptomics",
]

DEFAULT_AVOID_TERMS = ["protocol only", "case report", "conference abstract"]

LANGUAGE_OPTIONS = {
    "中文": "zh-CN",
    "英文": "en",
    "日文": "ja",
    "韩文": "ko",
    "法文": "fr",
    "德文": "de",
    "西班牙文": "es",
}


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_user_by_id(int(user_id))


@app.context_processor
def inject_user() -> dict:
    return {"current_user": current_user()}


def require_login():
    if current_user() is None:
        return redirect(url_for("login", next=request.path))
    return None


def split_terms(value: str) -> list[str]:
    return [term.strip() for term in value.replace("，", ",").split(",") if term.strip()]


def bounded_int(raw_value: str | None, default: int, low: int, high: int) -> int:
    try:
        value = int(raw_value or default)
    except ValueError:
        value = default
    return max(low, min(value, high))


def pubmed_text_clause(terms: list[str]) -> str:
    quoted = [f"{term}[Title/Abstract]" for term in terms if term]
    return "(" + " OR ".join(quoted) + ")" if quoted else ""


def pubmed_journal_clause(journals: list[str]) -> str:
    quoted = [f'"{journal}"[Journal]' for journal in journals if journal]
    return "(" + " OR ".join(quoted) + ")" if quoted else ""


def build_query(
    research_area: str,
    selected_terms: list[str],
    custom_keywords: list[str],
    article_types: list[str],
    journals: list[str],
) -> str:
    base_terms = [research_area, *selected_terms, *custom_keywords]
    clauses = [pubmed_text_clause(base_terms)]
    if article_types:
        clauses.append("(" + " OR ".join(article_types) + ")")
    if journals:
        clauses.append(pubmed_journal_clause(journals))
    return " AND ".join(clause for clause in clauses if clause)


def field_options_for(area: str) -> dict[str, list[str]]:
    return FIELD_PRESETS.get(area, FIELD_PRESETS[DEFAULT_CONFIG["profile"]["stage"]])


def selected_options(name: str, fallback: list[str] | None = None) -> list[str]:
    values = [value for value in request.form.getlist(name) if value]
    return values or (fallback or [])


def form_config() -> dict:
    config = deepcopy(DEFAULT_CONFIG)
    research_area = request.form.get("research_area", DEFAULT_CONFIG["profile"]["stage"]).strip()
    area_terms = [term for terms in field_options_for(research_area).values() for term in terms]
    fallback_terms = DEFAULT_SELECTED_TERMS if research_area == DEFAULT_CONFIG["profile"]["stage"] else area_terms[:8]
    selected_terms = selected_options("selected_terms", fallback_terms)
    custom_keywords = split_terms(request.form.get("custom_keywords", ""))
    article_types = selected_options("article_types", [ARTICLE_TYPES["研究论文"], ARTICLE_TYPES["综述"]])
    custom_journals = split_terms(request.form.get("custom_journals", ""))
    selected_journals = selected_options("selected_journals") + custom_journals
    config["profile"]["stage"] = research_area
    config["search"]["pubmed_query"] = build_query(
        research_area,
        selected_terms,
        custom_keywords,
        article_types,
        selected_journals,
    )
    config["search"]["days_back"] = bounded_int(request.form.get("days_back"), 7, 1, 60)
    config["search"]["max_results"] = bounded_int(request.form.get("max_results"), 40, 5, 200)
    config["report"]["top_n"] = bounded_int(request.form.get("top_n"), 12, 3, 50)
    config["ranking"]["must_have"] = [research_area, *selected_terms, *custom_keywords]
    config["ranking"]["nice_to_have"] = selected_journals
    config["ranking"]["avoid"] = DEFAULT_AVOID_TERMS
    config["push"] = {
        "frequency": request.form.get("push_frequency", "daily"),
        "time": request.form.get("push_time", "08:30"),
        "weekday": request.form.get("push_weekday", "1"),
        "timezone": "Asia/Shanghai",
    }
    config["language"] = {
        "target": request.form.get("target_language", "zh-CN"),
        "bilingual": "bilingual" in request.form,
    }
    config["ai"] = {
        "summary_enabled": request.form.get("summary_enabled") == "on",
    }
    config["ui"] = {
        "research_area": research_area,
        "selected_terms": selected_terms,
        "custom_keywords": ", ".join(custom_keywords),
        "article_types": article_types,
        "selected_journals": selected_journals,
        "custom_journals": request.form.get("custom_journals", "").strip(),
        "push_frequency": config["push"]["frequency"],
        "push_time": config["push"]["time"],
        "push_weekday": config["push"]["weekday"],
        "target_language": config["language"]["target"],
        "bilingual": config["language"]["bilingual"],
        "summary_enabled": config["ai"]["summary_enabled"],
    }
    return config


def run_search(config: dict) -> tuple[list, str]:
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
    )[: int(config["report"]["top_n"])]
    markdown = render_markdown(ranked, config, datetime.now(timezone.utc))
    return ranked, markdown


@app.get("/")
def index() -> str:
    config = deepcopy(DEFAULT_CONFIG)
    config["search"]["pubmed_query"] = build_query(
        DEFAULT_CONFIG["profile"]["stage"],
        DEFAULT_SELECTED_TERMS,
        [],
        [ARTICLE_TYPES["研究论文"], ARTICLE_TYPES["综述"]],
        [],
    )
    return render_template(
        "index.html",
        defaults=config,
        field_presets=FIELD_PRESETS,
        field_options=field_options_for(DEFAULT_CONFIG["profile"]["stage"]),
        article_types=ARTICLE_TYPES,
        journal_options=JOURNAL_OPTIONS,
        language_options=LANGUAGE_OPTIONS,
        ui={
            "research_area": DEFAULT_CONFIG["profile"]["stage"],
            "selected_terms": DEFAULT_SELECTED_TERMS,
            "custom_keywords": "",
            "article_types": [ARTICLE_TYPES["研究论文"], ARTICLE_TYPES["综述"]],
            "selected_journals": [],
            "custom_journals": "",
            "push_frequency": "daily",
            "push_time": "08:30",
            "push_weekday": "1",
            "target_language": "zh-CN",
            "bilingual": True,
            "summary_enabled": False,
        },
        papers=None,
        markdown=None,
        error=None,
        message=None,
    )


@app.get("/healthz")
def healthz() -> Response:
    return jsonify({"status": "ok", "service": "literature-push"})


@app.get("/register")
def register() -> str:
    return render_template("auth.html", mode="register", error=None, next_url=request.args.get("next", "/"))


@app.post("/register")
def register_post() -> Response | str:
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    next_url = request.form.get("next_url") or url_for("index")
    if "@" not in email or len(password) < 8:
        return render_template(
            "auth.html",
            mode="register",
            error="请输入有效邮箱，并使用至少 8 位密码。",
            next_url=next_url,
        )
    try:
        user = create_user(email, generate_password_hash(password))
    except Exception:
        return render_template(
            "auth.html",
            mode="register",
            error="该邮箱已经注册，或数据库暂时不可用。",
            next_url=next_url,
        )
    session["user_id"] = user.id
    return redirect(next_url)


@app.get("/login")
def login() -> str:
    return render_template("auth.html", mode="login", error=None, next_url=request.args.get("next", "/"))


@app.post("/login")
def login_post() -> Response | str:
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    next_url = request.form.get("next_url") or url_for("index")
    record = get_user_by_email(email)
    if record is None:
        return render_template("auth.html", mode="login", error="邮箱或密码错误。", next_url=next_url)
    user, password_hash = record
    if not check_password_hash(password_hash, password):
        return render_template("auth.html", mode="login", error="邮箱或密码错误。", next_url=next_url)
    session["user_id"] = user.id
    return redirect(next_url)


@app.post("/logout")
def logout() -> Response:
    session.clear()
    return redirect(url_for("index"))


@app.get("/account")
def account() -> Response | str:
    login_redirect = require_login()
    if login_redirect:
        return login_redirect
    user = current_user()
    subscriptions = list_user_subscriptions(user.id)
    return render_template(
        "account.html",
        user=user,
        subscriptions=subscriptions,
        language_options=LANGUAGE_OPTIONS,
    )


@app.post("/subscriptions/<int:subscription_id>/schedule")
def update_subscription_schedule(subscription_id: int) -> Response:
    login_redirect = require_login()
    if login_redirect:
        return login_redirect
    user = current_user()
    subscription = get_user_subscription(subscription_id, user.id)
    if subscription is None:
        return redirect(url_for("account"))
    config = subscription.config
    config["push"] = {
        "frequency": request.form.get("push_frequency", "daily"),
        "time": request.form.get("push_time", "08:30"),
        "weekday": request.form.get("push_weekday", "1"),
        "timezone": "Asia/Shanghai",
    }
    config["language"] = {
        **config.get("language", {"target": "zh-CN", "bilingual": True}),
        "target": request.form.get("target_language", config.get("language", {}).get("target", "zh-CN")),
        "bilingual": request.form.get("bilingual", "off") == "on",
    }
    config["ai"] = {
        **config.get("ai", {"summary_enabled": False}),
        "summary_enabled": request.form.get("summary_enabled") == "on",
    }
    email = request.form.get("email", subscription.email).strip() or subscription.email
    update_user_subscription(subscription_id, user.id, email, config)
    return redirect(url_for("account"))


@app.post("/subscriptions/<int:subscription_id>/test")
def test_subscription_push(subscription_id: int) -> Response:
    login_redirect = require_login()
    if login_redirect:
        return login_redirect
    user = current_user()
    subscription = get_user_subscription(subscription_id, user.id)
    if subscription is not None:
        push_subscription(
            subscription,
            dry_run=False,
            force=True,
            mark_delivered=False,
            respect_seen=False,
        )
    return redirect(url_for("account"))


@app.post("/subscriptions/<int:subscription_id>/delete")
def delete_subscription(subscription_id: int) -> Response:
    login_redirect = require_login()
    if login_redirect:
        return login_redirect
    user = current_user()
    deactivate_user_subscription(subscription_id, user.id)
    return redirect(url_for("account"))


@app.get("/email-demo")
def email_demo() -> str:
    return render_email_html(
        demo_papers(),
        DEMO_CONFIG,
        datetime.now(timezone.utc),
        "http://127.0.0.1:5000/unsubscribe/demo-token",
        DEMO_PUSH_SUMMARY,
    )


@app.get("/api/cron/push")
def cron_push() -> tuple[Response, int] | Response:
    expected = os.environ.get("CRON_SECRET", "")
    actual = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not expected or actual != expected:
        return jsonify({"error": "unauthorized"}), 401
    sent = push_once(dry_run=False)
    return jsonify({"status": "ok", "emails_sent": sent})


@app.post("/search")
def search() -> str:
    config = form_config()
    try:
        papers, markdown = run_search(config)
        error = None
    except Exception as exc:  # noqa: BLE001
        papers = []
        markdown = None
        error = str(exc)
    return render_template(
        "index.html",
        defaults=config,
        field_presets=FIELD_PRESETS,
        field_options=field_options_for(config["ui"]["research_area"]),
        article_types=ARTICLE_TYPES,
        journal_options=JOURNAL_OPTIONS,
        language_options=LANGUAGE_OPTIONS,
        ui=config["ui"],
        papers=papers,
        markdown=markdown,
        error=error,
        message=None,
    )


@app.post("/subscribe")
def subscribe() -> str:
    login_redirect = require_login()
    if login_redirect:
        return login_redirect
    config = form_config()
    user = current_user()
    email = request.form.get("email", "").strip() or user.email
    if "@" not in email:
        message = None
        error = "请输入有效邮箱地址。"
    else:
        save_subscription(email, config, user_id=user.id)
        message = f"已保存订阅：{email}。后台定时任务运行后会按当前条件推送新文献。"
        error = None
    return render_template(
        "index.html",
        defaults=config,
        field_presets=FIELD_PRESETS,
        field_options=field_options_for(config["ui"]["research_area"]),
        article_types=ARTICLE_TYPES,
        journal_options=JOURNAL_OPTIONS,
        language_options=LANGUAGE_OPTIONS,
        ui=config["ui"],
        papers=None,
        markdown=None,
        error=error,
        message=message,
    )


@app.get("/unsubscribe/<token>")
def unsubscribe(token: str) -> str:
    ok = deactivate_subscription(token)
    text = "退订成功。" if ok else "订阅不存在或已经退订。"
    return f"<!doctype html><meta charset='utf-8'><title>退订</title><p>{text}</p>"


@app.post("/download")
def download() -> Response:
    config = form_config()
    _, markdown = run_search(config)
    filename = f"literature_push_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    return Response(
        markdown,
        mimetype="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)

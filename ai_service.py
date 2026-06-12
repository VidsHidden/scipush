from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import replace
from typing import Protocol

from literature_push import Paper
from subscription_store import get_cached_translation, save_cached_translation


DEFAULT_PROVIDER = "gemini"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash-lite"
TRANSLATION_PURPOSE = "translation"
SUMMARY_PURPOSE = "summary"


class AiProvider(Protocol):
    name: str
    model: str

    def translate_paper(self, paper: Paper, target_language: str) -> tuple[str, str]:
        ...

    def summarize_push(self, papers: list[Paper], target_language: str) -> str:
        ...


class AiProviderError(RuntimeError):
    pass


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


def env_value(key: str, default: str = "") -> str:
    value = os.environ.get(key, "")
    if value:
        return value
    value = dotenv_value(key)
    if value or sys.platform != "win32":
        return value or default
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env_key:
            registry_value, _ = winreg.QueryValueEx(env_key, key)
            return str(registry_value)
    except OSError:
        return default


def truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def source_hash(paper: Paper) -> str:
    source = json.dumps(
        {"title": paper.title, "abstract": paper.abstract},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def extract_json_object(text: str) -> dict:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:].strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise AiProviderError("AI response did not contain a JSON object.")
    return json.loads(stripped[start : end + 1])


class GeminiProvider:
    name = "gemini"

    def __init__(self, model: str, api_key: str) -> None:
        self.model = model
        self.api_key = api_key
        if not self.api_key:
            raise AiProviderError("Missing Gemini API key.")

    def _generate(self, prompt: str, retries: int = 2) -> str:
        encoded_model = urllib.parse.quote(self.model, safe="")
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{encoded_model}:generateContent?key={urllib.parse.quote(self.api_key)}"
        )
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                req = urllib.request.Request(
                    url,
                    data=data,
                    method="POST",
                    headers={"Content-Type": "application/json; charset=utf-8"},
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                parts = result["candidates"][0]["content"]["parts"]
                return "".join(part.get("text", "") for part in parts)
            except (KeyError, IndexError, json.JSONDecodeError, urllib.error.URLError) as exc:
                last_error = exc
                time.sleep(1.5 * (attempt + 1))
        raise AiProviderError(f"Gemini request failed: {last_error}")

    def translate_paper(self, paper: Paper, target_language: str) -> tuple[str, str]:
        prompt = f"""
Translate the following biomedical literature title and abstract into {target_language}.
Requirements:
- Preserve biomedical terms, gene/protein names, abbreviations, species names, and statistical values.
- Do not add facts, explanations, citations, or commentary.
- Return strict JSON with keys "translated_title" and "translated_abstract".

Title:
{paper.title}

Abstract:
{paper.abstract or "PubMed did not provide an abstract."}
"""
        parsed = extract_json_object(self._generate(prompt))
        return (
            str(parsed.get("translated_title", "")).strip(),
            str(parsed.get("translated_abstract", "")).strip(),
        )

    def summarize_push(self, papers: list[Paper], target_language: str) -> str:
        items = []
        for idx, paper in enumerate(papers, start=1):
            items.append(
                {
                    "rank": idx,
                    "title": paper.title,
                    "translated_title": paper.translated_title,
                    "journal": paper.journal,
                    "date": paper.pub_date,
                    "score": paper.score,
                    "abstract": paper.abstract[:1600],
                }
            )
        prompt = f"""
You are helping a biology student read a PubMed literature push.
Write a concise push summary in {target_language}.
Return strict JSON with one key "summary".

The summary should include:
1. 2-4 bullet points about common research themes or frontier signals.
2. 1-2 sentences about which papers look most worth reading first and why.
3. Avoid unsupported claims and do not invent paper details.

Papers:
{json.dumps(items, ensure_ascii=False)}
"""
        parsed = extract_json_object(self._generate(prompt))
        return str(parsed.get("summary", "")).strip()


class OpenAICompatibleProvider:
    def __init__(self, name: str, base_url: str, model: str, api_key: str) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        if not self.api_key:
            raise AiProviderError(f"Missing {name} API key.")

    def _chat(self, system_prompt: str, user_prompt: str, retries: int = 2) -> str:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "stream": False,
            "response_format": {"type": "json_object"},
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                req = urllib.request.Request(
                    url,
                    data=data,
                    method="POST",
                    headers={
                        "Content-Type": "application/json; charset=utf-8",
                        "Authorization": f"Bearer {self.api_key}",
                    },
                )
                with urllib.request.urlopen(req, timeout=90) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                return str(result["choices"][0]["message"]["content"])
            except (KeyError, IndexError, json.JSONDecodeError, urllib.error.URLError) as exc:
                last_error = exc
                time.sleep(1.5 * (attempt + 1))
        raise AiProviderError(f"{self.name} request failed: {last_error}")

    def translate_paper(self, paper: Paper, target_language: str) -> tuple[str, str]:
        system_prompt = (
            "You translate biomedical literature faithfully. Return only valid JSON."
        )
        user_prompt = f"""
Translate the following biomedical literature title and abstract into {target_language}.
Requirements:
- Preserve biomedical terms, gene/protein names, abbreviations, species names, and statistical values.
- Do not add facts, explanations, citations, or commentary.
- Return strict JSON with keys "translated_title" and "translated_abstract".

Title:
{paper.title}

Abstract:
{paper.abstract or "PubMed did not provide an abstract."}
"""
        parsed = extract_json_object(self._chat(system_prompt, user_prompt))
        return (
            str(parsed.get("translated_title", "")).strip(),
            str(parsed.get("translated_abstract", "")).strip(),
        )

    def summarize_push(self, papers: list[Paper], target_language: str) -> str:
        items = []
        for idx, paper in enumerate(papers, start=1):
            items.append(
                {
                    "rank": idx,
                    "title": paper.title,
                    "translated_title": paper.translated_title,
                    "journal": paper.journal,
                    "date": paper.pub_date,
                    "score": paper.score,
                    "abstract": paper.abstract[:1600],
                }
            )
        system_prompt = (
            "You help biology students interpret PubMed literature pushes. "
            "Return only valid JSON."
        )
        user_prompt = f"""
Write a concise push summary in {target_language}.
Return strict JSON with one key "summary".

The summary should include:
1. 2-4 bullet points about common research themes or frontier signals.
2. 1-2 sentences about which papers look most worth reading first and why.
3. Avoid unsupported claims and do not invent paper details.

Papers:
{json.dumps(items, ensure_ascii=False)}
"""
        parsed = extract_json_object(self._chat(system_prompt, user_prompt))
        return str(parsed.get("summary", "")).strip()


def scoped_env_value(purpose: str, name: str, default: str = "") -> str:
    prefix = "AI_TRANSLATION" if purpose == TRANSLATION_PURPOSE else "AI_SUMMARY"
    return env_value(f"{prefix}_{name}") or env_value(f"AI_{name}", default)


def purpose_env_value(purpose: str, name: str) -> str:
    prefix = "AI_TRANSLATION" if purpose == TRANSLATION_PURPOSE else "AI_SUMMARY"
    return env_value(f"{prefix}_{name}")


def configured_provider(purpose: str) -> AiProvider | None:
    scoped_provider = purpose_env_value(purpose, "PROVIDER").strip()
    provider_name = (scoped_provider or env_value("AI_PROVIDER", DEFAULT_PROVIDER)).strip().lower()
    if provider_name in {"", "off", "none"}:
        return None
    if provider_name == "gemini":
        model = purpose_env_value(purpose, "MODEL") or (
            DEFAULT_GEMINI_MODEL if scoped_provider else env_value("AI_MODEL", DEFAULT_GEMINI_MODEL)
        )
        api_key = (
            purpose_env_value(purpose, "API_KEY")
            or env_value("AI_API_KEY")
            or env_value("GEMINI_API_KEY")
        )
        return GeminiProvider(model=model, api_key=api_key)
    if provider_name in {"deepseek", "openai_compatible"}:
        default_base_url = "https://api.deepseek.com" if provider_name == "deepseek" else ""
        default_model = "deepseek-v4-flash" if provider_name == "deepseek" else ""
        base_url = purpose_env_value(purpose, "BASE_URL") or (
            default_base_url if scoped_provider else env_value("AI_BASE_URL", default_base_url)
        )
        model = purpose_env_value(purpose, "MODEL") or (
            default_model if scoped_provider else env_value("AI_MODEL", default_model)
        )
        api_key = (
            purpose_env_value(purpose, "API_KEY")
            or env_value("AI_API_KEY")
            or env_value("DEEPSEEK_API_KEY")
        )
        if not base_url:
            raise AiProviderError(f"Missing {purpose} BASE_URL.")
        if not model:
            raise AiProviderError(f"Missing {purpose} MODEL.")
        return OpenAICompatibleProvider(
            name=provider_name,
            base_url=base_url,
            model=model,
            api_key=api_key,
        )
    raise AiProviderError(f"Unsupported {purpose} provider: {provider_name}")


def language_settings(config: dict) -> dict:
    return config.get("language", {"target": "zh-CN", "bilingual": True})


def target_language(config: dict) -> str:
    return str(language_settings(config).get("target", "zh-CN") or "zh-CN")


def translation_enabled(config: dict) -> bool:
    lang_cfg = language_settings(config)
    if lang_cfg.get("bilingual") is False:
        return False
    return truthy(env_value("AI_TRANSLATION_ENABLED", "true"))


def summary_enabled(config: dict) -> bool:
    ai_cfg = config.get("ai", {})
    if not ai_cfg.get("summary_enabled", False):
        return False
    return truthy(env_value("AI_PUSH_SUMMARY_ENABLED", "false"))


def translate_papers(papers: list[Paper], config: dict) -> list[Paper]:
    if not papers or not translation_enabled(config):
        return papers
    try:
        provider = configured_provider(TRANSLATION_PURPOSE)
    except AiProviderError as exc:
        print(f"AI translation skipped: {exc}", file=sys.stderr)
        return papers
    if provider is None:
        return papers

    language = target_language(config)
    translated: list[Paper] = []
    for paper in papers:
        if not paper.title and not paper.abstract:
            translated.append(paper)
            continue
        digest = source_hash(paper)
        cached = get_cached_translation(paper.pmid, digest, language, provider.name, provider.model)
        if cached is None:
            try:
                cached = provider.translate_paper(paper, language)
                save_cached_translation(
                    paper.pmid,
                    digest,
                    language,
                    provider.name,
                    provider.model,
                    cached[0],
                    cached[1],
                )
            except Exception as exc:  # noqa: BLE001
                print(f"AI translation failed for PMID {paper.pmid}: {exc}", file=sys.stderr)
                cached = ("", "")
        translated.append(replace(paper, translated_title=cached[0], translated_abstract=cached[1]))
    return translated


def generate_push_summary(papers: list[Paper], config: dict) -> str:
    if not papers or not summary_enabled(config):
        return ""
    try:
        provider = configured_provider(SUMMARY_PURPOSE)
        if provider is None:
            return ""
        return provider.summarize_push(papers, target_language(config))
    except Exception as exc:  # noqa: BLE001
        print(f"AI push summary skipped: {exc}", file=sys.stderr)
        return ""

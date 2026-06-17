from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from string import Formatter
from typing import Any

from src.core.bundled_prompts import PROMPTS
from src.core.prompt_store import DEFAULT_PROMPT_ROOT
from src.generators.agentic_tools import tool_resource_schema_errors


REQUIRED_KEYS = [
    "generators.prompt_limit_suffix",
    "generators.agentic_user_system",
    "generators.agentic_user_system_prebuilt",
    "generators.agentic_runtime_messages",
    "generators.agentic_reasoning_leak_retry",
    "generators.agentic_tool_result_todo_updated_force_message",
    "generators.agentic_tool_call_parse_error",
    "generators.agentic_tool_result_todo_updated",
    "generators.agentic_finish_block_message",
    "generators.agentic_finish_block_missing_evidence",
    "generators.agentic_finish_block_nonterminal",
    "generators.agentic_latest_todo_message",
    "generators.agentic_todo_context_empty",
    "generators.agentic_todo_context_existing",
    "generators.agentic_static_context",
    "tools.todo_list",
    "tools.finish_conversation",
    "judges.language_quality",
    "judges.language_quality_no_user_query",
]


def _norm_text(text: str) -> str:
    return text.replace("\r\n", "\n").rstrip() + "\n"


def _sha256(text: str) -> str:
    return hashlib.sha256(_norm_text(text).encode("utf-8")).hexdigest()


def _files(base: Path) -> set[str]:
    return {
        str(path.relative_to(base))
        for path in base.rglob("*")
        if path.is_file()
    }


def _format_fields(text: str) -> set[str]:
    fields: set[str] = set()
    for _, field_name, _, _ in Formatter().parse(text):
        if field_name:
            fields.add(field_name)
    return fields


def _check_text_template(path: Path) -> tuple[set[str], list[str]]:
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    try:
        fields = _format_fields(text)
    except ValueError as exc:
        return set(), [f"{path}: invalid format template: {exc}"]

    sample_values = {name: f"<{name}>" for name in fields}
    try:
        text.format(**sample_values)
    except Exception as exc:
        errors.append(f"{path}: template render failed with sample values: {exc}")
    return fields, errors


def _check_text_template_value(label: str, text: str) -> tuple[set[str], list[str]]:
    errors: list[str] = []
    try:
        fields = _format_fields(text)
    except ValueError as exc:
        return set(), [f"{label}: invalid format template: {exc}"]

    sample_values = {name: f"<{name}>" for name in fields}
    try:
        text.format(**sample_values)
    except Exception as exc:
        errors.append(f"{label}: template render failed with sample values: {exc}")
    return fields, errors


def _json_string_placeholders(value: Any, prefix: str = "") -> dict[str, list[str]]:
    placeholders: dict[str, list[str]] = {}
    if isinstance(value, str):
        placeholders[prefix] = sorted(_format_fields(value))
    elif isinstance(value, dict):
        for key, item in value.items():
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
            placeholders.update(_json_string_placeholders(item, next_prefix))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            next_prefix = f"{prefix}[{index}]"
            placeholders.update(_json_string_placeholders(item, next_prefix))
    return placeholders


def _manifest_for_language(base: Path) -> tuple[dict[str, Any], list[str]]:
    manifest: dict[str, Any] = {}
    errors: list[str] = []
    for rel in sorted(_files(base)):
        path = base / rel
        suffix = path.suffix.lower()
        text = path.read_text(encoding="utf-8")
        item: dict[str, Any] = {
            "sha256": _sha256(text),
            "bytes": len(text.encode("utf-8")),
        }
        if suffix == ".json":
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"{path}: invalid JSON: {exc}")
                data = None
            if rel.startswith("tools/") and isinstance(data, dict):
                for schema_error in tool_resource_schema_errors(data):
                    errors.append(f"{path}: {schema_error}")
            item["placeholders"] = []
            item["json_string_placeholders"] = _json_string_placeholders(data)
        elif suffix in {".md", ".txt"}:
            fields, field_errors = _check_text_template(path)
            errors.extend(field_errors)
            item["placeholders"] = sorted(fields)
            item["json_string_placeholders"] = {}
        else:
            errors.append(f"{path}: unsupported prompt resource suffix {suffix!r}")
        manifest[rel] = item
    return manifest, errors


def _manifest_for_bundled_language(language: str, prompts: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    manifest: dict[str, Any] = {}
    errors: list[str] = []
    for key in sorted(prompts):
        value = prompts[key]
        label = f"bundled:{language}/{key}"
        if isinstance(value, str):
            fields, field_errors = _check_text_template_value(label, value)
            errors.extend(field_errors)
            manifest[key] = {
                "kind": "text",
                "sha256": _sha256(value),
                "bytes": len(value.encode("utf-8")),
                "placeholders": sorted(fields),
                "json_string_placeholders": {},
            }
        else:
            if key.startswith("tools.") and isinstance(value, dict):
                for schema_error in tool_resource_schema_errors(value):
                    errors.append(f"{label}: {schema_error}")
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
            manifest[key] = {
                "kind": "json",
                "sha256": _sha256(text),
                "bytes": len(text.encode("utf-8")),
                "placeholders": [],
                "json_string_placeholders": _json_string_placeholders(value),
            }
    return manifest, errors


def verify_bundled_prompt_resources() -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    if "zh" not in PROMPTS:
        errors.append("bundled prompt language missing: zh")
    if "en" not in PROMPTS:
        errors.append("bundled prompt language missing: en")
    if errors:
        return {}, errors

    zh_keys = set(PROMPTS["zh"])
    en_keys = set(PROMPTS["en"])
    for key in REQUIRED_KEYS:
        if key not in zh_keys:
            errors.append(f"required zh bundled prompt missing: {key}")
        if key not in en_keys:
            errors.append(f"required en bundled prompt missing: {key}")
    for key in sorted(zh_keys - en_keys):
        errors.append(f"bundled prompt missing in en: {key}")
    for key in sorted(en_keys - zh_keys):
        errors.append(f"bundled prompt missing in zh: {key}")

    zh_manifest, zh_errors = _manifest_for_bundled_language("zh", PROMPTS["zh"])
    en_manifest, en_errors = _manifest_for_bundled_language("en", PROMPTS["en"])
    errors.extend(zh_errors)
    errors.extend(en_errors)

    for key in sorted(zh_keys & en_keys):
        zh_item = zh_manifest.get(key) or {}
        en_item = en_manifest.get(key) or {}
        if zh_item.get("kind") != en_item.get("kind"):
            errors.append(f"bundled prompt kind mismatch for {key}: zh={zh_item.get('kind')} en={en_item.get('kind')}")
        zh_placeholders = set(zh_item.get("placeholders") or [])
        en_placeholders = set(en_item.get("placeholders") or [])
        if zh_placeholders != en_placeholders:
            errors.append(
                f"placeholder mismatch for {key}: "
                f"zh={sorted(zh_placeholders)} en={sorted(en_placeholders)}"
            )
        zh_json_placeholders = zh_item.get("json_string_placeholders") or {}
        en_json_placeholders = en_item.get("json_string_placeholders") or {}
        if zh_json_placeholders != en_json_placeholders:
            errors.append(
                f"JSON string placeholder mismatch for {key}: "
                f"zh={zh_json_placeholders} en={en_json_placeholders}"
            )

    return {"zh": zh_manifest, "en": en_manifest}, errors


def verify_prompt_resources(root: Path) -> tuple[dict[str, Any], list[str]]:
    if str(root) == DEFAULT_PROMPT_ROOT:
        return verify_bundled_prompt_resources()

    errors: list[str] = []
    if not root.is_dir():
        return {}, [f"prompt root missing: {root}"]

    zh_base = root / "zh"
    en_base = root / "en"
    if not zh_base.is_dir():
        errors.append(f"language directory missing: {zh_base}")
    if not en_base.is_dir():
        errors.append(f"language directory missing: {en_base}")
    if errors:
        return {}, errors

    zh_files = _files(zh_base)
    en_files = _files(en_base)
    required_files = [key.replace(".", "/") for key in REQUIRED_KEYS]
    required_files = [f"{key}.json" if key.startswith("tools/") or key.endswith("agentic_runtime_messages") else f"{key}.md" for key in required_files]
    required_files = [key.replace("judges/language_quality_no_user_query.md", "judges/language_quality_no_user_query.txt").replace("generators/prompt_limit_suffix.md", "generators/prompt_limit_suffix.txt") for key in required_files]
    for rel in required_files:
        if rel not in zh_files:
            errors.append(f"required zh prompt missing: {zh_base / rel}")
        if rel not in en_files:
            errors.append(f"required en prompt missing: {en_base / rel}")
    for rel in sorted(zh_files - en_files):
        errors.append(f"prompt resource missing in en: {en_base / rel}")
    for rel in sorted(en_files - zh_files):
        errors.append(f"prompt resource missing in zh: {zh_base / rel}")

    zh_manifest, zh_errors = _manifest_for_language(zh_base)
    en_manifest, en_errors = _manifest_for_language(en_base)
    errors.extend(zh_errors)
    errors.extend(en_errors)

    for rel in sorted(zh_files & en_files):
        zh_item = zh_manifest.get(rel) or {}
        en_item = en_manifest.get(rel) or {}
        zh_placeholders = set(zh_item.get("placeholders") or [])
        en_placeholders = set(en_item.get("placeholders") or [])
        if zh_placeholders != en_placeholders:
            errors.append(
                f"placeholder mismatch for {rel}: "
                f"zh={sorted(zh_placeholders)} en={sorted(en_placeholders)}"
            )
        zh_json_placeholders = zh_item.get("json_string_placeholders") or {}
        en_json_placeholders = en_item.get("json_string_placeholders") or {}
        if zh_json_placeholders != en_json_placeholders:
            errors.append(
                f"JSON string placeholder mismatch for {rel}: "
                f"zh={zh_json_placeholders} en={en_json_placeholders}"
            )

    return {"zh": zh_manifest, "en": en_manifest}, errors


def compare_manifest(
    current: dict[str, Any],
    baseline: dict[str, Any],
    *,
    language: str = "en",
) -> list[str]:
    errors: list[str] = []
    current_lang = current.get(language)
    baseline_lang = baseline.get(language)
    if not isinstance(current_lang, dict):
        return [f"current manifest has no language {language!r}"]
    if not isinstance(baseline_lang, dict):
        return [f"baseline manifest has no language {language!r}"]

    current_files = set(current_lang)
    baseline_files = set(baseline_lang)
    for rel in sorted(baseline_files - current_files):
        errors.append(f"manifest compare missing current {language} file: {rel}")
    for rel in sorted(current_files - baseline_files):
        errors.append(f"manifest compare extra current {language} file: {rel}")
    for rel in sorted(current_files & baseline_files):
        current_item = current_lang[rel]
        baseline_item = baseline_lang[rel]
        if current_item.get("placeholders") != baseline_item.get("placeholders"):
            errors.append(
                f"manifest compare placeholder mismatch for {language}/{rel}: "
                f"baseline={baseline_item.get('placeholders')} "
                f"current={current_item.get('placeholders')}"
            )
        if current_item.get("sha256") != baseline_item.get("sha256"):
            errors.append(f"manifest compare text hash mismatch for {language}/{rel}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate bundled or external localized prompt resources and emit a stable manifest."
    )
    parser.add_argument(
        "--root",
        default=DEFAULT_PROMPT_ROOT,
        help="External prompt root containing zh/ and en/ directories. Default validates bundled Python prompts.",
    )
    parser.add_argument(
        "--manifest-out",
        help="Optional path to write a JSON manifest with hashes and placeholders.",
    )
    parser.add_argument(
        "--compare-manifest",
        help="Optional baseline manifest to compare against. Use this after generating a manifest from the pre-extraction baseline.",
    )
    parser.add_argument(
        "--compare-language",
        default="zh",
        help="Language key to compare when --compare-manifest is set. Defaults to zh.",
    )
    args = parser.parse_args()

    manifest, errors = verify_prompt_resources(Path(args.root))
    if args.compare_manifest:
        baseline_path = Path(args.compare_manifest)
        try:
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"failed to read baseline manifest {baseline_path}: {exc}")
        else:
            errors.extend(
                compare_manifest(
                    manifest,
                    baseline,
                    language=str(args.compare_language or "en"),
                )
            )

    if args.manifest_out:
        out = Path(args.manifest_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    if errors:
        print("Prompt resource verification failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Prompt resource verification OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

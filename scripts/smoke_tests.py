"""Local no-API sanity checks: python scripts/smoke_tests.py"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    from src.core.loaders import load_agentic_cases_jsonl
    from src.core.prompt_resource_verifier import verify_prompt_resources
    from src.core.prompt_store import (
        DEFAULT_PROMPT_ROOT,
        PromptStore,
        get_prompt_store,
        set_prompt_store,
    )
    from src.core.schemas import (
        validate_agentic_dialogue_record,
        validate_agentic_leaderboard_report,
        validate_agentic_score_report,
    )
    from src.core.style_injector import get_style, inject_user_style
    from src.core.validator import ConfigValidator
    from src.evaluators.dialogue_quality import evaluate_length, evaluate_record
    from src.generators.agentic_tools import openai_tool_from_resource, validate_tool_arguments
    from src.models.litellm_adapter import LiteLLMModel
    from src.reporters import agentic_html, agentic_leaderboard, agentic_scoring

    manifest, prompt_errors = verify_prompt_resources(Path(DEFAULT_PROMPT_ROOT))
    assert not prompt_errors, prompt_errors
    assert "en" in manifest and "zh" in manifest

    fallback_store = PromptStore.from_config({"prompts": {"root": DEFAULT_PROMPT_ROOT}}, ROOT / "missing_config_dir")
    assert fallback_store.use_bundled
    en_store = PromptStore.from_config({"prompts": {"language": "en", "root": None}}, ROOT)
    zh_store = PromptStore.from_config({"prompts": {"language": "zh", "root": None}}, ROOT)
    en_agent_prompt = en_store.text("generators.agentic_user_system")
    zh_agent_prompt = zh_store.text("generators.agentic_user_system")
    assert en_agent_prompt.strip()
    assert zh_agent_prompt.strip()
    assert en_agent_prompt != zh_agent_prompt
    assert en_store.json("tools.todo_list")["function"]["name"] == "todo_list"
    assert zh_store.json("tools.todo_list")["function"]["name"] == "todo_list"

    set_prompt_store(en_store)
    en_style = get_style("warm_short")
    assert en_style["style_name"] == "Warm Short Replies"
    assert en_style["injection_text"].startswith("## Speaking Style")
    en_prompt = "Intro\n\n## Speaking Style\nold\n\n## Other\nkeep"
    assert "Use a helpful tone" in inject_user_style(en_prompt, en_style["injection_text"])
    set_prompt_store(zh_store)
    zh_style = get_style("warm_short")
    assert zh_style["style_name"] == "热心短句"
    assert zh_style["injection_text"].startswith("## 说话风格")
    set_prompt_store(en_store)

    cases_path = ROOT / "data" / "agentic" / "agentic_200.jsonl"
    cases = load_agentic_cases_jsonl(cases_path, {"sample": 2, "seed": 1})
    assert len(cases) == 2
    assert all(tc.character_system_prompt for tc in cases)
    assert all(tc.user_system_prompt for tc in cases)
    assert all(tc.metadata.get("prebuilt_test_plan") for tc in cases)
    assert all(tc.interaction.max_turns is None for tc in cases)
    capped_cases = load_agentic_cases_jsonl(cases_path, {"sample": 2, "seed": 1}, max_turns_override=7)
    assert all(tc.interaction.max_turns == 7 for tc in capped_cases)

    validated_todo, todo_error = validate_tool_arguments(
        "todo_list",
        {"items": [{"id": "identity_check", "status": "COMPLETED", "priority": "HIGH"}]},
    )
    assert not todo_error, todo_error
    assert validated_todo and validated_todo["items"][0]["status"] == "completed"
    invalid_finish, finish_error = validate_tool_arguments("finish_conversation", {"summary": "missing reason"})
    assert invalid_finish is None
    assert finish_error

    runtime_tool = openai_tool_from_resource(get_prompt_store().json("tools.todo_list"))
    assert runtime_tool["function"]["parameters"]["properties"]["items"]["items"]["required"] == ["id"]
    assert "description" in runtime_tool["function"]["parameters"]["properties"]["items"]["items"]["properties"]["status"]

    class Obj:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    model = LiteLLMModel({"model": "mock-model", "base_url": "http://localhost:1", "api_key": "x"})

    standard_response = Obj(
        choices=[Obj(
            message=Obj(
                content=[{"text": "visible"}],
                reasoning_content="analysis only",
                tool_calls=[Obj(
                    id="call_1",
                    function=Obj(name="todo_list", arguments=json.dumps({"items": [{"id": "x"}]})),
                )],
            ),
            finish_reason="tool_calls",
        )],
        usage=Obj(prompt_tokens=3, completion_tokens=5),
    )
    model._completion = lambda messages, **kwargs: standard_response
    standard = model.chat_with_tools("sys", [], tools=[runtime_tool])
    assert standard["content"] == "visible"
    assert standard["tool_calls"][0]["name"] == "todo_list"
    assert standard["tool_calls"][0]["arguments"]["items"][0]["id"] == "x"
    assert standard["tokens"] == {"prompt": 3, "completion": 5}

    qwen_response = Obj(
        choices=[Obj(
            message=Obj(
                content="prefix <tool_call><function=finish_conversation><parameter=reason>done</parameter></function></tool_call>",
                reasoning_content="",
                tool_calls=None,
            ),
            finish_reason="stop",
        )],
        usage=Obj(prompt_tokens=1, completion_tokens=2),
    )
    model._completion = lambda messages, **kwargs: qwen_response
    qwen = model.chat_with_tools("sys", [], tools=[runtime_tool])
    assert qwen["content"] == "prefix"
    assert qwen["tool_calls"][0]["name"] == "finish_conversation"
    assert qwen["tool_calls"][0]["arguments"]["reason"] == "done"

    reasoning_response = Obj(
        choices=[Obj(message=Obj(content="", reasoning_content='thinking... {"verdict":"good","reason":"ok"}'))],
        usage=Obj(prompt_tokens=1, completion_tokens=1),
    )
    model._completion = lambda messages, **kwargs: reasoning_response
    meta = model.chat_with_meta("sys", [])
    assert meta["content"] == '{"verdict":"good","reason":"ok"}'

    short_en_length = evaluate_length("I am fine", round_no=1)
    assert short_en_length["length_unit"] == "words"
    assert short_en_length["word_count"] == 3
    assert short_en_length["delta"] == 0
    ok_en_length = evaluate_length("I am doing fine", round_no=1)
    assert ok_en_length["length_unit"] == "words"
    assert ok_en_length["word_count"] == 4
    assert ok_en_length["delta"] == 1
    zh_length = evaluate_length("这 是 一 段 长 度 足 够 的 中 文 回 复 ， 用 来 确 认 仍 然 按 字 符 计 数 。", round_no=1)
    assert zh_length["length_unit"] == "cjk_chars"
    assert zh_length["length_value"] == zh_length["cjk_chars"]
    assert zh_length["length_value"] < zh_length["char_len"]
    assert zh_length["delta"] == 1

    fixed_opening_record = {
        "turns": [
            {"role": "assistant", "content": "固定开场不应参与评分。"},
            {"role": "user", "content": "你好"},
            {"role": "assistant", "content": "这是一段长度足够的中文回复，用来确认评分只覆盖模型生成轮次。"},
        ],
        "metadata": {},
    }
    fixed_opening_lq = evaluate_record(
        fixed_opening_record,
        enable_llm=False,
        enable_length=True,
        enable_diversity=True,
    )
    assert fixed_opening_lq["length_turn_count"] == 1
    assert fixed_opening_lq["diversity_turn_count"] == 1
    assert fixed_opening_lq["length_evaluations"][0]["round"] == 2
    assert fixed_opening_lq["diversity_evaluations"][0]["round"] == 2

    tmp = Path(tempfile.mkdtemp(prefix="agentic_smoke_"))
    dialogue_path = tmp / "target" / "dialogue.jsonl"
    dialogue_path.parent.mkdir(parents=True, exist_ok=True)

    case = cases[0]
    plan = case.metadata["prebuilt_test_plan"]
    final_todos = []
    for item in plan:
        todo = dict(item)
        todo["status"] = "completed"
        todo["evidence"] = "smoke evidence"
        final_todos.append(todo)

    record = {
        "test_id": case.id,
        "model": "smoke-model",
        "turns": [
            {"role": "assistant", "content": case.first_assistant_message or "hello"},
            {"role": "user", "content": case.first_user_message or "hi"},
            {"role": "assistant", "content": "done"},
        ],
        "metadata": {
            "case_metadata": {"prebuilt_test_plan": plan},
            "finish_reason": "finish_conversation",
            "agentic_final_todos": final_todos,
        },
    }
    validate_agentic_dialogue_record(record)
    dialogue_path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

    score_path = tmp / "target" / "score.json"
    score = agentic_scoring.score_responses_file(dialogue_path, score_path, cases_path)
    assert score["summary"]["records"] == 1
    assert score["summary"]["valid_records"] == 1
    assert score["summary"]["macro_score"] >= 99.0
    assert score_path.is_file()
    validate_agentic_score_report(score)

    records = agentic_html.load_records(dialogue_path)
    index = agentic_html.build_view_directory(records, tmp / "target" / "html_view", src_label="smoke")
    assert index.is_file()

    leaderboard_md, leaderboard_json = agentic_leaderboard.write_leaderboard(tmp, tmp / "leaderboard.md")
    assert leaderboard_md.is_file()
    assert leaderboard_json.is_file()
    validate_agentic_leaderboard_report(json.loads(leaderboard_json.read_text(encoding="utf-8")))

    config_example = ROOT / "config.example.yaml"
    if config_example.is_file():
        errors = ConfigValidator().validate(str(config_example))
        assert not errors, errors

    print("smoke ok")


if __name__ == "__main__":
    main()

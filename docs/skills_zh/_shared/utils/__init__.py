"""Shared utilities for skills/ data pipeline.

Usage:
    from skills._shared.utils import (
        fix_test_plan_format,
        check_plan_complexity_match,
        validate_seeds,
        validate_test_plan,
        extract_character_test_plan,
        save_subagent_drafts,
        generate_test_plan_prompt,
        assemble_cases,
        validate_external_cases,
    )
"""

from .fix_test_plan_format import fix_test_plan_format, normalize_priority
from .check_plan_complexity_match import (
    assess_character_complexity,
    get_target_range,
    check_plan_match,
    check_batch_complexity,
)
from .validate_seeds import validate_seeds, validate_seed_record
from .validate_test_plan import validate_test_plan, validate_test_plan_file
from .extract_character_test_plan import (
    extract_traits,
    extract_behaviors,
    extract_abilities,
    extract_style_features,
    extract_knowledge_boundaries,
    extract_identity_info,
    extract_relation_info,
    generate_test_plan,
)
from .save_subagent_drafts import (
    save_draft_to_file,
    save_multiple_drafts,
    load_draft_from_file,
    load_all_drafts,
    validate_draft,
)
from .generate_test_plan_prompt import (
    generate_test_plan_prompt,
    generate_assembly_prompt,
)
from .assemble_cases import assemble_case, assemble_batch
from .validate_external_cases import (
    raw_prompt_hash,
    validate_external_case,
    validate_external_cases,
)

__all__ = [
    # fix_test_plan_format
    "fix_test_plan_format",
    "normalize_priority",
    # check_plan_complexity_match
    "assess_character_complexity",
    "get_target_range",
    "check_plan_match",
    "check_batch_complexity",
    # validate_seeds
    "validate_seeds",
    "validate_seed_record",
    # validate_test_plan
    "validate_test_plan",
    "validate_test_plan_file",
    # extract_character_test_plan
    "extract_traits",
    "extract_behaviors",
    "extract_abilities",
    "extract_style_features",
    "extract_knowledge_boundaries",
    "extract_identity_info",
    "extract_relation_info",
    "generate_test_plan",
    # save_subagent_drafts
    "save_draft_to_file",
    "save_multiple_drafts",
    "load_draft_from_file",
    "load_all_drafts",
    "validate_draft",
    # generate_test_plan_prompt
    "generate_test_plan_prompt",
    "generate_assembly_prompt",
    # assemble_cases
    "assemble_case",
    "assemble_batch",
    # validate_external_cases
    "raw_prompt_hash",
    "validate_external_case",
    "validate_external_cases",
]

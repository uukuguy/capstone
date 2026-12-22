"""Unit tests for the versioned ASD-STE100 controlled vocabulary engine."""
from capstone_agent.ste_vocabulary import (
    SCHEMA,
    audit_ste_text,
    first_sentence,
    format_ste_outcome,
    load_vocabulary,
    normalize_ste_phrase,
)


def test_loads_versioned_controlled_vocabulary():
    vocab = load_vocabulary()
    assert vocab["schema"] == SCHEMA
    assert vocab["verbs"]["verify"]["zh"] == "核验"
    assert vocab["verbs"]["activate"]["en"] == "Activate"


def test_strips_shared_prefix_and_replaces_jargon():
    shared = {"仅查询本机历史回放"}
    assert (
        normalize_ste_phrase(
            "仅查询本机历史回放。准备国调原始量测任务。对象/指标用国调编码。",
            shared_prefixes=shared,
        )
        == "准备国调原始量测任务"
    )
    assert (
        normalize_ste_phrase(
            "仅查询本机历史回放。纯本地只读多序列对齐派生计算（零总线请求）。",
            shared_prefixes=shared,
        )
        == "本地多序列对齐派生计算"
    )
    assert (
        normalize_ste_phrase("检索已验证切片视图（slice views），优先复用业务清单、实体归属或对象指标时序切片视图。")
        == "检索已验证切片视图"
    )
    assert first_sentence("仅查询本机历史回放。国调电网运行业务地图入口。") == "仅查询本机历史回放"
    assert normalize_ste_phrase("https://example.org/raw") is None


def test_deterministic_ste_outcomes():
    assert format_ste_outcome({"ok": 1, "points": 1440, "aligned": True}, zh=True) == "对齐 1440 点"
    assert format_ste_outcome({"ok": 1, "points": 1440}, zh=True) == "1440 点就绪"
    assert format_ste_outcome({"ok": 1, "items": 8, "failed": 1}, zh=True) == "1 项完成（8 项） · 1 项受限待调整"
    assert format_ste_outcome({"contracts": 2, "ok": 1}, zh=True) == "激活 2 项契约"
    assert format_ste_outcome({"verified": 3, "partial": 1, "ok": 3}, zh=True) == "核验 3 项字段 · 1 项部分返回"
    assert format_ste_outcome({"reused": True}, zh=True) == "跳过源端重复拉取"
    assert format_ste_outcome({"ok": 1, "non_converged": 1}, zh=True) == "观测到未收敛（已记录）"
    assert format_ste_outcome({"ok": 3, "non_converged": 2}, zh=True) == "3 项完成（2 项未收敛）"
    assert format_ste_outcome({"ok": 1, "points": 1440, "aligned": True}, zh=False) == "1440 points aligned"


def test_audit_flags_jargon_without_blocking():
    bad = audit_ste_text("使用 slice views 且 unit_unknown 且 catalog_table_mismatch=true。")
    assert not bad["compliant"]
    assert "slice views" in bad["jargon_hits"]
    assert "unit_unknown" in bad["jargon_hits"]

    clean = audit_ste_text("已完成安徽电网量测对齐计算。对齐 1440 点。")
    assert clean["compliant"]


def test_purpose_prefix_and_domain_simulator_phrases_normalize_cleanly():
    assert normalize_ste_phrase(
        "Purpose: Run pandapower 3.4.0 AC load flow for an immutable opened network context and persist a normalized result artifact."
    ) == "运行交流潮流计算"
    assert normalize_ste_phrase(
        "Purpose: Create a deterministic context reference for a supported pandapower network model. Request include_overview..."
    ) == "打开算例模型上下文"
    assert normalize_ste_phrase(
        "Purpose: Select, filter, sort, page and aggregate only fields declared by model.dataset.describe."
    ) == "查询模型静态参数数据"

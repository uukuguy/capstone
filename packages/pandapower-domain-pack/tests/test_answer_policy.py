from __future__ import annotations

import pytest

from capability_agent.trajectory.answers import AnswerClaim, AnswerSubmission
from capability_agent.domain.answer_admission import AnswerAdmissionInput
from pandapower_domain.answer_admission import PandapowerAnswerAdmissionPolicy
from pandapower_domain.answer_policy import PandapowerAnswerEvidencePolicy


def test_current_turn_verified_guide_preserves_informational_answer() -> None:
    from hashlib import sha256
    from pandapower_domain.profile import build_pandapower_profile
    from capability_agent.tools.guide import GuideIndex

    root = build_pandapower_profile().manifest.guide_root
    text = GuideIndex.load(root).open("contingency-analysis").text.strip()
    policy = PandapowerAnswerAdmissionPolicy(guide_root=root)
    request = AnswerAdmissionInput(
        question="N-1静态安全校核需要检查哪些越限类型?",
        answer_output="需检查电压上下限、线路过载及潮流不收敛。",
        result_refs=(), evidence_refs=(),
        guide_reads=(("contingency-analysis", sha256(text.encode()).hexdigest()),),
    )
    decision = policy.admit(request)
    assert decision.mode == "offline_information"
    assert decision.assurance == "guide_access_verified"
    assert decision.answer_output == request.answer_output

    from dataclasses import replace
    assert policy.admit(replace(request, authority_attempted=True)).mode == "limited"
    assert policy.admit(replace(request, guide_reads=(("contingency-analysis", "0" * 64),))).mode == "limited"

    discovery = replace(request, observed_capabilities=("analysis.operation.list", "analysis.operation.describe"))
    assert policy.admit(discovery).assurance == "guide_access_verified"
    assert policy.admit(replace(discovery, failed_capabilities=("powerflow.ac",))).mode == "limited"
    model_read = replace(discovery, authority_attempted=True, observed_capabilities=("model.dataset.query",))
    assert policy.admit(model_read).assurance == "deterministic_information"
    assert policy.admit(replace(discovery, result_refs=("result:sha256:" + "a" * 64,))).assurance == "lineage_verified"
    assert policy.admit(replace(discovery, answer_output="result:sha256:" + "b" * 64)).mode == "limited"


@pytest.mark.parametrize(
    "category",
    [
        "numerical_result",
        "ranking",
        "voltage",
        "topology",
        "contingency",
        "loss",
        "evidence",
    ],
)
def test_answer_policy_rejects_unsupported_claim_without_current_run_refs(
    category: str,
) -> None:
    claim = AnswerClaim(statement="unsupported", category=category)

    with pytest.raises(ValueError, match="refs|result or evidence"):
        PandapowerAnswerEvidencePolicy().validate_claim(claim)


def test_answer_policy_rejects_non_grid_reference_shapes_and_accepts_offline_claim() -> None:
    policy = PandapowerAnswerEvidencePolicy()
    policy.validate_claim(AnswerClaim(statement="guide", category="offline_information"))

    with pytest.raises(ValueError, match="result:sha256"):
        policy.validate_submission(
            AnswerSubmission(
                submission_id="answer-1",
                answer_output="answer",
                result_refs=("not-a-result",),
                claim_evidence_refs=(),
                claims=(),
            )
        )


def test_answer_policy_requires_evidence_lineage_for_evidence_claims() -> None:
    policy = PandapowerAnswerEvidencePolicy()

    with pytest.raises(ValueError, match="evidence refs"):
        policy.validate_claim(
            AnswerClaim(
                statement="evidence claim",
                category="evidence",
                result_refs=("result:sha256:" + "a" * 64,),
            )
        )


def test_answer_policy_rejects_foreign_binding_submission() -> None:
    with pytest.raises(ValueError, match="foreign binding"):
        PandapowerAnswerEvidencePolicy().validate_submission(
            AnswerSubmission(
                submission_id="answer-foreign",
                answer_output="answer",
                result_refs=(),
                claim_evidence_refs=(),
                claims=(),
                referenced_bindings=("inventory",),
            )
        )


@pytest.mark.parametrize(
    "question,answer",
    [
        ("what is the bus voltage?", "The voltage is 230 kV."),
        ("which line is most loaded?", "Line 7 is first at 91 MW."),
        ("run the N-1 case", "The outage is secure."),
        ("what does this result mean?", "The result is 10 MW."),
        ("which buses are connected by this line?", "The line connects buses 1 and 2."),
    ],
)
def test_admission_without_current_run_results_is_limited(
    question: str, answer: str
) -> None:
    decision = PandapowerAnswerAdmissionPolicy().admit(
        AnswerAdmissionInput(
            question=question,
            answer_output=answer,
            result_refs=(),
            evidence_refs=(),
        )
    )

    assert decision.mode == "limited"
    assert decision.assurance == "limited"
    assert "no_current_run_result" in decision.diagnostic_codes
    assert decision.answer_output == answer


def test_admission_with_validated_result_is_lineage_not_semantic_verification() -> None:
    decision = PandapowerAnswerAdmissionPolicy().admit(
        AnswerAdmissionInput(
            question="what is the bus voltage?",
            answer_output="The voltage is 999 kV and is ranked first.",
            result_refs=("result:sha256:" + "a" * 64,),
            evidence_refs=("evidence:sha256:" + "b" * 64,),
        )
    )

    assert decision.mode == "authority_backed"
    assert decision.assurance == "lineage_verified"
    assert "semantic_verification" not in decision.diagnostic_codes


def test_admission_accepts_successful_read_only_model_observation() -> None:
    decision = PandapowerAnswerAdmissionPolicy().admit(
        AnswerAdmissionInput(
            question="IEEE-39 有哪些母线和线路?",
            answer_output="IEEE-39 包含 39 条母线和 46 条支路。",
            result_refs=(),
            evidence_refs=(),
            observed_capabilities=(
                "environment.describe", "context.open", "model.dataset.query",
            ),
            failed_capabilities=(),
        )
    )

    assert decision.mode == "offline_information"
    assert decision.assurance == "deterministic_information"
    assert "current_model_observation_verified" in decision.diagnostic_codes


@pytest.mark.parametrize("capability", [
    "topology.components.get", "analysis.operation.list", "analysis.operation.describe",
])
def test_admission_accepts_successful_model_and_operation_inspection(capability: str) -> None:
    request = AnswerAdmissionInput(
        question="打开当前模型并显示电网拓扑。",
        answer_output="已读取当前模型的拓扑。",
        result_refs=(), evidence_refs=(), authority_attempted=True,
        observed_capabilities=("context.get", capability, "model.dataset.query"),
    )
    policy = PandapowerAnswerAdmissionPolicy()
    decision = policy.admit(request)
    assert decision.mode == "offline_information"
    assert decision.answer_output == request.answer_output
    assert "current_model_observation_verified" in decision.diagnostic_codes

    from dataclasses import replace
    assert policy.admit(replace(request, failed_capabilities=(capability,))).mode == "limited"
    assert policy.admit(replace(request, observed_capabilities=(
        *request.observed_capabilities, "topology.branch.endpoints.get",
    ))).mode == "limited"
    assert policy.admit(replace(request, observed_capabilities=(
        *request.observed_capabilities, "analysis.powerflow.ac.run",
    ))).mode == "limited"


def test_read_only_observation_covers_published_non_evidence_model_and_catalog_contracts() -> None:
    from pandapower_domain.profile import build_pandapower_profile

    policy = PandapowerAnswerAdmissionPolicy()
    for document in build_pandapower_profile().contract_source.load():
        if (document["availability"] != "published"
                or document["risk"] not in {"catalog", "read_only_model"}
                or document["evidence_required"] is not False
                or document["state_effect"] != "none"):
            continue
        decision = policy.admit(AnswerAdmissionInput(
            question="读取注册模型。", answer_output="已读取。",
            result_refs=(), evidence_refs=(), authority_attempted=True,
            observed_capabilities=(document["id"],),
        ))
        assert decision.mode == "offline_information", document["id"]


def test_admission_does_not_accept_failed_or_analysis_observation_without_lineage() -> None:
    policy = PandapowerAnswerAdmissionPolicy()
    failed = policy.admit(
        AnswerAdmissionInput(
            question="IEEE-39 有哪些母线和线路?",
            answer_output="回答",
            result_refs=(),
            evidence_refs=(),
            observed_capabilities=("model.dataset.query",),
            failed_capabilities=("model.dataset.query",),
        )
    )
    analysis = policy.admit(
        AnswerAdmissionInput(
            question="IEEE-39 有哪些母线和线路?",
            answer_output="回答",
            result_refs=(),
            evidence_refs=(),
            observed_capabilities=("grid_guide_open", "topology.branch.endpoints.get"),
            failed_capabilities=(),
        )
    )

    assert failed.mode == "limited"
    assert analysis.mode == "limited"


def test_admission_rejects_fabricated_inline_sha256_references() -> None:
    policy = PandapowerAnswerAdmissionPolicy()
    admitted_res = "result:sha256:" + "a" * 64
    admitted_ev = "evidence:sha256:" + "b" * 64
    forged_res = "result:sha256:" + "f" * 64
    forged_ev = "evidence:sha256:" + "e" * 64

    clean = policy.admit(AnswerAdmissionInput(
        question="Run powerflow",
        answer_output=f"Solved {admitted_res} ({admitted_ev}).",
        result_refs=(admitted_res,),
        evidence_refs=(admitted_ev,),
    ))
    assert clean.mode == "authority_backed"
    assert clean.assurance == "lineage_verified"

    for bad_answer in (
        f"Solved {admitted_res} and fabricated {forged_res}.",
        f"Checked {forged_ev}.",
    ):
        rejected = policy.admit(AnswerAdmissionInput(
            question="Run powerflow",
            answer_output=bad_answer,
            result_refs=(admitted_res,),
            evidence_refs=(admitted_ev,),
        ))
        assert rejected.mode == "limited"
        assert rejected.assurance == "limited"
        assert rejected.diagnostic_codes == ("unadmitted_inline_reference",)

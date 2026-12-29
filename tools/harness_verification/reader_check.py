"""Build both delivery tables from the same proof-checked Lean program."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("Reader.lean").resolve()
PACKAGES = SPEC.parents[2] / "packages"
SERVER = PACKAGES / "capstone-agent/src/capstone_agent/reader_policy.py"
CLIENT = PACKAGES / "capstone-app/src/readerPolicy.generated.json"
PROGRESS = CLIENT.with_name("progressPolicy.generated.json")
PROOFS = {"noObjectFallback", "failureHidden", "protocolSeparated", "fragmentHidden",
          "checkedDataOnly", "rawIndependent", "rejectedHasNoBriefOrSuccess", "noCompletionUpgrade",
          "partialIndependent", "preserveVerified", "timeoutNeedsProduct", "ordinaryIff",
          "directoryIndependent", "directoryOnly", "checkedPreserved", "noPrematureReply",
          "noUnboundQuantity", "preserveIndependent", "cannotForceWork", "reviewVerified",
          "previousIff", "stagedLimited", "keepOtherResult", "noStagedBytes",
          "scanExact", "mixedClaim", "definitionsOnly", "pendingIff", "savedHintIff", "preserveOtherWork", "ambiguousHint",
          "sameProducts", "nextStepRequired", "nextStepOffered", "progressCanShip", "currentEntryOnly",
          "completionOnly", "partialCanContinue", "clarificationVisible", "numberNeedsReview",
          "noticeCannotConfirm", "assessmentLinks", "unrelatedUnchanged", "qualitativeUnchanged", "boundPreserved",
          "viewExact", "independentBody", "visibleView",
          "commitImpliesAdmitted", "unadmittedAlwaysRejected", "validCommitAccepted",
          "answerOnlyExact", "restrictiveNeverWidens", "defaultEntersAligned", "explicitStandardFallback", "explicitAlignedPreserved",
          "nonCapstoneNeverUpgrades", "nonTextNeverUpgrades",
          "unrelatedCommandBindsNone", "specificNeverBulk", "bulkOverridesSpecific",
          "bindingRequiresExplicitSignal",
          "draftAdvanceBlocksDeliver", "pendingBlocksDeliver", "noBasisBlocksDeliver", "repairGuidanceConsistent",
          "compactLocalOmitsChanges", "nonCompactKeepsChanges", "compactGatewayChangesExact",
          "repairToolOnlyIff", "repairWorkDeliverMatchesSchema", "repairDirectTextIff",
          "silentLocalUsesLocalLoader", "catalogSearchOpensLoader", "publishedGatewayOpensLoader"}
FAULTS = [
    ("commitImpliesAdmitted", "&& admitted && draftOk", "&& draftOk"),
    ("unadmittedAlwaysRejected", "&& admitted && draftOk", "&& draftOk"),
    ("commitImpliesAdmitted", "&& !hasTag && !isMeta", "&& !isMeta"),
    ("commitImpliesAdmitted", "&& !hasTag && !isMeta", "&& !hasTag"),
    ("commitImpliesAdmitted", "&& admitted && draftOk", "&& admitted"),
    ("validCommitAccepted", "then .accept", "then .rejectRetry"),
    ("defaultEntersAligned", "if isCapstone && isText then .aligned else .standard", "if isCapstone && isText then .standard else .standard"),
    ("answerOnlyExact", "if isCapstone && isText then .answer_only", "if isCapstone || isText then .answer_only"),
    ("restrictiveNeverWidens", "then .answer_only else .reject", "then .answer_only else .standard"),
    ("explicitStandardFallback", "| .standard => .standard", "| .standard => .aligned"),
    ("explicitAlignedPreserved", "| .aligned => .aligned", "| .aligned => .standard"),
    ("nonCapstoneNeverUpgrades", "if isCapstone && isText then .aligned", "if isText then .aligned"),
    ("nonTextNeverUpgrades", "if isCapstone && isText then .aligned", "if isCapstone then .aligned"),
    ("unrelatedCommandBindsNone", "else .none", "else .specific"),
    ("specificNeverBulk", "else if hasLiteral || hasResourceId then .specific", "else if hasLiteral || hasResourceId then .bulk"),
    ("bulkOverridesSpecific", "if hasDynamicPrefix || hasInputRoot then .bulk", "if hasInputRoot then .bulk"),
    ("bindingRequiresExplicitSignal", "else if hasLiteral || hasResourceId then .specific", "else if hasLiteral then .specific"),
    ("draftAdvanceBlocksDeliver", "&& !draftAdvance", "&& true"),
    ("pendingBlocksDeliver", "&& !pending", "&& true"),
    ("noBasisBlocksDeliver", "hasBasis && indexed && !pending", "indexed && !pending"),
    ("repairGuidanceConsistent", "hasBasis && indexed && !pending && !draftAdvance", "hasBasis && (indexed || pending) && !draftAdvance"),
    ("compactLocalOmitsChanges", "else if !published then false", "else if !published then true"),
    ("nonCompactKeepsChanges", "if !compact then true", "if !compact then false"),
    ("compactGatewayChangesExact", "else indexed || hasGrants", "else indexed"),
    ("repairToolOnlyIff", "if !hasBasis || draftAdvance then .toolOnly", "if !hasBasis then .toolOnly"),
    ("repairWorkDeliverMatchesSchema", "else if allowWorkDeliver hasBasis indexed pending draftAdvance then .workOrDirectText", "else if hasBasis then .workOrDirectText"),
    ("repairDirectTextIff", "else .directTextOnly", "else .toolOnly"),
    ("silentLocalUsesLocalLoader", "(hasSearch && (published || catalogSearched))", "hasSearch"),
    ("catalogSearchOpensLoader", "(published || catalogSearched)", "published"),
    ("publishedGatewayOpensLoader", "(published || catalogSearched)", "catalogSearched"),
    ("viewExact", "readable && same && fields", "same && fields"),
    ("viewExact", "readable && same && fields", "readable && fields"),
    ("viewExact", "readable && same && fields", "readable && same"),
    ("independentBody", "(body, if admitView", "(projected, if admitView"),
    ("visibleView", "(body == projected) (checks.all id)", "(body == projected) (checks.any id)"),
    ("numberNeedsReview", "measured && ((decimal && !bound) || notice)", "measured && notice"),
    ("noticeCannotConfirm", "measured && ((decimal && !bound) || notice)", "measured && (decimal && !bound)"),
    ("boundPreserved", "decimal && !bound", "decimal"),
    ("assessmentLinks", "then {f with text := note,", "then {f with refs := [], text := note,"),
    ("assessmentLinks", "then {f with text := note,", "then {f with targets := [], text := note,"),
    ("unrelatedUnchanged", "measured && ((decimal && !bound) || notice)", "((decimal && !bound) || notice)"),
    ("qualitativeUnchanged", "measured && ((decimal && !bound) || notice)", "measured"),
    ("sameProducts", "preserved && (!pending || proposed)", "(!pending || proposed)"),
    ("nextStepRequired", "(!pending || proposed)", "true"),
    ("nextStepOffered", "(!proposed || offered)", "true"),
    ("progressCanShip", "preserved && (!pending", "false && (!pending"),
    ("currentEntryOnly", "current && publicText", "current"),
    ("currentEntryOnly", "current && publicText", "publicText"),
    ("completionOnly", "if consistent then .completed else .answered", ".completed"),
    ("partialCanContinue", "| .limited => .resume", "| .limited => .completed"),
    ("clarificationVisible", "| .needsInput => .confirm", "| .needsInput => .answered"),
    ("pendingIff", "!held || !passive", "!passive"),
    ("pendingIff", "!held || !passive", "!held"),
    ("pendingIff", "|| saved == offer", "|| false"),
    ("savedHintIff", "else if offer then .pending else .previous", "else if offer then .pending else .keep"),
    ("scanExact", "| .layout => earlier", "| .layout => false"),
    ("scanExact", "earlier || !independent", "earlier"),
    ("scanExact", "earlier || !independent", "!independent"),
    ("scanExact", "| .value => true", "| .value => earlier"),
    ("failureHidden", "| _, _ => .reject", "| _, _ => .text"),
    ("fragmentHidden", "if pending then .reject else .data", ".data"),
    ("rawIndependent", "⟨extracted, brief, finished⟩", "⟨raw, brief, finished⟩"),
    ("rejectedHasNoBriefOrSuccess", "| .reject => ⟨notice, none, false⟩", "| .reject => ⟨notice, brief, finished⟩"),
    ("partialIndependent", "| .coverage => some notice", "| .coverage => some draft"),
    ("preserveVerified", "if product then .partialReport else .coverage", ".coverage"),
    ("timeoutNeedsProduct", "if product then .timeout else .blocked", ".timeout"),
    ("directoryIndependent", "| .directory => some notice", "| .directory => some draft"),
    ("directoryOnly", "if guidanceOnly then .directory else .ordinary", ".ordinary"),
    ("checkedPreserved", "| m => m", "| _ => .ordinary"),
    ("noPrematureReply", "if prepared then .advance", "if prepared then .review"),
    ("noUnboundQuantity", "if quantity then .bind", "if quantity then .review"),
    ("preserveIndependent", "if quantity then .bind", "if !quantity then .bind"),
    ("cannotForceWork", "!active || evidence", "evidence"),
    ("reviewVerified", "!active || evidence", "!active"),
    ("previousIff", "if current then .previous", "if !current then .previous"),
    ("stagedLimited", "then .previous else .limited", "then .previous else .unchanged"),
    ("keepOtherResult", "!hasBytes || other", "!hasBytes"),
    ("noStagedBytes", "!hasBytes || other", "other"),
]


def routes(lean):
    run = subprocess.run([lean, "--run", str(SPEC)], capture_output=True, text=True, timeout=60)
    if run.returncode or run.stderr:
        raise AssertionError((run.stderr + run.stdout)[:2000])
    values = verify_proofs(run.stdout.splitlines(), "Reader", PROOFS)
    table = {}
    inputs = product(("false", "true"), ("prose", "structured", "internal", "invalid"),
                     ("untouched", "data", "extracted", "failed"))
    for (pending, shape, decoded), line in zip(inputs, values[:32], strict=True):
        channel = line.split()[4]
        visible = "false" if channel == "reject" else "true"
        if channel not in ("text", "data", "projected", "reject") or line != (
            f"{pending} Reader.Shape.{shape} Reader.Decode.{decoded} Reader.Channel.{channel}"
            f" {channel} {visible} {visible}"
        ):
            raise AssertionError(f"Unexpected publication {line}")
        stage = "pending" if pending == "true" else "final"
        table[f"{stage}|{shape}|{decoded}"] = channel
    materials = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[32:48], strict=True):
        tag = line.split()[-2].split(".")[-1]
        body = "coverage" if tag == "directory" else tag
        if tag not in {"ordinary", "measured", "coverage", "partialReport", "timeout", "blocked", "directory"} or line != (
                f"{' '.join(flags)} Reader.Material.{tag} {body}"):
            raise AssertionError(f"Unexpected material route {line}")
        materials[tuple(value == "true" for value in flags)] = tag
    drafts = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[48:64], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"advance", "bind", "review"} or line != f"{' '.join(flags)} Reader.Draft.{tag}":
            raise AssertionError(f"Unexpected draft decision {line}")
        drafts[tuple(value == "true" for value in flags)] = tag
    staging = {}
    for flags, line in zip(product(("false", "true"), repeat=3), values[64:72], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"unchanged", "limited", "previous"} or line != f"{' '.join(flags)} Reader.Staging.{tag}":
            raise AssertionError(f"Unexpected staging decision {line}")
        staging[tuple(value == "true" for value in flags)] = tag
    literals = {}
    labels = ("layout", "definition", "value")
    for (i, b, k), line in zip(product(("false", "true"), ("false", "true"), labels), values[72:84], strict=True):
        prefix = f"{i} {b} Reader.Literal.{k} "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected literal decision {line}")
        literals[i == "true", b == "true", k] = line == prefix + "true"
    hints = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[84:100], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"keep", "previous", "pending"} or line != f"{' '.join(flags)} Reader.Recovery.{tag}":
            raise AssertionError(f"Unexpected recovery decision {line}")
        hints[tuple(value == "true" for value in flags)] = tag
    deliverable, progress = {}, {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[100:116], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected handoff {line}")
        deliverable[tuple(value == "true" for value in flags)] = line == prefix + "true"
    for flags, line in zip(product(("false", "true"), repeat=2), values[116:120], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected progress entry {line}")
        progress["entry|" + "|".join(flags)] = line == prefix + "true"
    statuses = ("complete", "reported", "limited", "needsInput")
    for (valid, status), line in zip(product(("false", "true"), statuses), values[120:128], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"completed", "answered", "resume", "confirm"} or line != (
                f"{valid} Reader.Status.{status} Reader.Display.{tag}"):
            raise AssertionError(f"Unexpected progress label {line}")
        key = "needs_input" if status == "needsInput" else status
        progress[f"{valid}|{key}"] = tag
    assessments = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[128:144], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected assessment decision {line}")
        assessments[tuple(value == "true" for value in flags)] = line == prefix + "true"
    views = {}
    for flags, line in zip(product(("false", "true"), repeat=3), values[144:152], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected view decision {line}")
        views[tuple(value == "true" for value in flags)] = line == prefix + "true"
    commits = {}
    for flags, line in zip(product(("false", "true"), repeat=5), values[152:184], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"accept", "rejectRetry"} or line != f"{' '.join(flags)} Reader.CommitDecision.{tag}":
            raise AssertionError(f"Unexpected commit gate decision {line}")
        commits[tuple(value == "true" for value in flags)] = tag
    entries = {}
    for (c, t, req), line in zip(product(("false", "true"), ("false", "true"), ("omitted", "aligned", "standard", "answer_only")), values[184:200], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"aligned", "standard", "answer_only", "reject"} or line != f"{c} {t} Reader.RequestedMode.{req} Reader.AdmittedMode.{tag}":
            raise AssertionError(f"Unexpected entry mode decision {line}")
        entries[(c == "true", t == "true", req)] = tag
    mat_bindings = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[200:216], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"none", "specific", "bulk"} or line != f"{' '.join(flags)} Reader.MaterialBindMode.{tag}":
            raise AssertionError(f"Unexpected material binding decision {line}")
        mat_bindings[tuple(value == "true" for value in flags)] = tag
    work_deliver = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[216:232], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected work deliver decision {line}")
        work_deliver[tuple(value == "true" for value in flags)] = line == prefix + "true"
    work_changes = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[232:248], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected work changes decision {line}")
        work_changes[tuple(value == "true" for value in flags)] = line == prefix + "true"
    repair_routes = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[248:264], strict=True):
        tag = line.split(".")[-1]
        if tag not in {"toolOnly", "directTextOnly", "workOrDirectText"} or line != f"{' '.join(flags)} Reader.RepairRoute.{tag}":
            raise AssertionError(f"Unexpected repair route decision {line}")
        repair_routes[tuple(value == "true" for value in flags)] = tag
    open_loader = {}
    for flags, line in zip(product(("false", "true"), repeat=4), values[264:], strict=True):
        prefix = " ".join(flags) + " "
        if line not in (prefix + "true", prefix + "false"):
            raise AssertionError(f"Unexpected open tool loader decision {line}")
        open_loader[tuple(value == "true" for value in flags)] = line == prefix + "true"
    return table, materials, drafts, staging, literals, hints, deliverable, progress, assessments, views, commits, entries, mat_bindings, work_deliver, work_changes, repair_routes, open_loader


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate both checked-in tables.")
    args = parser.parse_args()
    lean = lean_binary()
    source = checked_source(SPEC)
    table, materials, drafts, staging, literals, hints, deliverable, progress, assessments, views, commits, entries, mat_bindings, work_deliver, work_changes, repair_routes, open_loader = routes(lean)
    reject_mutations(lean, source, FAULTS, "Reader")
    data = json.dumps(table, indent=4) + "\n"
    py = '"""Generated from Reader.lean by reader_check.py --write."""\n\nROUTES = ' + data
    py += "\n# Main request timeout, checked product, missing coverage, guidance only.\nMATERIAL_ROUTES = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in materials.items()) + "}\n"
    py += "\n# Active input, usable evidence, prepared input, quantitative draft.\nDRAFT_ROUTES = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in drafts.items()) + "}\n"
    py += "\n# Staged bytes, other work, single current predecessor on the same input.\nSTAGING_ROUTES = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in staging.items()) + "}\n"
    py += "\n# Independent explanation, earlier unsupported literal, role of current digit.\nNEEDS_BASIS = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in literals.items()) + "}\n"
    py += "\n# Held, passive, saved result, pending choice. This table grants no execution.\nRECOVERY_HINTS = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in hints.items()) + "}\n"
    py += "\n# Preserved products, pending work, proposed step, offered step.\nDELIVERABLE = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in deliverable.items()) + "}\n"
    py += "\n# Measurement basis, decimal, exact field binding, review notice.\nREVIEW_NUMBER = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in assessments.items()) + "}\n"
    py += "\n# Readable body, identical projection, every field admitted.\nADMIT_VIEW = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in views.items()) + "}\n"
    py += "\n# Non-empty body, protocol tag present, metadata-only JSON, presentation admitted, draft check passed.\nCOMMIT_GATE = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in commits.items()) + "}\n"
    py += "\n# Capstone runtime, plain text input, requested work_mode (omitted/aligned/standard/answer_only).\nENTRY_MODE = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in entries.items()) + "}\n"
    py += "\n# Explicit variable, explicit resource id, dynamic CAPSTONE_INPUT_ prefix, task resources root.\nMATERIAL_BINDING_ROUTES = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in mat_bindings.items()) + "}\n"
    py += "\n# Has basis, indexed observations, pending reads, draft=='advance'.\nALLOW_WORK_DELIVER = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in work_deliver.items()) + "}\n"
    py += "\n# Compact mode, published gateway, has grants, indexed observations.\nALLOW_WORK_CHANGES = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in work_changes.items()) + "}\n"
    py += "\n# Has basis, indexed observations, pending reads, draft=='advance'.\nREPAIR_ROUTES = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in repair_routes.items()) + "}\n"
    py += "\n# Compact mode, agent_tool_search active, gateway published, catalog searched.\nALLOW_OPEN_TOOL_LOADER = {\n"
    py += "".join(f"    {key!r}: {tag!r},\n" for key, tag in open_loader.items()) + "}\n"
    for path, body in ((CLIENT, data), (PROGRESS, json.dumps(progress, indent=4) + "\n"), (SERVER, py)):
        if args.write:
            path.write_text(body)
        if path.read_text() != body:
            raise AssertionError(f"Stale delivery policy {path.name}. Run reader_check.py --write.")
    print(f"Lean verified {len(PROOFS)} publication theorems. Server and App match {len(table)} routes. "
          f"Server matches {len(materials)} material, {len(drafts)} draft, {len(staging)} staging, "
          f"{len(literals)} literal, {len(hints)} recovery and {len(deliverable)} handoff decisions. "
          f"Server matches {len(assessments)} assessment, {len(views)} view, {len(commits)} commit-gate, "
          f"{len(entries)} entry-mode, {len(mat_bindings)} material-binding, {len(work_deliver)} work-deliver, "
          f"{len(work_changes)} work-changes, {len(repair_routes)} repair-route and {len(open_loader)} open-loader decisions. App matches {len(progress)} progress decisions.")


if __name__ == "__main__":
    main()

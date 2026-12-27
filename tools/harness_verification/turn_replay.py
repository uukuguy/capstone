"""Check that production guards reject the actual bad steps found by TLC."""
import asyncio

from capstone_agent.instance_access import SourceGate, source_route
from capstone_agent.turn_policy import answer_admitted, can_follow, can_repeat, knowledge_route


async def stalled_read():
    from capstone_agent.data_gateway_mcp import GatewayError
    now = 0
    gate = SourceGate(clock=lambda: now)
    calls = 0

    async def never_finishes():
        nonlocal calls
        calls += 1
        await asyncio.Future()

    try:
        # Same cancellation boundary as both MCP transports. Expire at the
        # first suspension, without depending on wall time or a real service.
        async with asyncio.timeout(0):
            await gate.run("offline", never_finishes)
    except TimeoutError:
        pass
    else:
        raise AssertionError("stalled operation did not time out")
    assert calls == 1

    async def forbidden():
        raise AssertionError("timed-out read was replayed during cooldown")

    try:
        await gate.run("offline", forbidden)
    except GatewayError as error:
        assert error.source_limit == {"reason": "cooldown", "retry_after_seconds": 30}
    else:
        raise AssertionError("timeout did not protect the source")
    assert calls == 1
    now = 30

    async def fresh():
        return {"status": "ok"}

    assert await gate.run("offline", fresh) == {"status": "ok"}


def compare_turn(counterexamples):
    for fault, trace in counterexamples.items():
        pre, post = trace[-2:]
        if fault == "stuck":
            assert post["phase"] == "reading"
            asyncio.run(stalled_read())
        elif fault == "answer_granted":
            assert pre["phase"] == "start" and post["grant"]
            assert not answer_admitted(post["mode"] == "answer", True, not post["grant"], False, False)
        elif fault in ("prior_on_answer", "prior_on_work"):
            assert not pre["loaded"] and post["loaded"]
            assert pre["phase"] == "decide"
            expected = "skip" if fault == "prior_on_answer" else "defer"
            assert knowledge_route(pre["mode"] == "work", True, True, pre["grant"]) == expected
        elif fault in ("overlap", "during_cooldown"):
            assert post["phase"] == "reading" and post["sends"] == pre["sends"] + 1
            route = source_route(True, pre["peer"] == "busy", pre["cooled"])
            assert route == ("in_flight" if fault == "overlap" else "cooldown")
        else:
            assert pre["phase"] == "observed" and post["phase"] == "dispatch"
            assert post["follow"] in ("chosen", "auto")
            receipt = pre["receipt"]
            if fault in ("repeat_live", "repeat_unknown"):
                assert receipt in ("same", "unknown")
                unknown = receipt == "unknown"
                assert not can_repeat(unknown, False, not unknown, True, False)
            else:
                assert fault in {"auto_review", "auto_many", "ignore_stop", "invent"}
                assert not can_follow(True, receipt == "stop", receipt != "missing",
                                      post["follow"] == "auto", receipt == "review", receipt != "many")
    print(f"Turn runtime rejected {len(counterexamples)} TLC counterexamples.")


def compare_conversation(counterexamples):
    """Replay each bad boundary against the production entry, rendezvous or delivery guard."""
    from threading import Event
    from types import SimpleNamespace

    from capstone_agent.conversation_entry import _Completion
    from capstone_agent.general_pi_server import GeneralPiHost

    for fault, trace in counterexamples.items():
        pre, post = trace[-2:]
        if fault == "interpret_text":
            assert pre["first"] == "text" and post["phase"] == "tools"
            frame = _Completion(lambda _: None)
            frame.feed({"choices": [{"message": {"content": '{"name":"agent_open_tools"}'}, "finish_reason": "stop"}]})
            assert frame.finish(None).search is None
        elif fault == "foreign_member":
            assert pre["first"] == "mixed" and post["phase"] == "tools"
            frame = _Completion(lambda _: None)
            calls = [{"index": i, "id": f"call{i}", "type": "function",
                      "function": {"name": name, "arguments": '{"query":"inspect"}'}}
                     for i, name in enumerate(("agent_open_tools", "execute"))]
            try:
                frame.feed({"choices": [{"delta": {"tool_calls": calls}, "finish_reason": "tool_calls"}]})
                frame.finish(None)
            except ValueError:
                continue
            raise AssertionError("Mixed catalog batch opened a workspace")
        elif fault in {"unsolicited", "expired", "duplicate"}:
            assert post["openings"] == pre["openings"] + 1
            mirror = SimpleNamespace(ready=Event(), requested=Event())
            if pre["asked"]:
                mirror.requested.set()
            if pre["openings"]:
                mirror.ready.set()
            authority = SimpleNamespace(active=lambda: not pre["revoked"])
            item = {"status": "running", "cancel": Event(), "execution_authority": authority}
            assert not GeneralPiHost._pending_research(item, mirror)
        else:
            assert fault == "early" and not pre["returned"] and post["published"]
            # No committed terminal checkpoint. Ordinary text cannot stand in for one.
            from capstone_agent.native_product_roles import graph_delivery_presentation
            assert graph_delivery_presentation({"state": None}, task_id="task", attempt_id="attempt",
                binding={}, expected_delivery={"summary": "unverified"}) is None
    print(f"Conversation guards rejected {len(counterexamples)} counterexamples.")

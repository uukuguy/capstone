from deploy.demo_local_state import verify_build


def test_build_receipt_checks_repository_revision():
    build = {
        "repositoryRevision": "checkout",
        "revision": "app-source",
        "dirty": False,
        "environment": "local-demo",
    }
    assert verify_build(build, "checkout", True)
    assert not verify_build(build, "app-source", True)
    assert not verify_build({**build, "dirty": True}, "checkout", True)
    assert not verify_build({**build, "environment": "local-dev"}, "checkout", True)


def test_legacy_build_receipt():
    assert verify_build({"revision": "checkout", "dirty": False}, "checkout", False)


def test_pin_defaults_use_non_overwriting_import(tmp_path, monkeypatch):
    import io
    import json

    from deploy import demo_local_state

    pins = tmp_path / "pins.json"
    pins.write_text('["thr_demo"]')
    env = tmp_path / "demo.env"
    env.write_text("CAPSTONE_OPERATOR_TOKEN=test-operator\n")

    def respond(request, timeout):
        assert request.full_url == "http://localhost/api/v1/workspace/session-pins"
        assert request.method == "PUT"
        assert json.loads(request.data) == {"import": ["thr_demo"]}
        return io.BytesIO(b'{"schema":"capstone-session-pins/1"}')

    monkeypatch.setattr(demo_local_state, "urlopen", respond)
    demo_local_state.restore_pins(pins, env, "http://localhost")

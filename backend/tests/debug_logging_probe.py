"""Run by test_hardening_transport.py with ANTHROPIC_LOG=debug. Fake keys and a local server only."""

import io
import json
import logging
import sys
from pathlib import Path

LOCAL = {"127.0.0.1", "::1", "localhost"}


def guard(event, args):  # this process is not covered by the parent's protections
    if event == "socket.getaddrinfo" and args[0] not in LOCAL | {None, b"127.0.0.1"}:
        raise OSError("blocked non-local lookup")
    if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] not in LOCAL:
        raise OSError("blocked non-local connection")


sys.addaudithook(guard)
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]
scenario, folder = sys.argv[1], Path(sys.argv[2])
output = io.StringIO()
logging.basicConfig(stream=output, level=logging.DEBUG, force=True)

from fake_server import FakeServer, echo_error  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services import ai_providers  # noqa: E402

KEY = "sk-ant-CANARY-debug-first\nCANARY-debug-second" if scenario == "malformed key" else "sk-ant-CANARY-debug-1"
MARKERS = ["CANARY", "ZZPROJECT", "ZZQUESTION", "ZZMESSAGE", "ZZTOPIC"]
errors = io.StringIO()
real_stderr, sys.stderr = sys.stderr, errors

with FakeServer(echo_error(401)) as server:
    url, port = server.url, server.port
    if scenario == "cannot connect":
        url, port = "http://127.0.0.1:9", 9  # nothing listens here
    ai_providers.ANTHROPIC_API_URL = url
    ai_providers._ALLOWED_DESTINATION = ("http", "127.0.0.1", port)
    ai_providers.PROVIDER_REVIEW = "tests only"  # the only provider here is the local fake server
    app = create_app(Settings(_env_file=None, data_dir=folder, labmate_live_ai=True, ai_provider="anthropic",
                              anthropic_api_key=KEY, llm_api_key="",
                              llm_timeout_seconds=5, allowed_hosts="localhost"))
    if app.state.ai.provider:
        app.state.ai.require_consent = False
        app.state.ai.allow_result_text = True  # so that project text really is sent to the local server
    with TestClient(app, base_url="http://localhost") as client:
        project = client.post("/api/projects", json={"title": "ZZPROJECT", "research_question": "ZZQUESTION?"}).json()
        replies = [
            client.post("/api/ai/test"),
            client.post(f"/api/projects/{project['id']}/assistant", json={"message": "ZZMESSAGE"}),
            client.post(f"/api/projects/{project['id']}/experiments",
                        json={"topic": "ZZTOPIC", "research_question": "abc?"}),
        ]
    app.state.engine.dispose()
    logged = output.getvalue() + errors.getvalue()

    # control: without the silencing, the SDK's debug logging really does record request text
    logger = logging.getLogger("anthropic")
    logger.handlers, logger.propagate = [], True
    logger.setLevel(logging.DEBUG)
    control = io.StringIO()
    handler = logging.StreamHandler(control)
    logging.getLogger().addHandler(handler)
    ai_providers.ANTHROPIC_API_URL = server.url
    ai_providers._ALLOWED_DESTINATION = ("http", "127.0.0.1", server.port)
    try:
        ai_providers.AnthropicProvider("sk-ant-CONTROL-000", "claude-opus-5-5", 5, max_retries=0).complete_json(
            "s", [{"role": "user", "content": "ZZCONTROL"}], __import__("app.services.ai_schemas").services.ai_schemas.AssistantReply)
    except ai_providers.ProviderError:
        pass

sys.stderr = real_stderr
responses = "".join(r.text for r in replies)
# project text belongs in some responses (the offline fallback), so responses are checked for keys only
leaked = [m for m in MARKERS if m in logged] + (["key in a response"] if "CANARY" in responses else [])
print(json.dumps({"scenario": scenario, "leaked": leaked, "control_logs_when_not_silenced": "ZZCONTROL" in control.getvalue()}))

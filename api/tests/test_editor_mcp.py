"""The DecaLove MCP endpoint, driven the way an MCP client drives it."""

import pytest

API = "/api/v1/editor"


def mcp_path(http, project_id):
    token = http.post(f"{API}/projects/{project_id}/mcp-token").json()["token"]
    assert token and project_id not in token
    return f"{API}/mcp/{token}"


class Client:
    def __init__(self, http, project_id):
        self.http, self.path, self.session, self.next_id = http, mcp_path(http, project_id), None, 0

    def rpc(self, method, params=None, *, notify=False, headers=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self.next_id += 1
            message["id"] = self.next_id
        sent = {"Accept": "application/json, text/event-stream", **(headers or {})}
        if self.session:
            sent["Mcp-Session-Id"] = self.session
        return self.http.post(self.path, json=message, headers=sent)

    def connect(self, name="test-agent"):
        response = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": name, "version": "1"}})
        self.session = response.headers["mcp-session-id"]
        assert self.rpc("notifications/initialized", notify=True).status_code == 202
        return response.json()["result"]

    def call(self, name, arguments=None):
        response = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        assert response.status_code == 200, response.text
        return response.json()["result"]


def project(http, template="traditional", permission="suggest"):
    created = http.post(f"{API}/projects", json={"template": template}).json()
    if permission != "suggest":
        data = created["data"]
        data["settings"]["agentPermission"] = permission
        http.put(f"{API}/projects/{created['id']}", json={"revision": 0, "data": data})
    return created["id"]


def test_initialize_negotiates_and_lists_tools_with_hints(client):
    mcp = Client(client, project(client))
    result = mcp.connect()
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "decalove-editor"
    assert "suggest permission" in result["instructions"]
    assert mcp.rpc("ping").json()["result"] == {}
    tools = {tool["name"]: tool for tool in mcp.rpc("tools/list").json()["result"]["tools"]}
    assert {"project_get_info", "scene_create", "dialogue_create", "choice_connect", "project_import_script"} <= set(tools)
    assert all("." not in name for name in tools)
    assert tools["scene_list"]["annotations"]["readOnlyHint"] is True
    assert tools["scene_delete"]["annotations"]["destructiveHint"] is True
    assert tools["scene_create"]["inputSchema"]["type"] == "object"
    unknown = mcp.rpc("initialize", {"protocolVersion": "1999-01-01"}).json()["result"]
    assert unknown["protocolVersion"] in ("2025-06-18", "2025-11-25")


def test_suggest_mode_collects_a_proposal_and_reads_show_the_draft(client):
    pid = project(client)
    mcp = Client(client, pid)
    mcp.connect("claude-code")
    created = mcp.call("scene_create", {"name": "Rainy Night", "events": [
        {"type": "dialogue", "speaker": "Hana", "text": "You're soaked."}]})
    assert created["isError"] is False
    body = created["structuredContent"]
    assert body["status"] == "proposed" and body["result"]["scene_id"] == "rainy_night"
    linked = mcp.call("scene_update", {"scene_id": "rooftop", "next": "rainy_night"})["structuredContent"]
    assert linked["proposal_id"] == body["proposal_id"]
    # The project itself is unchanged until the author applies the proposal...
    stored = client.get(f"{API}/projects/{pid}").json()
    assert "rainy_night" not in {s["id"] for s in stored["data"]["scenes"]}
    # ...but the agent reads its own pending work.
    listed = mcp.call("scene_list")["structuredContent"]
    assert "rainy_night" in {s["id"] for s in listed["scenes"]} and "draft" in listed

    pending = client.get(f"{API}/projects/{pid}/proposals").json()["proposals"]
    assert len(pending) == 1 and pending[0]["actor"] == "claude-code (MCP)" and len(pending[0]["ops"]) == 2
    applied = client.post(f"{API}/projects/{pid}/proposals/{pending[0]['id']}/apply",
                          json={"revision": stored["revision"]})
    assert applied.status_code == 200, applied.text
    assert "rainy_night" in {s["id"] for s in applied.json()["data"]["scenes"]}
    activity = client.get(f"{API}/projects/{pid}/activity").json()["activity"]
    assert any(row["action"] == "scene_create" and row["status"] == "proposed" for row in activity)
    assert any(row["action"] == "connect" for row in activity)


def test_tool_failures_are_results_the_agent_can_read(client):
    mcp = Client(client, project(client))
    mcp.connect()
    bad = mcp.call("dialogue_create", {"scene_id": "nowhere", "lines": [{"text": "hi"}]})
    assert bad["isError"] is True and "No scene" in bad["structuredContent"]["error"]
    invalid = mcp.call("scene_get", {"wrong": 1})
    assert invalid["isError"] is True and "Invalid arguments" in invalid["structuredContent"]["error"]
    unknown = mcp.rpc("tools/call", {"name": "format_disk", "arguments": {}}).json()
    assert unknown["error"]["code"] == -32602
    assert mcp.rpc("no/such/method").json()["error"]["code"] == -32601


def test_edit_mode_applies_records_history_and_can_be_reverted(client):
    pid = project(client, permission="edit")
    mcp = Client(client, pid)
    assert "apply immediately" in mcp.connect()["instructions"]
    result = mcp.call("dialogue_create", {"scene_id": "classroom", "lines": [{"speaker": "Hana", "text": "Bell!"}]})
    body = result["structuredContent"]
    assert body["status"] == "applied"
    stored = client.get(f"{API}/projects/{pid}").json()
    assert stored["data"]["scenes"][1]["events"][-1]["text"] == "Bell!"
    assert stored["updatedBy"] == "test-agent (MCP)"
    # Settings need Full permission: in Edit mode they become a suggestion.
    retitle = mcp.call("project_update", {"title": "Renamed"})["structuredContent"]
    assert retitle["status"] == "proposed"
    history = client.get(f"{API}/projects/{pid}/history").json()["history"]
    assert history[0]["id"] == body["history_id"] and history[0]["lines"]
    detail = client.get(f"{API}/projects/{pid}/history/{body['history_id']}").json()
    assert detail["diff"]["counts"]["dialogueAdded"] == 1
    reverted = client.post(f"{API}/projects/{pid}/history/{body['history_id']}/revert",
                           json={"revision": stored["revision"], "latest_only": True})
    assert reverted.status_code == 200, reverted.text
    assert all(event.get("text") != "Bell!" for event in reverted.json()["data"]["scenes"][1]["events"])
    again = client.post(f"{API}/projects/{pid}/history/{body['history_id']}/revert",
                        json={"revision": reverted.json()["revision"]})
    assert again.status_code == 409


def test_read_mode_hides_and_refuses_changes(client):
    pid = project(client, permission="read")
    mcp = Client(client, pid)
    mcp.connect()
    names = {tool["name"] for tool in mcp.rpc("tools/list").json()["result"]["tools"]}
    assert "scene_create" not in names and "scene_list" in names
    refused = mcp.call("scene_create", {"name": "Sneaky"})
    assert refused["isError"] is True and "read only" in refused["structuredContent"]["error"]


def test_resources_guide_and_script(client):
    mcp = Client(client, project(client, "mystery"))
    mcp.connect()
    uris = {r["uri"] for r in mcp.rpc("resources/list").json()["result"]["resources"]}
    assert uris == {"decalove://guide", "decalove://project/summary", "decalove://project/script"}
    guide = mcp.rpc("resources/read", {"uri": "decalove://guide"}).json()["result"]["contents"][0]["text"]
    assert "DecaLove Script" in guide
    script = mcp.rpc("resources/read", {"uri": "decalove://project/script"}).json()["result"]["contents"][0]["text"]
    assert "## Hallway" in script
    assert mcp.rpc("resources/read", {"uri": "file:///etc/passwd"}).json()["error"]["code"] == -32002


def test_agents_get_a_revocable_address_that_is_not_the_project_link(client):
    pid = project(client, permission="read")
    assert client.get(f"{API}/projects/{pid}/mcp-token").json()["token"] is None
    mcp = Client(client, pid)
    result = mcp.connect()
    assert pid not in mcp.path and pid not in str(result)
    script = mcp.rpc("resources/read", {"uri": "decalove://project/summary"}).json()
    assert pid not in str(script)
    # The project id is no longer an MCP address, and the token is not a project id.
    assert client.post(f"{API}/projects/{pid}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code in (404, 405)
    token = mcp.path.rsplit("/", 1)[1]
    assert client.put(f"{API}/projects/{token}", json={"revision": 0, "data": {}}).status_code == 422
    assert client.get(f"{API}/projects/{pid}/mcp-token").json()["token"] == token
    # Rotating cuts the old address off; revoking cuts every address off.
    fresh = client.post(f"{API}/projects/{pid}/mcp-token").json()["token"]
    assert fresh != token
    assert mcp.rpc("ping").status_code == 404
    assert client.post(f"{API}/mcp/{fresh}", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200
    assert client.delete(f"{API}/projects/{pid}/mcp-token").json()["token"] is None
    assert client.post(f"{API}/mcp/{fresh}", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 404
    assert client.post(f"{API}/mcp/not-a-token", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 404


def test_transport_rules(client, monkeypatch):
    pid = project(client)
    path = mcp_path(client, pid)
    assert client.get(path).status_code == 405
    assert client.delete(path).status_code == 204
    assert client.post(path, content=b"{oops").json()["error"]["code"] == -32700
    assert client.post(path, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    from app.config import settings

    monkeypatch.setattr(settings, "CORS_ORIGINS", ["https://love.example"])
    assert client.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200
    monkeypatch.setattr(settings, "EDITOR_MCP_ENABLED", False)
    assert client.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 404


@pytest.mark.parametrize("permission", ["suggest", "edit", "full"])
def test_import_script_tool_writes_a_whole_scene_in_one_call(client, permission):
    pid = project(client, "blank", permission=permission)
    mcp = Client(client, pid)
    mcp.connect()
    result = mcp.call("project_import_script", {"script": "## Library\n[bg library]\nMika: Shh!\n? Respond\n"
                                                          "* Whisper -> Library {quiet += 1}\n* Leave\n"})
    assert result["isError"] is False, result
    preview = mcp.call("project_preview", {"scene_id": "library", "max_lines": 10})["structuredContent"]
    assert any("Mika: Shh!" in line for line in preview["lines"])

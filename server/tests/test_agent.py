"""/agent/chat auth + streaming contract, SSE encoding and tool wiring, with no network or LLM."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

import bot
import models

USER = {"username": "ada", "email": "ada@example.com", "first_name": "Ada", "last_name": "L",
        "password": "test-password", "role": "guest"}


def _auth(client):
    client.post("/auth/", json=USER)
    token = client.post("/auth/token", data={"username": "ada", "password": "test-password"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_agent_requires_auth(client):
    assert client.post("/agent/chat", json={"message": "hi"}).status_code == 401


def test_agent_rejects_empty_message(client):
    assert client.post("/agent/chat", json={"message": ""}, headers=_auth(client)).status_code == 422


def test_agent_streams_events_for_authenticated_user(client, db_session):
    headers = _auth(client)
    seen = {}

    async def fake_stream(message, user_data, checkpoint_id):
        seen.update(message=message, user=user_data, thread=checkpoint_id)
        yield bot.sse({"type": "content", "content": "hello"})

    with patch("routers.agent.generate_chat_responses", fake_stream):
        resp = client.post("/agent/chat", json={"message": "hi"}, headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert json.loads(resp.text.removeprefix("data: ")) == {"type": "content", "content": "hello"}
    user = db_session.query(models.Users).one()
    assert seen["thread"] == user.id == seen["user"]["id"]


def test_sse_is_valid_json_for_hostile_text():
    text = 'it\'s "quoted"\nnew line \\ backslash {"x": 1}'
    line = bot.sse({"type": "content", "content": text})
    assert line.startswith("data: ") and line.endswith("\n\n")
    assert json.loads(line[6:])["content"] == text


def test_serialise_rejects_non_ai_chunk():
    with pytest.raises(TypeError):
        bot.serialise_ai_message_chunk("plain string")
    assert bot.serialise_ai_message_chunk(AIMessage(content="x")) == "x"


def test_tools_router_routes_on_tool_calls():
    import asyncio

    from langgraph.graph import END

    with_calls = AIMessage(content="", tool_calls=[{"name": "search_places", "args": {"query": "q"}, "id": "1"}])
    assert asyncio.run(bot.tools_router({"messages": [with_calls]})) == "tool_node"
    assert asyncio.run(bot.tools_router({"messages": [AIMessage(content="done")]})) == END


def _http_response(status=200, json_body=None, text=""):
    resp = MagicMock(status_code=status, text=text)
    resp.json.return_value = json_body
    resp.raise_for_status = MagicMock()
    return resp


def _mock_client(search_resp, booking_resp=None):
    client = MagicMock()
    client.get = AsyncMock(return_value=search_resp)
    client.post = AsyncMock(return_value=booking_resp)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm, client


def _run_booking_tool(cm, location="Delhi", user_id="u1", check_in="2099-01-05"):
    import asyncio

    with patch("bot.httpx.AsyncClient", return_value=cm):
        out = asyncio.run(bot.book_best_hotel.ainvoke({"location": location, "check_in_date": check_in}, config={"configurable": {"user_id": user_id}}))
    return json.loads(out)


def test_booking_tool_success_uses_internal_key():
    hotels = [{"service": {"id": 7, "name": "Grand", "price": 100.0}, "score": 1}]
    booking = _http_response(200, {"payu_payload": {"hash": "h"}})
    cm, client = _mock_client(_http_response(200, hotels), booking)
    result = _run_booking_tool(cm)
    assert result["status"] == "success" and result["hotel_name"] == "Grand"
    assert result["payu_payload"] == {"hash": "h"}
    assert "X-Internal-Key" in client.post.call_args.kwargs["headers"]
    assert client.post.call_args.kwargs["json"]["service_id"] == 7
    assert client.post.call_args.kwargs["json"]["booking_datetime"] == "2099-01-05T14:00:00"
    assert client.get.call_args.kwargs["params"]["location"] == "Delhi"


def test_booking_tool_no_hotels_and_api_error():
    cm, _ = _mock_client(_http_response(200, []))
    assert _run_booking_tool(cm)["status"] == "error"
    hotels = [{"service": {"id": 7, "name": "Grand", "price": 100.0}}]
    cm, _ = _mock_client(_http_response(200, hotels), _http_response(400, text="slot taken"))
    result = _run_booking_tool(cm)
    assert result["status"] == "error" and "400" in result["message"]


def test_booking_tool_refuses_to_guess_or_backdate():
    for check_in in ("tomorrow", "2000-01-01"):
        cm, client = _mock_client(_http_response(200, []))
        assert _run_booking_tool(cm, check_in=check_in)["status"] == "error"
        client.post.assert_not_called()


def test_unknown_tool_call_still_gets_a_reply():
    import asyncio

    msg = AIMessage(content="", tool_calls=[{"name": "does_not_exist", "args": {}, "id": "call-1"}])
    out = asyncio.run(bot.tool_node({"messages": [msg], "user_data": {"id": "u1"}}, {}))
    assert out["messages"][0].tool_call_id == "call-1"

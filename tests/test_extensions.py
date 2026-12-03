import copy
import json

import httpx
import pytest

from saolei_api import (
    APIError,
    AreaResponse,
    AsyncClient,
    AuthenticationError,
    BVResponse,
    Client,
    FollowListResponse,
    LoginResponse,
    MeResponse,
    MessagesResponse,
    MutationResponse,
    RankResponse,
    RateLimitError,
    ResponseError,
    SendMessageResponse,
    STNBResponse,
    TransportError,
    UserSearchResponse,
    VideoInfoResponse,
    VideoListResponse,
)


@pytest.mark.parametrize(
    "fixture,model",
    [
        ("user_search", UserSearchResponse),
        ("ranking_rank", RankResponse),
        ("ranking_bv", BVResponse),
        ("ranking_stnb", STNBResponse),
        ("ranking_area", AreaResponse),
        ("login", LoginResponse),
        ("me", MeResponse),
        ("follow", MutationResponse),
        ("unfollow", MutationResponse),
        ("follow_list", FollowListResponse),
        ("fan_list", FollowListResponse),
        ("messages", MessagesResponse),
        ("send_message", SendMessageResponse),
    ],
)
def test_new_response_fixtures_round_trip(payloads, fixture, model):
    result = model.model_validate(payloads[fixture])
    assert result.model_dump(by_alias=True) == payloads[fixture]
    assert model.model_validate_json(result.model_dump_json(by_alias=True)) == result


@pytest.mark.parametrize("hash2", [None, "c0d35aba222133f32b3d9468", "a" * 32])
def test_hash2_raw_values_and_legacy_omission(payloads, hash2):
    payload = copy.deepcopy(payloads["video_info"])
    payload["items"][0]["hash2"] = hash2
    result = VideoInfoResponse.model_validate(payload)
    assert result.items[0].hash2 == hash2
    assert result.model_dump(by_alias=True)["items"][0]["hash2"] == hash2
    payload["items"][0].pop("hash2")
    assert VideoInfoResponse.model_validate(payload).items[0].hash2 is None


def test_list_hash2_and_new_user_avatar_fields(payloads):
    assert VideoListResponse.model_validate(payloads["video_list"]).items[0].hash2 is not None
    from saolei_api import UserInfoResponse, UserListResponse

    for endpoint, model in [("user_info", UserInfoResponse), ("user_list", UserListResponse)]:
        value = copy.deepcopy(payloads[endpoint])
        assert model.model_validate(value).users[0].avatar_url.endswith("/1.jpg")
        value["users"][0].pop("avatarUrl")
        assert model.model_validate(value).users[0].avatar_url is None


async def test_user_search_defaults_and_limit(api, payloads):
    api.responses.extend(httpx.Response(200, json=payloads["user_search"]) for _ in range(2))
    result = await api.call("user_search", "张")
    assert result.users[0].id == 1
    assert dict(api.requests[0].url.params) == {"keyword": "张", "limit": "10"}
    await api.call("user_search", "1", limit=20)
    assert dict(api.requests[1].url.params) == {"keyword": "1", "limit": "20"}


@pytest.mark.parametrize(
    "keyword,limit,error",
    [
        ("", 10, ValueError),
        (" ", 10, ValueError),
        ("雷" * 13, 10, ValueError),
        (None, 10, TypeError),
        ("雷", 0, ValueError),
        ("雷", 21, ValueError),
        ("雷", True, TypeError),
    ],
)
async def test_invalid_user_search_never_sends(api, keyword, limit, error):
    with pytest.raises(error):
        await api.call("user_search", keyword, limit=limit)
    assert not api.requests


@pytest.mark.parametrize(
    "view,model",
    [
        ("rank", RankResponse),
        ("bv", BVResponse),
        ("stnb", STNBResponse),
        ("area", AreaResponse),
    ],
)
async def test_ranking_view_selects_typed_rows(api, payloads, view, model):
    api.responses.append(httpx.Response(200, json=payloads[f"ranking_{view}"]))
    response = await api.call("ranking", view=view)
    assert isinstance(response, model)
    assert response.model_dump(by_alias=True) == payloads[f"ranking_{view}"]
    assert dict(api.requests[0].url.params) == {"view": view, "size": "20"}


async def test_ranking_query_serialization(api, payloads):
    api.responses.append(httpx.Response(200, json=payloads["ranking_rank"]))
    await api.call(
        "ranking", view="rank", order="beg_3bvs", cursor=2, size=100, nf=True, area="陕西"
    )
    assert dict(api.requests[0].url.params) == {
        "view": "rank",
        "order": "beg_3bvs",
        "cursor": "2",
        "size": "100",
        "nf": "1",
        "area": "陕西",
    }


@pytest.mark.parametrize(
    "kwargs,error",
    [
        ({"view": "world"}, ValueError),
        ({"view": "bv", "order": "sum_time"}, ValueError),
        ({"view": "area", "nf": True}, ValueError),
        ({"view": "bv", "area": "陕西"}, ValueError),
        ({"size": 19}, ValueError),
        ({"size": 101}, ValueError),
        ({"cursor": 0}, ValueError),
        ({"cursor": True}, TypeError),
        ({"nf": 1}, TypeError),
        ({"area": " "}, ValueError),
    ],
)
async def test_invalid_ranking_never_sends(api, kwargs, error):
    with pytest.raises(error):
        await api.call("ranking", **kwargs)
    assert not api.requests


async def test_ranking_iterator_keeps_fixed_page_anchor_and_filters(api, payloads):
    first = copy.deepcopy(payloads["ranking_rank"])
    first.update(cursor=1, nextCursor=2, hasMore=True)
    second = copy.deepcopy(first)
    second.update(cursor=2, nextCursor=None, hasMore=False)
    second["rows"][0]["id"] = 2
    api.responses.extend([httpx.Response(200, json=first), httpx.Response(200, json=second)])
    generator = api.client.iter_rankings(view="rank", order="sum_time", nf=True, area="陕西")
    assert not api.requests
    rows = [row async for row in generator] if api.asynchronous else list(generator)
    assert [row.id for row in rows] == [first["rows"][0]["id"], 2]
    assert dict(api.requests[0].url.params) == {
        "view": "rank",
        "size": "20",
        "order": "sum_time",
        "nf": "1",
        "area": "陕西",
    }
    assert api.requests[1].url.params["cursor"] == "2"
    assert all(request.url.params["size"] == "20" for request in api.requests)


@pytest.mark.parametrize("next_value", [None, 0, 1, 2])
async def test_broken_ranking_cursor_stops(api, payloads, next_value):
    value = copy.deepcopy(payloads["ranking_rank"])
    value.update(cursor=2, nextCursor=next_value, hasMore=True)
    api.responses.append(httpx.Response(200, json=value))
    generator = api.client.iter_rankings(cursor=2)
    with pytest.raises(ResponseError):
        if api.asynchronous:
            [row async for row in generator]
        else:
            list(generator)
    assert len(api.requests) == 1


async def test_ranking_max_pages(api, payloads):
    api.responses.append(httpx.Response(200, json=payloads["ranking_rank"]))
    generator = api.client.iter_rankings(max_pages=1)
    rows = [row async for row in generator] if api.asynchronous else list(generator)
    assert len(rows) == 1 and len(api.requests) == 1


@pytest.mark.parametrize("max_pages,error", [(0, ValueError), (True, TypeError)])
async def test_invalid_ranking_max_pages(api, max_pages, error):
    generator = api.client.iter_rankings(max_pages=max_pages)
    with pytest.raises(error):
        if api.asynchronous:
            [row async for row in generator]
        else:
            list(generator)
    assert not api.requests


async def test_login_stores_token_and_public_calls_do_not_attach_it(api, payloads):
    api.client.user_token = "ut-old-token"
    api.responses.extend(
        [
            httpx.Response(200, json=payloads["login"]),
            httpx.Response(200, json=payloads["me"]),
            httpx.Response(200, json=payloads["stats"]),
            httpx.Response(200, content=b"recording"),
        ]
    )
    response = await api.call("login", "your-username", "a password with spaces")
    assert api.client.user_token == response.token == "ut-test-only"
    assert response.token not in repr(response)
    assert json.loads(api.requests[0].content) == {
        "username": "your-username",
        "password": "a password with spaces",
    }
    assert "Authorization" not in api.requests[0].headers
    me = await api.call("me")
    assert me.user.scores.beg.time == 980
    assert api.requests[1].headers["Authorization"] == "Bearer ut-test-only"
    await api.call("stats")
    await api.call("download_videos", [328090])
    assert all("Authorization" not in request.headers for request in api.requests[2:])
    assert all(request.headers["X-Api-Key"] == "sk-test-only" for request in api.requests)


@pytest.mark.parametrize(
    "method,kwargs,endpoint,fixture,body,params",
    [
        ("me", {}, "me", "me", None, {}),
        ("follow", {"uid": 123}, "follow", "follow", {"uid": 123}, {}),
        ("unfollow", {"uid": 123}, "unfollow", "unfollow", {"uid": 123}, {}),
        ("follow_list", {"page": 2}, "follow_list", "follow_list", None, {"page": "2"}),
        ("fan_list", {"page": 2}, "fan_list", "fan_list", None, {"page": "2"}),
        (
            "messages",
            {"page": 2, "type": "sent", "size": 30},
            "messages",
            "messages",
            None,
            {"page": "2", "type": "sent", "size": "30"},
        ),
        (
            "send_message",
            {"to": 123, "content": "hello"},
            "send_message",
            "send_message",
            {"to": 123, "content": "hello"},
            {},
        ),
    ],
)
async def test_user_endpoint_contract(
    api, payloads, method, kwargs, endpoint, fixture, body, params
):
    api.client.user_token = "ut-test-only"
    api.responses.append(httpx.Response(200, json=payloads[fixture]))
    await api.call(method, **kwargs)
    request = api.requests[0]
    assert request.url.path == f"/api/public/v1/{endpoint}"
    assert request.method == ("POST" if body is not None else "GET")
    assert request.headers["Authorization"] == "Bearer ut-test-only"
    assert dict(request.url.params) == params
    if body is not None:
        assert json.loads(request.content) == body
        assert request.headers["Content-Type"] == "application/json"
    api.client.user_token = None
    with pytest.raises(ValueError, match="user_token"):
        await api.call(method, **kwargs)
    assert len(api.requests) == 1


@pytest.mark.parametrize("token", ["", "ut-a b", "ut-a\nb", "ut-中", "ut-\x7f"])
async def test_invalid_user_tokens_do_not_replace_current_token(api, token):
    api.client.user_token = "ut-good-token"
    with pytest.raises(ValueError):
        api.client.user_token = token
    assert api.client.user_token == "ut-good-token"
    api.responses.append(
        httpx.Response(
            200,
            json={
                "token": token,
                "tokenType": "Bearer",
                "expiresIn": 604800,
                "user": {"id": 1, "username": "x"},
            },
        )
    )
    with pytest.raises(ResponseError, match="invalid Bearer token"):
        await api.call("login", "username", "password")
    assert api.client.user_token == "ut-good-token"


@pytest.mark.parametrize(
    "method,kwargs,error",
    [
        ("login", {"username": " ", "password": "p"}, ValueError),
        ("login", {"username": "u", "password": ""}, ValueError),
        ("login", {"username": "u", "password": None}, TypeError),
        ("follow", {"uid": 0}, ValueError),
        ("unfollow", {"uid": True}, TypeError),
        ("follow_list", {"page": 0}, ValueError),
        ("fan_list", {"page": False}, TypeError),
        ("messages", {"type": "unknown"}, ValueError),
        ("messages", {"size": 16}, ValueError),
        ("messages", {"size": 101}, ValueError),
        ("messages", {"page": 0}, ValueError),
        ("send_message", {"to": True, "content": "a"}, TypeError),
        ("send_message", {"to": 1, "content": " "}, ValueError),
    ],
)
async def test_invalid_user_arguments_never_send(api, method, kwargs, error):
    api.client.user_token = "ut-test-only"
    with pytest.raises(error):
        await api.call(method, **kwargs)
    assert not api.requests


@pytest.mark.parametrize("size", [15, 30, 45, 60, 75, 90, 100])
async def test_message_batch_size_boundary(api, payloads, size):
    api.client.user_token = "ut-test-only"
    api.responses.append(httpx.Response(200, json=payloads["messages"]))
    await api.call("messages", size=size)
    assert api.requests[0].url.params["size"] == str(size)


async def test_long_message_is_left_for_server_truncation(api, payloads):
    api.client.user_token = "ut-test-only"
    api.responses.append(httpx.Response(200, json=payloads["send_message"]))
    content = "a" * 201
    await api.call("send_message", 123, content)
    assert json.loads(api.requests[0].content)["content"] == content


@pytest.mark.parametrize(
    "status,error",
    [
        (302, APIError),
        (400, APIError),
        (401, AuthenticationError),
        (403, AuthenticationError),
        (429, RateLimitError),
        (503, APIError),
    ],
)
async def test_write_failures_never_retry_or_leak_body(api, status, error):
    api.client.user_token = "ut-private-token"
    api.responses.append(
        httpx.Response(
            status,
            text="ut-private-token password-content",
            headers={"Location": "https://other.invalid", "Retry-After": "3"},
        )
    )
    with pytest.raises(error) as caught:
        await api.call("send_message", 123, "message-content")
    assert len(api.requests) == 1
    assert "private-token" not in str(caught.value) and "password-content" not in str(caught.value)


async def test_login_failure_preserves_existing_token(api):
    api.client.user_token = "ut-existing-token"
    api.responses.append(httpx.Response(401))
    with pytest.raises(AuthenticationError):
        await api.call("login", "username", "password")
    assert api.client.user_token == "ut-existing-token"


async def test_write_transport_error_is_redacted_and_not_retried(api):
    api.client.user_token = "ut-test-only"
    api.responses.append(httpx.ReadTimeout("password-content"))
    with pytest.raises(TransportError) as caught:
        await api.call("send_message", 123, "message-content")
    assert "password-content" not in str(caught.value)
    assert len(api.requests) == 1


def test_nullable_message_peers_and_sent_read_semantics(payloads):
    value = copy.deepcopy(payloads["messages"])
    item = value["messages"][0]
    item.update(
        {
            "from": None,
            "to": {"id": 2, "chineseName": "example", "englishName": "", "title": ""},
            "sent": True,
            "isRead": True,
        }
    )
    message = MessagesResponse.model_validate(value).messages[0]
    assert message.sender is None and message.recipient.id == 2
    assert message.sent and message.is_read


@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
async def test_login_throttle_combines_login_and_general_request_intervals(
    monkeypatch, payloads, asynchronous
):
    now = [100.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    async def async_sleep(seconds):
        sleep(seconds)

    def handle(request):
        fixture = "login" if request.url.path.endswith("/login") else "stats"
        return httpx.Response(200, json=payloads[fixture])

    monkeypatch.setattr("saolei_api.client.time.monotonic", lambda: now[0])
    monkeypatch.setattr("saolei_api.client.time.sleep", sleep)
    monkeypatch.setattr("saolei_api.client.asyncio.sleep", async_sleep)
    if asynchronous:
        async with AsyncClient("sk-test-only", transport=httpx.MockTransport(handle)) as client:
            await client.stats()
            await client.login("username", "password")
            await client.stats()
            await client.login("username", "password")
    else:
        with Client("sk-test-only", transport=httpx.MockTransport(handle)) as client:
            client.stats()
            client.login("username", "password")
            client.stats()
            client.login("username", "password")
    assert sleeps == pytest.approx([2.0, 2.0, 4.1])


@pytest.mark.parametrize("client_class", [Client, AsyncClient])
def test_constructor_accepts_token_and_rejects_bad_token_or_login_interval(client_class):
    with pytest.raises(ValueError):
        client_class("sk-test-only", user_token="ut-a\nb")
    with pytest.raises(ValueError):
        client_class("sk-test-only", login_interval=-1)

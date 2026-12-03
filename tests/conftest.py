import copy
import inspect
import json
from pathlib import Path

import httpx
import pytest

from saolei_api import AsyncClient, Client


@pytest.fixture
def payloads():
    return {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in Path(__file__).with_name("fixtures").glob("*.json")
    }


@pytest.fixture
def normalized_payloads(payloads):
    result = copy.deepcopy(payloads)
    return result


@pytest.fixture
def video_page(payloads):
    def make(cursor=0, next_cursor=25, has_more=False, video_id=24):
        result = copy.deepcopy(payloads["video_list"])
        result.update(cursor=cursor, nextCursor=next_cursor, hasMore=has_more)
        result["items"][0]["id"] = video_id
        return result

    return make


@pytest.fixture
def post_page(payloads):
    def make(cursor=0, next_cursor=None, has_more=False, post_id=24361):
        result = copy.deepcopy(payloads["post_search"])
        result.update(cursor=cursor, nextCursor=next_cursor, hasMore=has_more)
        result["items"][0]["id"] = post_id
        return result

    return make


class Harness:
    def __init__(self, asynchronous):
        self.requests = []
        self.responses = []
        self.asynchronous = asynchronous
        client_class = AsyncClient if asynchronous else Client
        self.client = client_class(
            "sk-test-only",
            min_interval=0,
            download_interval=0,
            login_interval=0,
            transport=httpx.MockTransport(self.handle),
        )

    def handle(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def call(self, method, *args, **kwargs):
        result = getattr(self.client, method)(*args, **kwargs)
        return await result if inspect.isawaitable(result) else result

    async def videos(self, **kwargs):
        result = self.client.iter_videos(**kwargs)
        return [video async for video in result] if self.asynchronous else list(result)

    async def posts(self, keyword, **kwargs):
        result = self.client.iter_posts(keyword, **kwargs)
        return [post async for post in result] if self.asynchronous else list(result)


@pytest.fixture(params=[False, True], ids=["sync", "async"])
async def api(request):
    harness = Harness(request.param)
    if harness.asynchronous:
        async with harness.client:
            yield harness
    else:
        with harness.client:
            yield harness

"""HTTPX clients for the documented public APIs and their recording files."""

import asyncio
import threading
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Self

import httpx

from ._auth import UserSession
from ._core import (
    BASE_URL,
    ModelT,
    check_status,
    headers,
    ids_params,
    integer,
    messages_params,
    next_cursor,
    next_post_cursor,
    next_ranking_cursor,
    number,
    parse_response,
    post_search_params,
    ranking_model,
    ranking_params,
    required_text,
    user_search_params,
    video_params,
)
from ._files import FileReference, VideoFile, download_urls, endpoint_name, response_file_name
from .exceptions import TransportError
from .models import (
    FollowListResponse,
    Level,
    LoginResponse,
    MeResponse,
    MessagesResponse,
    MessageType,
    MutationResponse,
    Post,
    PostInfoResponse,
    PostSearchResponse,
    RankingEntry,
    RankingResponse,
    RankingView,
    SendMessageResponse,
    StatsResponse,
    UserInfoResponse,
    UserListResponse,
    UserSearchResponse,
    Video,
    VideoInfoResponse,
    VideoListResponse,
)


class Client(UserSession):
    """Reusable sync client. Use as a context manager or call close()."""

    def __init__(
        self,
        api_key: str,
        *,
        user_token: str | None = None,
        timeout: float = 30.0,
        min_interval: float = 2.0,
        download_interval: float = 0.4,
        login_interval: float = 6.1,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(user_token)
        request_headers = headers(api_key)
        request_timeout = number(timeout, "timeout", positive=True)
        self._interval = number(min_interval, "min_interval")
        self._download_interval = number(download_interval, "download_interval")
        self._login_interval = number(login_interval, "login_interval")
        self._last_request: float | None = None
        self._last_download: float | None = None
        self._last_login: float | None = None
        self._lock = threading.Lock()
        self._download_lock = threading.Lock()
        self._http = httpx.Client(
            base_url=BASE_URL,
            headers=request_headers,
            timeout=request_timeout,
            transport=transport,
            follow_redirects=False,
        )

    def __enter__(self) -> Self:
        self._http.__enter__()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _wait(self, *, download: bool = False, login: bool = False) -> None:
        lock = self._download_lock if download else self._lock
        with lock:
            last = self._last_download if download else self._last_request
            interval = self._download_interval if download else self._interval
            now = time.monotonic()
            wait = interval - (now - last) if last is not None else 0.0
            if login and self._last_login is not None:
                wait = max(wait, self._login_interval - (now - self._last_login))
            if wait > 0:
                time.sleep(wait)
            if download:
                self._last_download = time.monotonic()
            else:
                self._last_request = time.monotonic()
                if login:
                    self._last_login = self._last_request

    def _get(
        self,
        endpoint: str,
        model: type[ModelT],
        params: dict[str, str | int] | None = None,
        *,
        authenticated: bool = False,
    ) -> ModelT:
        request_headers = self._authorization(authenticated)
        self._wait()
        try:
            response = self._http.get(endpoint, params=params, headers=request_headers)
        except httpx.RequestError:
            raise TransportError(f"Request failed for {endpoint}") from None
        return parse_response(response, endpoint, model)

    def _post(
        self,
        endpoint: str,
        model: type[ModelT],
        data: dict[str, str | int],
        *,
        authenticated: bool = True,
    ) -> ModelT:
        request_headers = self._authorization(authenticated)
        self._wait(login=endpoint == "login")
        try:
            response = self._http.post(endpoint, json=data, headers=request_headers)
        except httpx.RequestError:
            raise TransportError(f"Request failed for {endpoint}") from None
        return parse_response(response, endpoint, model)

    def stats(self) -> StatsResponse:
        return self._get("stats", StatsResponse)

    def video_list(
        self,
        *,
        cursor: int | None = None,
        since: int | None = None,
        level: Level | None = None,
        player_id: int | None = None,
        size: int = 200,
    ) -> VideoListResponse:
        return self._get(
            "video_list",
            VideoListResponse,
            video_params(cursor, since, level, size, player_id=player_id),
        )

    def video_info(self, ids: int | Sequence[int]) -> VideoInfoResponse:
        return self._get("video_info", VideoInfoResponse, dict(ids_params(ids, 50)))

    def user_info(self, ids: int | Sequence[int]) -> UserInfoResponse:
        return self._get("user_info", UserInfoResponse, dict(ids_params(ids, 50)))

    def user_list(self, ids: int | Sequence[int]) -> UserListResponse:
        return self._get("user_list", UserListResponse, dict(ids_params(ids, 100)))

    def user_search(self, keyword: str, *, limit: int = 10) -> UserSearchResponse:
        return self._get("user_search", UserSearchResponse, user_search_params(keyword, limit))

    def ranking(
        self,
        *,
        view: RankingView = "rank",
        order: str | None = None,
        cursor: int | None = None,
        size: int = 20,
        nf: bool = False,
        area: str | None = None,
    ) -> RankingResponse:
        params = ranking_params(view, order, cursor, size, nf, area)
        return self._get("ranking", ranking_model(view), params)

    def iter_rankings(
        self,
        *,
        view: RankingView = "rank",
        order: str | None = None,
        cursor: int | None = None,
        nf: bool = False,
        area: str | None = None,
        max_pages: int | None = None,
    ) -> Iterator[RankingEntry]:
        """Iterate fixed 20-row page anchors to avoid overlapping enlarged batches."""
        if max_pages is not None:
            integer(max_pages, "max_pages", 1)
        pages = 0
        while True:
            result = self.ranking(view=view, order=order, cursor=cursor, size=20, nf=nf, area=area)
            following = next_ranking_cursor(result, cursor) if result.has_more else None
            yield from result.rows
            pages += 1
            if following is None or (max_pages is not None and pages >= max_pages):
                return
            cursor = following

    def login(self, username: str, password: str) -> LoginResponse:
        data: dict[str, str | int] = {
            "username": required_text(username, "username"),
            "password": required_text(password, "password", blank=True),
        }
        return self._remember_login(self._post("login", LoginResponse, data, authenticated=False))

    def me(self) -> MeResponse:
        return self._get("me", MeResponse, authenticated=True)

    def follow(self, uid: int) -> MutationResponse:
        return self._post("follow", MutationResponse, {"uid": integer(uid, "uid", 1)})

    def unfollow(self, uid: int) -> MutationResponse:
        return self._post("unfollow", MutationResponse, {"uid": integer(uid, "uid", 1)})

    def follow_list(self, *, page: int = 1) -> FollowListResponse:
        return self._get(
            "follow_list",
            FollowListResponse,
            {"page": integer(page, "page", 1)},
            authenticated=True,
        )

    def fan_list(self, *, page: int = 1) -> FollowListResponse:
        return self._get(
            "fan_list", FollowListResponse, {"page": integer(page, "page", 1)}, authenticated=True
        )

    def messages(
        self,
        *,
        page: int = 1,
        type: MessageType = "all",
        size: int = 15,
    ) -> MessagesResponse:
        return self._get(
            "messages", MessagesResponse, messages_params(page, type, size), authenticated=True
        )

    def send_message(self, to: int, content: str) -> SendMessageResponse:
        data: dict[str, str | int] = {
            "to": integer(to, "to", 1),
            "content": required_text(content, "content"),
        }
        return self._post("send_message", SendMessageResponse, data)

    def post_info(self, ids: int | Sequence[int]) -> PostInfoResponse:
        return self._get("post_info", PostInfoResponse, dict(ids_params(ids, 50)))

    def post_search(self, keyword: str, *, cursor: int | None = None) -> PostSearchResponse:
        return self._get("post_search", PostSearchResponse, post_search_params(keyword, cursor))

    def iter_posts(
        self, keyword: str, *, cursor: int | None = None, max_pages: int | None = None
    ) -> Iterator[Post]:
        """Search titles lazily from newer to older IDs, at most 20 posts per page."""
        if max_pages is not None:
            integer(max_pages, "max_pages", 1)
        pages = 0
        while True:
            page = self.post_search(keyword, cursor=cursor)
            following = next_post_cursor(page, cursor) if page.has_more else None
            yield from page.items
            pages += 1
            if following is None or (max_pages is not None and pages >= max_pages):
                return
            cursor = following

    def download_videos(self, suffixes: Sequence[FileReference]) -> list[bytes]:
        """Return recording file contents in input order; stop on the first error."""
        urls = download_urls(suffixes)
        files: list[bytes] = []
        for url in urls:
            self._wait(download=True)
            endpoint = endpoint_name(url)
            try:
                response = self._http.get(url, headers={"Accept": "application/octet-stream"})
            except httpx.RequestError:
                raise TransportError(f"Request failed for {endpoint}") from None
            check_status(response, endpoint)
            files.append(VideoFile(response.content, response_file_name(response.headers)))
        return files

    def iter_videos(
        self,
        *,
        cursor: int | None = None,
        since: int | None = None,
        level: Level | None = None,
        player_id: int | None = None,
        size: int = 200,
        max_pages: int | None = None,
    ) -> Iterator[Video]:
        """Fetch lazily until hasMore=false, max_pages is reached, or iteration stops."""
        if max_pages is not None:
            integer(max_pages, "max_pages", 1)
        pages = 0
        while True:
            page = self.video_list(
                cursor=cursor, since=since, level=level, player_id=player_id, size=size
            )
            # Check before yielding so a broken page cannot silently loop or duplicate data.
            following = next_cursor(page, cursor) if page.has_more else None
            yield from page.items
            pages += 1
            if following is None or (max_pages is not None and pages >= max_pages):
                return
            cursor, since = following, None


class AsyncClient(UserSession):
    """Reusable async client for one event loop. Use async with or await aclose()."""

    def __init__(
        self,
        api_key: str,
        *,
        user_token: str | None = None,
        timeout: float = 30.0,
        min_interval: float = 2.0,
        download_interval: float = 0.4,
        login_interval: float = 6.1,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(user_token)
        request_headers = headers(api_key)
        request_timeout = number(timeout, "timeout", positive=True)
        self._interval = number(min_interval, "min_interval")
        self._download_interval = number(download_interval, "download_interval")
        self._login_interval = number(login_interval, "login_interval")
        self._last_request: float | None = None
        self._last_download: float | None = None
        self._last_login: float | None = None
        self._lock = asyncio.Lock()
        self._download_lock = asyncio.Lock()
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers=request_headers,
            timeout=request_timeout,
            transport=transport,
            follow_redirects=False,
        )

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _wait(self, *, download: bool = False, login: bool = False) -> None:
        lock = self._download_lock if download else self._lock
        async with lock:
            last = self._last_download if download else self._last_request
            interval = self._download_interval if download else self._interval
            now = time.monotonic()
            wait = interval - (now - last) if last is not None else 0.0
            if login and self._last_login is not None:
                wait = max(wait, self._login_interval - (now - self._last_login))
            if wait > 0:
                await asyncio.sleep(wait)
            if download:
                self._last_download = time.monotonic()
            else:
                self._last_request = time.monotonic()
                if login:
                    self._last_login = self._last_request

    async def _get(
        self,
        endpoint: str,
        model: type[ModelT],
        params: dict[str, str | int] | None = None,
        *,
        authenticated: bool = False,
    ) -> ModelT:
        request_headers = self._authorization(authenticated)
        await self._wait()
        try:
            response = await self._http.get(endpoint, params=params, headers=request_headers)
        except httpx.RequestError:
            raise TransportError(f"Request failed for {endpoint}") from None
        return parse_response(response, endpoint, model)

    async def _post(
        self,
        endpoint: str,
        model: type[ModelT],
        data: dict[str, str | int],
        *,
        authenticated: bool = True,
    ) -> ModelT:
        request_headers = self._authorization(authenticated)
        await self._wait(login=endpoint == "login")
        try:
            response = await self._http.post(endpoint, json=data, headers=request_headers)
        except httpx.RequestError:
            raise TransportError(f"Request failed for {endpoint}") from None
        return parse_response(response, endpoint, model)

    async def stats(self) -> StatsResponse:
        return await self._get("stats", StatsResponse)

    async def video_list(
        self,
        *,
        cursor: int | None = None,
        since: int | None = None,
        level: Level | None = None,
        player_id: int | None = None,
        size: int = 200,
    ) -> VideoListResponse:
        return await self._get(
            "video_list",
            VideoListResponse,
            video_params(cursor, since, level, size, player_id=player_id),
        )

    async def video_info(self, ids: int | Sequence[int]) -> VideoInfoResponse:
        return await self._get("video_info", VideoInfoResponse, dict(ids_params(ids, 50)))

    async def user_info(self, ids: int | Sequence[int]) -> UserInfoResponse:
        return await self._get("user_info", UserInfoResponse, dict(ids_params(ids, 50)))

    async def user_list(self, ids: int | Sequence[int]) -> UserListResponse:
        return await self._get("user_list", UserListResponse, dict(ids_params(ids, 100)))

    async def user_search(self, keyword: str, *, limit: int = 10) -> UserSearchResponse:
        return await self._get(
            "user_search", UserSearchResponse, user_search_params(keyword, limit)
        )

    async def ranking(
        self,
        *,
        view: RankingView = "rank",
        order: str | None = None,
        cursor: int | None = None,
        size: int = 20,
        nf: bool = False,
        area: str | None = None,
    ) -> RankingResponse:
        params = ranking_params(view, order, cursor, size, nf, area)
        return await self._get("ranking", ranking_model(view), params)

    async def iter_rankings(
        self,
        *,
        view: RankingView = "rank",
        order: str | None = None,
        cursor: int | None = None,
        nf: bool = False,
        area: str | None = None,
        max_pages: int | None = None,
    ) -> AsyncIterator[RankingEntry]:
        if max_pages is not None:
            integer(max_pages, "max_pages", 1)
        pages = 0
        while True:
            result = await self.ranking(
                view=view, order=order, cursor=cursor, size=20, nf=nf, area=area
            )
            following = next_ranking_cursor(result, cursor) if result.has_more else None
            for row in result.rows:
                yield row
            pages += 1
            if following is None or (max_pages is not None and pages >= max_pages):
                return
            cursor = following

    async def login(self, username: str, password: str) -> LoginResponse:
        data: dict[str, str | int] = {
            "username": required_text(username, "username"),
            "password": required_text(password, "password", blank=True),
        }
        result = await self._post("login", LoginResponse, data, authenticated=False)
        return self._remember_login(result)

    async def me(self) -> MeResponse:
        return await self._get("me", MeResponse, authenticated=True)

    async def follow(self, uid: int) -> MutationResponse:
        return await self._post("follow", MutationResponse, {"uid": integer(uid, "uid", 1)})

    async def unfollow(self, uid: int) -> MutationResponse:
        return await self._post("unfollow", MutationResponse, {"uid": integer(uid, "uid", 1)})

    async def follow_list(self, *, page: int = 1) -> FollowListResponse:
        return await self._get(
            "follow_list",
            FollowListResponse,
            {"page": integer(page, "page", 1)},
            authenticated=True,
        )

    async def fan_list(self, *, page: int = 1) -> FollowListResponse:
        return await self._get(
            "fan_list", FollowListResponse, {"page": integer(page, "page", 1)}, authenticated=True
        )

    async def messages(
        self,
        *,
        page: int = 1,
        type: MessageType = "all",
        size: int = 15,
    ) -> MessagesResponse:
        return await self._get(
            "messages", MessagesResponse, messages_params(page, type, size), authenticated=True
        )

    async def send_message(self, to: int, content: str) -> SendMessageResponse:
        data: dict[str, str | int] = {
            "to": integer(to, "to", 1),
            "content": required_text(content, "content"),
        }
        return await self._post("send_message", SendMessageResponse, data)

    async def post_info(self, ids: int | Sequence[int]) -> PostInfoResponse:
        return await self._get("post_info", PostInfoResponse, dict(ids_params(ids, 50)))

    async def post_search(self, keyword: str, *, cursor: int | None = None) -> PostSearchResponse:
        return await self._get(
            "post_search", PostSearchResponse, post_search_params(keyword, cursor)
        )

    async def iter_posts(
        self, keyword: str, *, cursor: int | None = None, max_pages: int | None = None
    ) -> AsyncIterator[Post]:
        """Iterate title-search results in descending ID order without blocking."""
        if max_pages is not None:
            integer(max_pages, "max_pages", 1)
        pages = 0
        while True:
            page = await self.post_search(keyword, cursor=cursor)
            following = next_post_cursor(page, cursor) if page.has_more else None
            for post in page.items:
                yield post
            pages += 1
            if following is None or (max_pages is not None and pages >= max_pages):
                return
            cursor = following

    async def download_videos(self, suffixes: Sequence[FileReference]) -> list[bytes]:
        """Download sequentially without blocking the event loop; preserve input order."""
        urls = download_urls(suffixes)
        files: list[bytes] = []
        for url in urls:
            await self._wait(download=True)
            endpoint = endpoint_name(url)
            try:
                response = await self._http.get(url, headers={"Accept": "application/octet-stream"})
            except httpx.RequestError:
                raise TransportError(f"Request failed for {endpoint}") from None
            check_status(response, endpoint)
            files.append(VideoFile(response.content, response_file_name(response.headers)))
        return files

    async def iter_videos(
        self,
        *,
        cursor: int | None = None,
        since: int | None = None,
        level: Level | None = None,
        player_id: int | None = None,
        size: int = 200,
        max_pages: int | None = None,
    ) -> AsyncIterator[Video]:
        if max_pages is not None:
            integer(max_pages, "max_pages", 1)
        pages = 0
        while True:
            page = await self.video_list(
                cursor=cursor, since=since, level=level, player_id=player_id, size=size
            )
            following = next_cursor(page, cursor) if page.has_more else None
            for video in page.items:
                yield video
            pages += 1
            if following is None or (max_pages is not None and pages >= max_pages):
                return
            cursor, since = following, None

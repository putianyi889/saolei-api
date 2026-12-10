"""Opt-in bounded live smoke test. Never used by CI; key is read from the environment."""

import argparse
import asyncio
import hashlib
import json
import os
from itertools import pairwise

from saolei_api import AsyncClient, Client


async def main(*, download_videos: bool = False, user_api: bool = False) -> None:
    key = os.environ["SAOLEI_API_KEY"]
    token = os.environ["SAOLEI_USER_TOKEN"] if user_api else None
    downloaded: list[bytes] = []
    references: list[str] = []
    hash2_prefixes_verified = 0
    player_id = 1
    with Client(key, user_token=token) as api:
        stats = api.stats()
        page = api.video_list(player_id=player_id, size=2)
        if not page.items:
            raise RuntimeError("Expected at least one public video")
        assert all(item.user_id == player_id for item in page.items)
        video = page.items[0]
        # The list includes blocked recordings, which video_info omits. The fallback
        # is a public example ID from the official documentation, not an ID scan.
        detail_ids = [item.id for item in page.items if item.status in (10, 20)] or [328090]
        details = api.video_info(detail_ids)
        users = api.user_info([video.user_id])
        summaries = api.user_list([video.user_id])
        assert details.items and all(item.id in detail_ids for item in details.items)
        assert users.users and users.users[0].id == video.user_id
        assert summaries.users and summaries.users[0].id == video.user_id
        # At most two pages; never start a full synchronization for a smoke test.
        videos = list(api.iter_videos(player_id=player_id, size=1, max_pages=2))
        assert len(videos) == 2 and videos[0].id < videos[1].id
        assert all(item.user_id == player_id for item in videos)
        # Check recent records as well as old approved records: the updated list
        # can include pending/blocked items with different score values.
        recent = api.video_list(cursor=max(0, stats.max_video_id - 5), size=5)
        posts = api.post_info([362, 177])
        assert posts.items and all(post.id in (362, 177) for post in posts.items)
        search = api.post_search("扫雷")
        assert search.items and search.keyword == "扫雷" and search.size == 20
        searched = list(api.iter_posts("扫雷", max_pages=2))
        assert searched and all(a.id > b.id for a, b in pairwise(searched))
        # A cursor of 1 has no older positive post IDs; verify the null end cursor.
        empty = api.post_search("扫雷", cursor=1)
        assert not empty.items and not empty.has_more and empty.next_cursor is None
        found = api.user_search("1", limit=1)
        assert found.users and found.users[0].id == 1
        for view in ("rank", "bv", "stnb", "area"):
            ranking = api.ranking(view=view)
            assert ranking.view == view and ranking.rows and ranking.size == 20
        if user_api:
            assert api.me().user.id > 0
            api.follow_list()
            api.fan_list()
            api.messages()
        if download_videos:
            download_details = details.items[:2]
            references = [item.download_reference for item in download_details]
            assert references and all(not value.startswith("/") for value in references)
            downloaded = api.download_videos(references)
            assert len(downloaded) == len(references) and all(downloaded)
            for item, content in zip(download_details, downloaded, strict=True):
                if item.hash2 is not None:
                    assert item.hash2 == hashlib.sha256(content).hexdigest()[:24], (
                        f"SHA256 prefix mismatch for recording {item.id}"
                    )
                    hash2_prefixes_verified += 1
    async with AsyncClient(key, user_token=token) as api:
        async_stats = await api.stats()
        assert async_stats.max_user_id >= stats.max_user_id
        async_page = await api.video_list(player_id=player_id, size=2)
        assert async_page.items and all(item.user_id == player_id for item in async_page.items)
        async_posts = await api.post_info([362, 177])
        assert async_posts.items and all(post.id in (362, 177) for post in async_posts.items)
        async_searched = [post async for post in api.iter_posts("扫雷", max_pages=2)]
        assert async_searched and all(a.id > b.id for a, b in pairwise(async_searched))
        assert (await api.user_search("1", limit=1)).users[0].id == 1
        assert (await api.ranking(view="area")).view == "area"
        if user_api:
            assert (await api.me()).user.id > 0
        if download_videos:
            assert await api.download_videos(references) == downloaded
    print(
        json.dumps(
            {
                "endpoints_verified": [
                    "stats",
                    "video_list",
                    "video_info",
                    "user_info",
                    "user_list",
                    "post_info",
                    "post_search",
                    "user_search",
                    "ranking",
                ],
                "sync_and_async": True,
                "pagination_pages": 2,
                "player_filter_verified": player_id,
                "post_search_items": len(searched),
                "async_post_search_items": len(async_searched),
                "post_search_null_end_cursor": True,
                "ranking_views_verified": ["rank", "bv", "stnb", "area"],
                "authenticated_read_checks": user_api,
                "writes_executed": False,
                "hash2_values_present": sum(item.hash2 is not None for item in details.items),
                "hash2_prefixes_verified": hash2_prefixes_verified,
                "list_statuses_observed": sorted(
                    {item.status for item in [*page.items, *recent.items]}
                ),
                "downloaded_files_per_client": len(downloaded),
                "downloaded_bytes_per_client": sum(map(len, downloaded)),
                "generated_at": stats.generated_at,
                "max_video_id": stats.max_video_id,
                "max_user_id": stats.max_user_id,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download-videos",
        action="store_true",
        help="Also fetch up to two public recording files with each client (up to four downloads)",
    )
    parser.add_argument(
        "--user-api",
        action="store_true",
        help="Also check read-only user APIs using SAOLEI_USER_TOKEN; never log in or write",
    )
    args = parser.parse_args()
    asyncio.run(main(download_videos=args.download_videos, user_api=args.user_api))

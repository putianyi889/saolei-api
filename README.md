# saolei-api

[![CI](https://github.com/putianyi889/saolei-api/actions/workflows/ci.yml/badge.svg)](https://github.com/putianyi889/saolei-api/actions/workflows/ci.yml)

扫雷网 [saolei.wang](https://saolei.wang/) 官方开放 API 的 Python 客户端。
支持 [官方文档](https://saolei.wang/page/api) 中的 9 个公开数据接口及 8 个用户接口，
提供同步 / 异步调用、Pydantic 类型模型、用户登录、排行榜分页、录像文件批量下载和请求节流。
Python 3.11+，包名 `saolei-api`，导入名 `saolei_api`。

## 安装

从 [GitHub Release](https://github.com/putianyi889/saolei-api/releases/latest) 安装：

```sh
python -m pip install "https://github.com/putianyi889/saolei-api/releases/download/v0.5.1/saolei_api-0.5.1-py3-none-any.whl"
```

也可以从源码安装：

```sh
python -m pip install "git+https://github.com/putianyi889/saolei-api.git@v0.5.1"
```

本项目发布到 GitHub Releases，尚未发布到 PyPI。

## 快速开始

API key 由扫雷网站长签发。将自己的 key 放入 `SAOLEI_API_KEY` 环境变量，
不要写入源码。客户端使用 `X-Api-Key` 请求头认证。

```python
import os
from saolei_api import Client

with Client(os.environ["SAOLEI_API_KEY"]) as api:
    stats = api.stats()
    print(stats.stats.user_total, stats.max_video_id)

    user = api.user_info(1).users[0]
    print(user.name, user.scores.exp.time)  # 毫秒

    videos = api.video_list(player_id=1, level="exp", size=10)
    for video in videos.items:
        print(video.id, video.status, video.real_time, video.three_bvs)

    detail = api.video_info(328090).items[0]
    print(detail.download_reference)  # 官方下载地址；缺失时为 '328090'
    print(detail.hash2)  # SHA256 前 96 位；历史记录可能为 None
```

异步调用：

```python
import asyncio
import os
from saolei_api import AsyncClient


async def main():
    async with AsyncClient(os.environ["SAOLEI_API_KEY"]) as api:
        users = await api.user_list([1, 2])
        for user in users.users:
            print(user.name, user.scores.sum_time)


asyncio.run(main())
```

## 接口

| Python 方法（同步 / 异步同名） | 官方 GET 接口 | 返回模型 |
| --- | --- | --- |
| `stats()` | `/api/public/v1/stats` | `StatsResponse` |
| `video_list(cursor=None, since=None, level=None, player_id=None, size=200)` | `/api/public/v1/video_list` | `VideoListResponse` |
| `video_info(ids)` | `/api/public/v1/video_info` | `VideoInfoResponse` |
| `user_info(ids)` | `/api/public/v1/user_info` | `UserInfoResponse` |
| `user_list(ids)` | `/api/public/v1/user_list` | `UserListResponse` |
| `post_info(ids)` | `/api/public/v1/post_info` | `PostInfoResponse` |
| `post_search(keyword, cursor=None)` | `/api/public/v1/post_search` | `PostSearchResponse` |
| `user_search(keyword, limit=10)` | `/api/public/v1/user_search` | `UserSearchResponse` |
| `ranking(view="rank", ...)` | `/api/public/v1/ranking` | 按 view 返回对应排行榜模型 |

`ids` 接受单个正整数或整数序列。录像详情 / 玩家详情 / 帖子查询每次最多 50 个 ID，
玩家列表最多 100 个；不存在或不可公开的数据以服务端返回为准，不保证每个 ID 都有对应结果。

录像列表现包含全部审核状态，`video.status` 为 `0`（已屏蔽）、`10`（待审）或 `20`（已通过）。
客户端保留服务端结果；只需已通过录像时可自行筛选 `video.status == 20`。
`player_id` 为正整数，限制返回指定玩家的录像；省略时不按玩家筛选。

## 玩家搜索与排行榜

```python
with Client(os.environ["SAOLEI_API_KEY"]) as api:
    found = api.user_search("张", limit=3)  # 姓名关键词最多 12 字，limit 为 1–20
    print([(user.id, user.name, user.avatar) for user in found.users])

    board = api.ranking(view="stnb", order="beg")
    print(board.rows[0].best.beg)

    for row in api.iter_rankings(view="rank", nf=True, max_pages=2):
        print(row.rank, row.name, row.scores.sum_time)
```

`view` 支持 `rank` 成绩榜、`bv` 收集榜、`stnb` 榜和 `area` 地区榜。
`nf=True` 适用于前三类榜；`area="陕西"` 筛选仅适用于 `rank`。
`ranking` 的 `size` 为 20–100，但服务端的页锚点始终为 20；
`iter_rankings` 固定每页 20 条以避免放大 `size` 后重叠，异步版本使用 `async for`。

## 用户登录与用户接口

用户接口同时携带 API key 和用户 Bearer token。可从官方 `login` 接口取得 token，
或在创建客户端时传入已有的 `user_token`：

```python
with Client(os.environ["SAOLEI_API_KEY"]) as api:
    login = api.login(os.environ["SAOLEI_USERNAME"], os.environ["SAOLEI_PASSWORD"])
    print(login.expires_in)  # 604800 秒，7 天；本次登录的 token 自动保存在当前客户端
    me = api.me().user
    print(me.chinese_name, me.rank, me.avatar_url)
```

```python
with Client(os.environ["SAOLEI_API_KEY"], user_token=os.environ["SAOLEI_USER_TOKEN"]) as api:
    following = api.follow_list(page=1)
    fans = api.fan_list(page=1)
    inbox = api.messages(type="private", page=1, size=15)
```

| 方法 | 官方接口 | 用途 |
| --- | --- | --- |
| `login(username, password)` | `POST /api/public/v1/login` | 获取 token 并设为本客户端登录态 |
| `me()` | `GET /api/public/v1/me` | 当前用户资料、成绩和 STNB |
| `follow(uid)` | `POST /api/public/v1/follow` | 以当前用户身份关注玩家 |
| `unfollow(uid)` | `POST /api/public/v1/unfollow` | 以当前用户身份取消关注 |
| `follow_list(page=1)` | `GET /api/public/v1/follow_list` | 当前用户的关注列表 |
| `fan_list(page=1)` | `GET /api/public/v1/fan_list` | 当前用户的粉丝列表 |
| `messages(page=1, type="all", size=15)` | `GET /api/public/v1/messages` | 收件箱 / 系统 / 私信 / 已发送消息 |
| `send_message(to, content)` | `POST /api/public/v1/send_message` | 以当前用户身份发送私信 |

同步和异步方法同名，异步请求使用 `await`。token 保存在客户端内存中；
`api.user_token = None` 可清除本地登录态，过期后由调用方重新登录。
token 不会附加到公开查询或录像下载请求。`LoginResponse` 的打印表示会隐藏 token，
显式序列化或读取 `login.token` 仍可取得原值，请使用应用自己的秘密存储。
关注、取关和发信会产生真实站内操作，业务闸门及频控由官方服务端执行。
写请求与其他请求一样不会自动重试。
登录另有 `login_interval=6.1` 秒的默认间隔，对应官方每 IP 每分钟最多 10 次的限制；
该间隔与普通请求间隔共同生效，多客户端共享 IP 时仍需调用方协调。

## 分页与增量

按官方最新要求，录像目录 / 详情 / 文件的全量或增量同步仅面向持合作 Key、
且已向站长报备同步方式的合作站点。普通第三方服务不应批量拉取录像数据。

```python
with Client(os.environ["SAOLEI_API_KEY"]) as api:
    # 惰性获取，最多两页。省略 max_pages 会迭代到服务端 hasMore=false。
    for video in api.iter_videos(player_id=1, since=1790000000, size=200, max_pages=2):
        print(video.id, video.status)

    # 需要持久化断点时，直接获取分页响应。
    page = api.video_list(cursor=0, size=200)
    print(page.next_cursor, page.has_more)
```

异步分页使用 `async for video in api.iter_videos(...)`。
`since` 为 Unix 秒；同时传入 `cursor` 时，服务端以 `cursor` 为准。
迭代器首次请求使用给定筛选条件，后续保留游标、玩家、难度与页大小。
全量同步前可用 `stats().max_video_id` / `max_user_id` 确定范围，避免试探 ID。

## 帖子查询与标题搜索

```python
with Client(os.environ["SAOLEI_API_KEY"]) as api:
    posts = api.post_info([362, 177])
    for post in posts.items:
        print(post.id, post.title, post.replies, post.last_reply_time)

    page = api.post_search("扫雷")  # 每页固定 20 条，按 ID 倒序
    print(page.next_cursor, page.has_more)

    for post in api.iter_posts("扫雷", max_pages=2):
        print(post.id, post.title)
```

关键词须为 1–30 字的非空字符串，仅匹配标题；`%`、`_` 等按字面匹配。
`iter_posts` 自动沿递减游标拉取更早结果，结束时 `next_cursor` 为 `None`。
省略 `max_pages` 会迭代到服务端 `hasMore=false`。
异步请求方法使用 `await`，异步分页使用 `async for post in api.iter_posts(...)`。
接口只提供正常帖的基本信息，不返回已删除 / 待审帖，也不提供正文或回复内容。
正文可引导用户访问官方帖子页面 `https://saolei.wang/bbs/{id}`。

## 录像文件批量下载

录像 ID 可直接作为下载引用：
`download_videos(["328090"])` 直接请求 `https://saolei.wang/video/download/328090`。
当前官方文档和响应提供 `fileUrl`，`VideoInfo.download_reference` 优先返回 `file_url`，
字段缺失时返回录像 ID 的字符串。
`file_url` 本身允许缺失、空字符串或 `None`，不会因为响应格式变化使整批详情解析失败。

`download_videos` 同时兼容旧数据，且只在官方 `https://saolei.wang` 的
`/videos/` 与 `/video/download/` 路径下发出请求：

- 正整数 ID 或十进制 ID 字符串；
- 旧版 `YYYY/MM/DD/文件名` 后缀（官方 `/videos/` 地址会被归一化成后缀）；
- `https://saolei.wang/video/download/{id}` 下载地址，可带文件名或查询参数。

```python
with Client(os.environ["SAOLEI_API_KEY"]) as api:
    details = api.video_info([328090, 24])
    references = [video.download_reference for video in details.items]
    files = api.download_videos(references)  # list[bytes]，与输入顺序一一对应
```

也可以直接传入保存过的引用列表。异步版本使用 `files = await api.download_videos(references)`。
每个元素都是 `bytes` 的子类 `VideoFile`；当下载响应带 `Content-Disposition` 时，
`file.name` 是服务器提供的安全文件名，否则为 `None`。按 ID 下载时没有内嵌扩展名，
调用方需要录像扩展名时应读取该属性。函数不自动写入磁盘；如需保存：

```python
from pathlib import Path

for reference, content in zip(references, files, strict=True):
    name = content.name or reference.rsplit("/", 1)[-1]
    target = Path("recordings") / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
```

整批引用在首个请求前完成校验。按顺序逐个下载，保留重复项；空列表返回空列表。
下载使用独立的 `download_interval=0.4` 秒节流，同一实例的多次批量调用共用该额度。
遇到首个 HTTP 或网络错误立即抛出已有异常，不自动重试，也不返回部分结果。
结果全部保存在内存中，大量文件可由调用方分批获取。

## 数据与错误

- 属性使用 snake_case；`3bvs` 对应 `three_bvs`，`board3bv` 对应 `board_3bv`，`noRecord` 对应 `no_record`。
- `no_record` 为 `true` 表示运气盘（上传时 3BV 低于级别下限，成绩不入排行 / 纪录）；上游未返回该字段时为 `False`。
- `hash2` 为文件 SHA256 的前 96 位（`hashlib.sha256(content).hexdigest()[:24]`），历史记录未回填时可为 `None`；模型保留服务端原值。
- 玩家详情 / 简表增加 `avatar_url`，兼容缺失字段的旧响应；搜索结果对应字段名为 `avatar`。
- `VideoListResponse.next_cursor` 可为 `None`，表示目录或列表已到末页。
- 保留上游原值：时间戳为 Unix 秒，成绩时间为毫秒，3BVS 为官方整数表示，包含负值标记。
- `model_dump(by_alias=True)` / `model_dump_json(by_alias=True)` 可恢复官方字段名称；额外字段会保留。
- 无回放指标时 `metrics` 为 `None`。空结果返回空列表。
- 默认超时 30 秒，数据接口请求至少间隔 2 秒，文件下载请求至少间隔 0.4 秒；多个实例 / 进程须自行协调额度。
- 401 / 403 抛出 `AuthenticationError`；429 抛出 `RateLimitError`，可读取 `retry_after` 秒数。
- 其他 HTTP 错误抛出 `APIError`，网络错误抛出 `TransportError`，格式或分页异常抛出 `ResponseError`。
- 不自动重试。应用可按 `Retry-After` 和自身任务调度恢复。请求不会自动跟随重定向。

详细参数、模型、错误处理和同步限制见 [API 参考](docs/api.md)。

## 开发与发布

```sh
python -m venv .venv
# 激活虚拟环境后执行：
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pytest --cov=saolei_api --cov-report=term-missing
python -m build
python -m twine check dist/*
```

离线测试使用 HTTPX MockTransport，不需要真实 key，不访问网站。
设置 `SAOLEI_API_KEY` 后，可运行 `python tools/verify_live.py`：
最多 25 次只读 API 请求，验证 9 个公开接口、四类排行榜、分页和异步访问。CI 不运行真实请求。
增加 `--download-videos` 可同时验证同步 / 异步批量下载，并核对非空 `hash2` 与文件 SHA256 前 96 位，最多再下载 4 个文件。
设置 `SAOLEI_USER_TOKEN` 并增加 `--user-api`，可再执行最多 5 次只读用户接口检查。
验证工具不执行登录、关注、取关或发信；这些方法用 MockTransport 离线验证。
这是纯 Python 项目，无 ESLint 或 Cypress 测试。

推送与包版本一致的标签（如 `v0.5.1`）会运行完整 CI，
随后将 wheel、sdist、文档压缩包和 `SHA256SUMS` 发布到 GitHub Release。

## 数据来源与许可

数据来源：**扫雷网 saolei.wang**。引用数据时请注明来源并遵守
[官方 API 使用说明](https://saolei.wang/page/api)。
功能限于官方开放 API 和文档提供的录像文件下载；本包不抓取站内页面。
代码采用 [MIT](LICENSE) 许可，数据使用要求以扫雷网规定为准。本包为第三方客户端。


# API 参考

实现依据：[扫雷网官方开放 API 文档](https://saolei.wang/page/api)，核对日期 2026-12-10。
当前支持 9 个公开数据接口及 8 个用户接口，根地址为 `https://saolei.wang/api/public/v1/`。
全部请求携带 `X-Api-Key`；用户接口除登录外，还需 `Authorization: Bearer <token>`。

## 客户端

```python
Client(api_key, *, user_token=None, timeout=30.0, min_interval=2.0,
       download_interval=0.4, login_interval=6.1, transport=None)
AsyncClient(api_key, *, user_token=None, timeout=30.0, min_interval=2.0,
            download_interval=0.4, login_interval=6.1, transport=None)
```

HTTP 连接由 [HTTPX](https://www.python-httpx.org/) 管理并复用；
模型校验与字段别名由 [Pydantic](https://docs.pydantic.dev/latest/) 提供。
不自行实现 HTTP 协议或 JSON 类型校验。

`timeout` 是 HTTPX 各网络操作的超时秒数，必须为正的有限数。
`min_interval` 是同一实例相邻请求开始时间的最小间隔秒数，必须为非负有限数。
默认 2 秒，即每实例至多约 30 次/分钟，符合官方对同步的建议。
测试可使用 `min_interval=0` 和 `httpx.MockTransport`。
`download_interval` 为相邻文件下载请求的最小间隔，默认 0.4 秒，独立于数据接口。
该参数必须为非负有限数；MockTransport 测试可设置为 0。
`login_interval` 是登录请求之间的额外最小间隔，默认 6.1 秒，必须为非负有限数。
登录同时受 min_interval 和 login_interval 约束，符合每 IP 每分钟最多 10 次的官方登录限制。
节流是每实例的；共享 key 的多个实例、进程和服务必须自行协调。
同一个同步实例可在线程间使用；异步实例仅在一个事件循环内使用。

使用 `with Client(...)` / `async with AsyncClient(...)` 自动关闭连接，
或显式调用 `close()` / `await aclose()`。客户端关闭后不可复用。
不自动重试网络错误、429 或 5xx。异步取消会传播，不转换成网络异常。
不跟随 HTTP 重定向，避免将认证头传给其他地址。
自定义 transport 的生命周期由客户端管理。

## 方法与参数

异步版本的请求方法都需要 `await`；`iter_videos` 和 `iter_posts` 使用 `async for`。

| 方法 | 参数 | 响应 |
| --- | --- | --- |
| `stats()` | 无 | `StatsResponse` |
| `video_list(*, cursor=None, since=None, level=None, player_id=None, size=200)` | `cursor`、`since` 为非负整数；`level` 为 `beg` / `int` / `exp`；`player_id` 为正整数；`size` 为 1–1000 | `VideoListResponse` |
| `video_info(ids)` | 正整数或 1–50 个正整数的序列 | `VideoInfoResponse` |
| `user_info(ids)` | 正整数或 1–50 个正整数的序列 | `UserInfoResponse` |
| `user_list(ids)` | 正整数或 1–100 个正整数的序列 | `UserListResponse` |
| `user_search(keyword, *, limit=10)` | 非空关键词最多 12 字；limit 为 1–20 | `UserSearchResponse` |
| `ranking(*, view="rank", order=None, cursor=None, size=20, nf=False, area=None)` | 四类榜单；正整数页游标；size 为 20–100 | `RankingResponse` 类型联合 |
| `iter_rankings(*, view="rank", order=None, cursor=None, nf=False, area=None, max_pages=None)` | 同 ranking，固定每页 20 条；max_pages 为正整数或 None | 同步 / 异步排行榜行迭代器 |
| `post_info(ids)` | 正整数或 1–50 个正整数的序列 | `PostInfoResponse` |
| `post_search(keyword, *, cursor=None)` | 1–30 字非空关键词；`cursor` 为非负整数或 `None` | `PostSearchResponse` |
| `iter_posts(keyword, *, cursor=None, max_pages=None)` | 同 `post_search`；`max_pages` 为正整数或 `None` | `Iterator[Post]` / `AsyncIterator[Post]` |
| `iter_videos(*, cursor=None, since=None, level=None, player_id=None, size=200, max_pages=None)` | 同 `video_list`，`max_pages` 为正整数或 `None` | `Iterator[Video]` / `AsyncIterator[Video]` |
| `download_videos(suffixes)` | 录像 ID、旧后缀或官方 `/video/download/` 地址的字符串 / 正整数序列 | `list[bytes]` |

无效参数在发送请求前抛出 `ValueError` / `TypeError`。布尔值不作为整数 ID 或游标接受。
批量参数不自动分组或试探缺失 ID，每次方法调用发送一个请求。
`download_videos` 每个文件发送一个 GET 请求，并在首个请求前校验整批引用；完整行为见下方批量下载说明。

`video_list` 按 ID 升序返回全部审核状态的录像：`status=0` 已屏蔽、`10` 待审、`20` 已通过。
客户端不按审核状态过滤，调用方如需已通过录像可筛选 `video.status == 20`。
`player_id` 限定玩家 ID，必须是大于 0 的整数；省略时不限制玩家，不能传入布尔值。
首次可不传游标；`since` 过滤早于指定 Unix 秒上传的录像。
两者同时提供时，官方定义 `cursor` 优先。
`iter_videos` 在后续请求中使用服务端 `nextCursor`，去掉 `since`，保留 `player_id`、`level` 和 `size`。
服务端 `hasMore=false` 或达到 `max_pages` 时结束；停止消费即可停止请求。
`hasMore=false` 时 `next_cursor` 为 `None`；`hasMore=true` 却未推进游标时抛出 `ResponseError`，防止无限循环。
分页不是数据库快照，数据可能在两次调用间改变。

`video_info` 可包含 status=10（待审）和 status=20（已通过）的公开录像；禁用录像不返回。
用户和录像批量响应不保证与输入 ID 的数量、顺序一致，请按返回对象的 `id` 建立映射。

## 玩家搜索与排行榜

`user_search` 返回 `generated_at`、原搜索词 `keyword`、结果数 `size` 和 `users: list[SearchUser]`。
用户行包含 `id`、`name`、`english_name`、`area`、`avatar`、`title`。
姓名支持中文前缀 / 包含匹配和英文名前缀，纯数字关键词按玩家 ID 匹配。
排序为上榜用户优先、按全国总时间榜名次排列，未上榜用户按 ID 升序；封禁账号不返回。
头像为原始完整 URL，空串表示无头像。

| view | order | 响应模型 / 行模型 |
| --- | --- | --- |
| `rank` | beg/int/exp/sum 与 time/3bvs 组合，如 `sum_time` | `RankResponse` / `RankEntry` |
| `bv` | `total` / `beg` / `int` / `exp` | `BVResponse` / `BVEntry` |
| `stnb` | `total` / `beg` / `int` / `exp` | `STNBResponse` / `STNBEntry` |
| `area` | `activity` / `power` / `players` / `active` / `best` | `AreaResponse` / `AreaEntry` |

默认 order 交由服务端选择（rank=`sum_time`，bv/stnb=`total`，area=`activity`）。
`nf=True` 只适用于 rank/bv/stnb；地区筛选 `area` 只适用于 rank。
不支持的参数组合在请求前抛出 `ValueError`，`nf` 必须为布尔值。
cursor 为从 1 开始的页游标，首次可省略；size 为本批行数，20–100。
服务端的页锚点固定为 20，放大 size 后直接沿 next_cursor 加 1 可能产生重叠。
`iter_rankings` 因此固定 size=20，保留 view/order/nf/area，
按服务端的递增 next_cursor 拉取，直到 has_more=false 或达到 max_pages。
有更多结果却返回空、重复或倒退游标时抛出 `ResponseError`。

四类响应共有 view/order/cursor/next_cursor/has_more/total/size/generated_at。
前三类另含 nf；bv/stnb 含 `den: LevelValues`、`total_den`，用于进度条分母。
RankEntry 的 `scores` 和 `videos` 均为 `RankingColumns`：官方 JSON 使用下划线键，
如 `beg_time`、`beg_3bvs`，模型导出会保留这些键；videos 的值为录像 ID。
`delta` 为主榜较昨日的升降值，新进榜可为 None。
STNBEntry 的 `best` 各级可为空，非空时含 vid/time_ms/nf/ct。
AreaEntry 包含地区人数、活跃度、power/activity、best_rank、wins_7d/videos_7d 及 best 玩家简卡。
额外字段按 APIModel 机制保留；classic 接受已有称号对象、字符串或 None。

## 用户身份与用户 API

`Client` / `AsyncClient` 的可选 `user_token` 用于用户接口，亦可通过可读写属性
`api.user_token` 更新或设为 None。缺少 token 时，用户接口在请求前抛出 `ValueError`。
公开数据请求及录像下载不附加 Bearer token，API key 始终携带。

| 方法 | 请求 | 返回模型 |
| --- | --- | --- |
| `login(username, password)` | POST login，JSON username/password | `LoginResponse` |
| `me()` | GET me | `MeResponse` |
| `follow(uid)` | POST follow，JSON uid | `MutationResponse` |
| `unfollow(uid)` | POST unfollow，JSON uid | `MutationResponse` |
| `follow_list(*, page=1)` | GET follow_list | `FollowListResponse` |
| `fan_list(*, page=1)` | GET fan_list | `FollowListResponse` |
| `messages(*, page=1, type="all", size=15)` | GET messages | `MessagesResponse` |
| `send_message(to, content)` | POST send_message，JSON to/content | `SendMessageResponse` |

异步客户端的这些方法均使用 await。登录要求非空用户名和密码，保留原始内容，
密码允许空白字符；密码不会保存在客户端状态。
成功后 `LoginResponse.token` 自动写入当前客户端，失败时保留原 token。
响应还含 token_type/expires_in/user，token 有效期 7 天，服务端允许多端 token 并存。
token 不会出现在模型 repr 中，但显式 model_dump / model_dump_json 会包含原值，便于调用方自行持久化。
失效或过期按服务端返回 401，调用方重新登录；SDK不自动刷新或重试登录。

MeResponse.user 为 CurrentUser，含 id/username/role/chinese_name/english_name/sex/area、
avatar_url/military_title/last_login_time/rank、scores/scores_nf/stnb/stnb_nf。
rank 未上榜时为 None；成绩复用原有 Scores，STNB 各级为 PersonalSTNB 或 None，
包含 stnb/video_id/time/nf。时间与原接口单位一致，不含 QQ、邮箱和 IP。

关注 / 粉丝列表只对应 token 所属用户，page 为从 1 开始的整数，每页 20 条。
FollowUser 含姓名、性别、avatar_url/create_time/title/classic，create_time 是关注时间。
关注与取关均通过 MutationResponse.ok 返回状态，业务上限与黑名单等由服务端检查。

messages 的 type 为 all/system/private/sent，page 从 1 起。
size 为 15 的整数倍，支持上限 100，默认 15；服务端页锚为 15，SDK不自动迭代消息页。
Message 的 sender 对应 JSON `from`，recipient 对应 `to`，两者均可为 None。
is_read/is_system/create_time/content/sent 保留官方值；sent=true 时 is_read 表示对方是否已读。
content 中的站内链接标记按原样保留，渲染由调用方决定。
发送私信的 to 必须为正整数，content 必须非空；原文交给服务器，超过 200 字由服务端截断。
SendMessageResponse 含 ok/id。关注、取关、发信都是真实写操作，服务端的维护模式、频控、
敏感词和黑名单规则原样生效。超时或 HTTP 错误不会自动重试，避免重复执行。

## 帖子接口

`post_info` 按 ID 返回正常帖的公开基本信息，最多 50 个 ID；已删除帖和待审帖不返回。
响应为 `PostInfoResponse(generated_at, items: list[Post])`，缺失 ID 不生成占位对象。

`post_search` 只对帖子标题作包含匹配，不搜索正文、回复或作者名。
`keyword` 必须为 1–30 字的非空字符串，不能全为空白；客户端原样传递字符串，
`%`、`_` 等通配符由官方接口按字面处理。`cursor` 首次可省略或传 0。
每页固定 20 条，没有 `size` 参数；结果按 ID 倒序排列，后续传入服务端 `next_cursor`。
`has_more=False` 时 `next_cursor=None`，搜索无结果时 `items=[]`。

`iter_posts` 惰性请求，持续传递同一个关键词；`has_more=False`、达到 `max_pages`
或调用方停止消费时结束。后续游标必须为正且严格递减，
服务端在 `has_more=True` 时返回空、重复或增大的游标会触发 `ResponseError`，防止重复翻页。
首次响应的 0 游标表示从最新帖子开始，不参与递减比较。
这些方法复用现有连接、2 秒数据请求间隔和异常类型。

```python
posts = api.post_info([362, 177])
page = api.post_search("扫雷")
for post in api.iter_posts("扫雷", max_pages=2):
    print(post.id, post.title, post.update_time, post.last_reply_time)
```

帖子接口不提供正文或回复内容。正文请引导用户访问官方 `https://saolei.wang/bbs/{id}`，
本包不会请求或解析该网页。

## 模型

所有模型可从 `saolei_api` 导入，继承 `APIModel` / Pydantic `BaseModel`。
属性名为 snake_case；JSON 名称保留为别名。
额外字段使用 `extra="allow"` 保留；缺失必需字段或不兼容类型会触发 `ResponseError`。
`VideoInfo` 的 `signature`、`metrics` 和 `file_url` 允许上游省略，缺省为 `None`。

| 官方字段 | Python 属性 | 说明 |
| --- | --- | --- |
| `generatedAt` | `generated_at` | 响应生成时间，Unix 秒 |
| `maxVideoId` / `maxUserId` | `max_video_id` / `max_user_id` | 增量同步 ID 上界 |
| `realTime` | `real_time` | 录像用时，毫秒 |
| `board3bv` | `board_3bv` | 盘面 3BV |
| `3bvs` | `three_bvs` | 官方整数形式的 3BVS，原样保留 |
| `3bvsVideoId` | `three_bvs_video_id` | 该成绩关联的录像 ID |
| `scoresNf` | `scores_nf` | NF 成绩体系 |
| `status` | `status` | 录像列表 / 详情共有的审核状态整数，0=已屏蔽、10=待审、20=已通过 |
| `noRecord` | `no_record` | 运气盘标记；上游未返回时为 `False` |
| `hash2` | `hash2` | 文件 SHA256 的前 96 位（十六进制摘要前 24 字符），历史存量未回填时可为 None |
| `avatarUrl` | `avatar_url` | 玩家详情 / 简表的完整头像 URL，旧响应缺失时为 None |
| `fileUrl` | `file_url` | 官方下载地址，兼容字段省略的旧响应，缺省为 `None` |
| `beg3bvs` / `sum3bvs` 等 | `beg_3bvs` / `sum_3bvs` 等 | 玩家简表的 3BVS 成绩 |

- `StatsResponse`：`generated_at`、`stats: SiteStats`、`max_video_id`、`max_user_id`。
- `VideoListResponse`：`cursor`、`next_cursor: int | None`、`has_more`、`size`、`generated_at`、`items: list[Video]`。
- `VideoInfoResponse`：`generated_at`、`items: list[VideoInfo]`。
- `UserInfoResponse`：`generated_at`、`users: list[UserInfo]`。
- `UserListResponse`：`generated_at`、`users: list[UserSummary]`。
- `PostInfoResponse`：`generated_at`、`items: list[Post]`。
- `PostSearchResponse`：`cursor`、`next_cursor: int | None`、`has_more`、`keyword`、`size`、`generated_at`、`items: list[Post]`。

`Video` 和 `VideoInfo` 都包含必需的 `status: int`；未知状态整数也会保留。
`noRecord` 在 0.4.1 之后加入；上游未返回该字段时模型按 `False` 处理。
`VideoInfo` 在 `Video` 上增加 `signature`、`metrics`、`file_url`。
无回放指标时 `metrics=None`；指标中的 `cl`、`cl_left`、`cl_right`、`cl_double`、`ce`、
`path`、`ioe`、`stnb` 均可为空。`signature` / `file_url` 也接受 `None`。
其他未知指标仍会在模型和 JSON 导出中保留。

v0.4.3 期间存在省略 `fileUrl` 的响应；2026-12-03 的官方文档与实测响应重新提供该字段。
录像 ID 始终可作为下载引用。
`VideoInfo.download_reference` 优先返回非空的 `file_url`，否则返回 ID 的十进制字符串，
可直接传给 `download_videos`。`file_url` 仍兼容旧数据：
旧版 `https://saolei.wang/videos/YYYY/MM/DD/filename` 归一化为后缀，
`/video/download/` 地址保留或补成官方绝对地址。
省略、空字符串和 `None` 都归一化为 `None`；其他无法识别的字符串也不会被模型拒绝，
而是留待 `download_videos` 严格校验，避免响应格式变化让整批 `video_info` 解析失败。
`model_dump()`、`model_dump(by_alias=True)` 和 JSON 导出都返回保存的引用，不含 `download_reference`。

`UserInfo.scores` / `scores_nf` 包含 `beg`、`int`、`exp: LevelScore` 和 `sum: TotalScore`。
`LevelScore` 包含 `time`、`time_video_id`、`three_bvs`、`three_bvs_video_id`；
总成绩不包含录像 ID。`UserSummary.scores: SummaryScores` 是官方简表的 8 项平铺成绩。
录像 ID 为 0 时表示没有关联录像；`banned=True` 为官方公开的封禁标志。

`Post` 的字段为 `id`、`title`、`board`、`user_id`、`user_name`、`post_time`、
`update_time`、`last_reply_time`、`replies`、`clicks`、`pinned`、`nice`、`locked`。
`board` 为分类整数：0=公告、1=技术、2=杂谈、3=问答；未知分类整数仍会保留。
三个时间字段均为 Unix 秒：`post_time` 是发布时间，`update_time` 是最后编辑或管理操作时间，
`last_reply_time` 是最后回复时间，三者不可混用。`replies` 为评论数，`clicks` 为点击数，
`pinned` / `nice` / `locked` 分别表示置顶 / 加精 / 锁定。

### 单位

不转换时间、成绩、负值标志或缺失成绩的服务端占位值。
官方录像文档给出的 3BVS 公式为 `ROUND(board_3bv * 1e6 / real_time)`，
其中 `real_time` 单位为毫秒，因此整数 4900 对应 4.900 3BV/s。
负值表示成绩不被站内承认：no_record=true 表示上传时低于级别下限
（初级 3BV<2、中级<30、高级<100）的运气盘，全部成绩不参与排行 / 纪录。
no_record=false 时，3BV 低于有效统计界限（初级<10、中高级<4）也会产生负 3BVS。
不能直接取绝对值后忽略这些标志。
模型保留整数，便于和服务端数据精确对照。

`metrics` 使用站内 flop 的统计口径；`path` 按每格 16px 计算。
这些字段可能与其他网站或解析器的统计不同。

### 序列化

```python
result = api.user_info([1, 2])
python_data = result.model_dump()  # snake_case
upstream_data = result.model_dump(by_alias=True)  # 官方 JSON 字段名
json_text = result.model_dump_json(by_alias=True)
```

## 录像文件批量下载

```python
references = [328090, "328091", "2025/07/31/6d58634fbe0987003dda90f4a68944a7.avf"]
files = api.download_videos(references)  # 异步客户端使用 await
```

输入必须是序列，不能传单个字符串。首选引用是正整数录像 ID 或十进制 ID 字符串，
客户端据此请求 `https://saolei.wang/video/download/{id}`；布尔值、零和负数不接受。
为兼容已保存的旧数据，元素也可为旧后缀 `YYYY/MM/DD/filename`
（拼接为 `https://saolei.wang/videos/{后缀}`）或官方
`https://saolei.wang/video/download/{id}` 下载地址（可带文件名段或查询参数）。
旧后缀必须包含有效的四位年份、两位月份、两位日期和文件名；
文件名接受英文字母、数字、下划线、连字符和点，首字符必须为字母或数字。
官方下载地址只允许 `https`、主机 `saolei.wang`、`/video/download/` 路径和安全的查询字符；
其他主机、协议、片段、路径跳转、反斜杠和旧 `/videos/` 地址上的查询参数都不接受。
整批输入在第一个请求前完成校验，避免下载半批后才发现参数错误或把 API key 发往其他主机。

按 ID 下载时 URL 不含文件名，录像扩展名应读取响应的 `Content-Disposition`。
复用已有 HTTPX 连接，使用同站点的 API key；不跟随重定向。
同步返回 `list[bytes]`，异步 `await` 后也返回 `list[bytes]`；每个元素实际是
`VideoFile`（`bytes` 的子类），当响应带 `Content-Disposition` 时 `file.name`
为服务器提供的安全文件名，否则为 `None`。
结果按输入顺序排列，保留重复项；空序列不请求网络并返回 `[]`。
文件全部读入内存，不自动落盘；内存占用随本批文件总大小增长。

下载默认每 0.4 秒开始一个请求，使用独立于数据接口的计时器。
同一实例的不同批次共享下载计时器，数据查询仍维持原有 2 秒间隔。
该节流只覆盖当前实例，官方文件下载上限为全站 10 次/秒，多个实例 / 进程仍需协调。
首个失败请求会立即抛出与数据接口一致的异常，`endpoint` 为 `videos/<后缀>`
或 `video/download/<ID>`，不包含查询参数；
后续文件不会请求，不自动重试，也不返回已下载部分。
异步取消会立即传播并释放等待锁，不影响客户端后续使用。

## 错误

| 异常 | 触发条件 | 可读取字段 |
| --- | --- | --- |
| `SaoleiError` | 包异常基类 | — |
| `AuthenticationError(APIError)` | HTTP 401 / 403 | `status_code`, `endpoint` |
| `RateLimitError(APIError)` | HTTP 429 | `status_code`, `endpoint`, `retry_after` |
| `APIError` | 其他非 2xx 状态，包括重定向 | `status_code`, `endpoint` |
| `TransportError` | HTTPX 连接、读取、超时等请求错误 | — |
| `ResponseError` | 无效 JSON、格式不兼容或不推进的游标 | 消息末尾附带不兼容字段的位置与错误类型，不含响应正文 |

`retry_after` 可解析 HTTP `Retry-After` 的秒数或日期形式；缺失或不可解析时为 `None`。
异常消息不包含请求头、服务端响应正文或 key。HTTPX 的自定义日志仍由应用自行配置。

```python
from saolei_api import AuthenticationError, RateLimitError, SaoleiError

try:
    result = api.stats()
except AuthenticationError:
    print("请检查 API key")
except RateLimitError as exc:
    print("稍后重试，建议等待秒数：", exc.retry_after)
except SaoleiError as exc:
    print(exc)
```

## 使用边界

官方上限为每合作方 60 次/分钟，建议全量同步低于 30 次/分钟、增量同步每小时一次。
本包仅封装官方文档中的 17 个接口和录像文件下载，不抓取站内页面或未公开端点。
录像目录 / 详情 / 文件的全量、增量或轮询同步仅限持合作 Key 且已向站长报备方式的合作站点，
普通第三方服务不得批量拉取录像数据。
下载引用默认取录像 ID，`download_videos` 遵守单实例默认下载间隔；全局额度由调用方协调。
引用数据请标注 **扫雷网 saolei.wang**；API key 应通过环境变量或应用秘密管理传入。

离线样本位于 `tests/fixtures/`，来自官方文档示例，数据来源为扫雷网。
真实验证工具为 `tools/verify_live.py`，默认最多 25 次只读 API 请求，验证 9 个公开接口、
四类排行榜、玩家筛选、分页和搜索结束游标。
列表中的已屏蔽录像不会传给省略这些录像的详情接口，必要时使用官方示例 ID 验证详情，不执行 ID 扫描。
增加 `--download-videos` 可额外验证最多 4 次录像文件下载（同步 / 异步各最多 2 个）。
显式增加 `--user-api` 并设置 SAOLEI_USER_TOKEN 可再执行最多 5 次只读用户 API 请求。
验证工具不会调用 login/follow/unfollow/send_message；未提供用户 token 时，用户 API 仅通过离线测试验证。

文档样例与实际结构的调查及 fixture 来源见 [调查记录](research/README.md)。

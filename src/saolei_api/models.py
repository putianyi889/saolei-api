"""Models for the documented public v1 endpoints. Values retain upstream units."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from ._files import normalize_file_url

Level = Literal["beg", "int", "exp"]
RankingView = Literal["rank", "bv", "stnb", "area"]
MessageType = Literal["all", "system", "private", "sent"]


class APIModel(BaseModel):
    """Accept upstream aliases, expose snake_case, and preserve future fields."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="allow")


class SiteStats(APIModel):
    user_total: int
    ranked_total: int
    video_total: int
    video_comment_total: int
    bbs_topic_total: int
    bbs_reply_total: int
    practice_total: int


class StatsResponse(APIModel):
    generated_at: int
    stats: SiteStats
    max_video_id: int
    max_user_id: int


class Video(APIModel):
    id: int
    level: Level
    user_id: int
    user_name: str
    hash: str
    status: int
    upload_time: int
    review_time: int
    real_time: int
    board_3bv: int = Field(alias="board3bv")
    three_bvs: int = Field(alias="3bvs")
    nf: bool
    software: str
    version: str
    # Upstream added this after 0.4.0; older responses omit it, so default to False.
    no_record: bool = Field(default=False, alias="noRecord")
    # First 96 bits of SHA256; historical rows may omit it or return null during backfill.
    hash2: str | None = None


class VideoMetrics(APIModel):
    cl: int | None = None
    cl_left: int | None = None
    cl_right: int | None = None
    cl_double: int | None = None
    ce: int | None = None
    path: float | None = None
    ioe: float | None = None
    stnb: float | None = None


class VideoInfo(Video):
    # Older upstream responses may omit fileUrl and replay metrics.
    signature: str | None = None
    metrics: VideoMetrics | None = None
    file_url: str | None = None

    @field_validator("file_url")
    @classmethod
    def file_url_suffix(cls, value: str | None) -> str | None:
        """Normalize legacy /videos/ URLs; keep other official references as-is."""
        return normalize_file_url(value)

    @property
    def download_reference(self) -> str:
        """Use the video ID when upstream does not supply a file reference."""
        return self.file_url or str(self.id)


class VideoListResponse(APIModel):
    cursor: int
    # The last page of a catalogue returns a null end cursor.
    next_cursor: int | None
    has_more: bool
    size: int
    generated_at: int
    items: list[Video]


class VideoInfoResponse(APIModel):
    generated_at: int
    items: list[VideoInfo]


class LevelScore(APIModel):
    time: int
    time_video_id: int
    three_bvs: int = Field(alias="3bvs")
    three_bvs_video_id: int = Field(alias="3bvsVideoId")


class TotalScore(APIModel):
    time: int
    three_bvs: int = Field(alias="3bvs")


class Scores(APIModel):
    beg: LevelScore
    int: LevelScore
    exp: LevelScore
    sum: TotalScore


class SummaryScores(APIModel):
    beg_time: int
    beg_3bvs: int = Field(alias="beg3bvs")
    int_time: int
    int_3bvs: int = Field(alias="int3bvs")
    exp_time: int
    exp_3bvs: int = Field(alias="exp3bvs")
    sum_time: int
    sum_3bvs: int = Field(alias="sum3bvs")


class UserSummary(APIModel):
    id: int
    name: str
    english_name: str
    sex: int
    area: str
    registered_at: int
    banned: bool
    scores: SummaryScores
    avatar_url: str | None = None


class UserInfo(APIModel):
    id: int
    name: str
    english_name: str
    sex: int
    area: str
    registered_at: int
    banned: bool
    scores: Scores
    scores_nf: Scores
    signatures: list[str]
    avatar_url: str | None = None


class UserInfoResponse(APIModel):
    generated_at: int
    users: list[UserInfo]


class UserListResponse(APIModel):
    generated_at: int
    users: list[UserSummary]


class Post(APIModel):
    """Public post metadata; the API does not provide post bodies or replies."""

    id: int
    title: str
    board: int
    user_id: int
    user_name: str
    post_time: int
    update_time: int
    last_reply_time: int
    replies: int
    clicks: int
    pinned: bool
    nice: bool
    locked: bool


class PostInfoResponse(APIModel):
    generated_at: int
    items: list[Post]


class PostSearchResponse(APIModel):
    cursor: int
    next_cursor: int | None
    has_more: bool
    keyword: str
    size: int
    generated_at: int
    items: list[Post]


class SearchUser(APIModel):
    id: int
    name: str
    english_name: str
    area: str
    avatar: str
    title: str


class UserSearchResponse(APIModel):
    generated_at: int
    keyword: str
    size: int
    users: list[SearchUser]


class ClassicTitle(APIModel):
    name: str
    color: str


class RankingColumns(APIModel):
    # Ranking JSON uses snake_case keys, unlike user_info/user_list score keys.
    beg_time: int = Field(alias="beg_time")
    beg_3bvs: int = Field(alias="beg_3bvs")
    int_time: int = Field(alias="int_time")
    int_3bvs: int = Field(alias="int_3bvs")
    exp_time: int = Field(alias="exp_time")
    exp_3bvs: int = Field(alias="exp_3bvs")
    sum_time: int = Field(alias="sum_time")
    sum_3bvs: int = Field(alias="sum_3bvs")


class PlayerRankingEntry(APIModel):
    rank: int
    id: int
    name: str
    english_name: str
    sex: int
    title: str
    classic: ClassicTitle | str | None = None


class RankEntry(PlayerRankingEntry):
    scores: RankingColumns
    videos: RankingColumns
    delta: int | None = None


class BVEntry(PlayerRankingEntry):
    beg: int
    exp: int
    total: int
    int: int


class LevelValues(APIModel):
    beg: float
    int: float
    exp: float


class STNBBest(APIModel):
    vid: int
    time_ms: int
    nf: bool
    ct: int


class STNBBests(APIModel):
    beg: STNBBest | None
    int: STNBBest | None
    exp: STNBBest | None


class STNBEntry(PlayerRankingEntry):
    beg: float
    int: float
    exp: float
    total: float
    best: STNBBests


class AreaBest(APIModel):
    id: int
    name: str
    english_name: str
    exp_time: int
    sum_time: int


class AreaEntry(APIModel):
    rank: int
    area: str
    players: int
    active: int
    power: float
    activity: float
    best_rank: int | None
    wins_7d: int = Field(alias="wins7d")
    videos_7d: int = Field(alias="videos7d")
    best: AreaBest | None


class RankingPage(APIModel):
    view: RankingView
    order: str
    cursor: int
    next_cursor: int | None
    has_more: bool
    total: int
    size: int
    generated_at: int


class RankResponse(RankingPage):
    view: Literal["rank"]
    nf: bool
    rows: list[RankEntry]


class BVResponse(RankingPage):
    view: Literal["bv"]
    nf: bool
    den: LevelValues
    total_den: float
    rows: list[BVEntry]


class STNBResponse(RankingPage):
    view: Literal["stnb"]
    nf: bool
    den: LevelValues
    total_den: float
    rows: list[STNBEntry]


class AreaResponse(RankingPage):
    view: Literal["area"]
    rows: list[AreaEntry]


RankingResponse = RankResponse | BVResponse | STNBResponse | AreaResponse
RankingEntry = RankEntry | BVEntry | STNBEntry | AreaEntry


class LoginUser(APIModel):
    id: int
    username: str


class LoginResponse(APIModel):
    token: str = Field(repr=False)
    token_type: str
    expires_in: int
    user: LoginUser


class PersonalSTNB(APIModel):
    stnb: float
    video_id: int
    time: int
    nf: bool


class PersonalSTNBs(APIModel):
    beg: PersonalSTNB | None
    int: PersonalSTNB | None
    exp: PersonalSTNB | None


class CurrentUser(APIModel):
    id: int
    username: str
    role: int
    chinese_name: str
    english_name: str
    sex: int
    area: str
    avatar_url: str
    military_title: str
    last_login_time: int
    rank: int | None
    scores: Scores
    scores_nf: Scores
    stnb: PersonalSTNBs
    stnb_nf: PersonalSTNBs


class MeResponse(APIModel):
    user: CurrentUser


class MutationResponse(APIModel):
    ok: bool


class FollowUser(APIModel):
    id: int
    chinese_name: str
    english_name: str
    sex: int
    avatar_url: str
    create_time: int
    title: str
    classic: ClassicTitle | str | None


class FollowListResponse(APIModel):
    rows: list[FollowUser]
    total: int
    page: int
    has_more: bool


class MessagePeer(APIModel):
    id: int
    chinese_name: str
    english_name: str
    title: str


class Message(APIModel):
    id: int
    content: str
    is_read: bool
    is_system: bool
    create_time: int
    sender: MessagePeer | None = Field(alias="from")
    recipient: MessagePeer | None = Field(alias="to")
    sent: bool


class MessagesResponse(APIModel):
    messages: list[Message]
    has_more: bool
    total: int
    page_size: int
    type: MessageType
    page: int


class SendMessageResponse(MutationResponse):
    id: int

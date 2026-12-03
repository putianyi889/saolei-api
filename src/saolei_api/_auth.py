"""Per-client user-token state shared by sync and async clients."""

from ._core import credential
from .exceptions import ResponseError
from .models import LoginResponse


class UserSession:
    def __init__(self, user_token: str | None = None) -> None:
        self.user_token = user_token

    @property
    def user_token(self) -> str | None:
        return self._user_token

    @user_token.setter
    def user_token(self, value: str | None) -> None:
        self._user_token = credential(value, "user_token") if value is not None else None

    def _authorization(self, required: bool) -> dict[str, str]:
        if not required:
            return {}
        if self._user_token is None:
            raise ValueError("user_token is required; call login() or supply a Bearer token")
        return {"Authorization": f"Bearer {self._user_token}"}

    def _remember_login(self, result: LoginResponse) -> LoginResponse:
        try:
            self.user_token = result.token
        except ValueError:
            raise ResponseError("login returned an invalid Bearer token") from None
        return result

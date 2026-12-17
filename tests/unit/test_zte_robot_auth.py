import pytest

from datasheet_agent.adapters import zte_robot_auth as robot_auth
from datasheet_agent.adapters.zte_robot_auth import (
    RobotConfig,
    get_robot_credentials,
)


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    robot_auth._CACHE.update({"emp_no": "", "token": "", "expires_at": 0.0})


def test_robot_config_completeness_requires_all_six_keys() -> None:
    base = dict(
        app_id="a",
        sec_key="s",
        access_key="k",
        robot_id="r",
        digital_account_id="d",
        verify_secret="v",
    )
    assert RobotConfig(**base).complete
    assert not RobotConfig(**{**base, "app_id": ""}).complete


def test_get_robot_credentials_rejects_incomplete_config() -> None:
    with pytest.raises(RuntimeError, match="配置不完整"):
        get_robot_credentials(RobotConfig(app_id="only"))


def test_get_robot_credentials_caches_token(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_request(config: RobotConfig) -> str:
        calls.append(config.robot_id)
        return "token-value"

    monkeypatch.setattr(robot_auth, "request_uac_token", fake_request)
    config = RobotConfig(
        app_id="a",
        sec_key="s",
        access_key="k",
        robot_id="your-robot-id",
        digital_account_id="d",
        verify_secret="v",
    )
    first = get_robot_credentials(config)
    second = get_robot_credentials(config)
    assert first == second == ("your-robot-id", "token-value")
    assert calls == ["your-robot-id"]

import pytest
from pydantic import ValidationError

from chupitobot.config import Settings


def test_carga_los_valores_del_entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    settings = Settings()
    assert settings.bot_token == "123:abc"
    assert settings.mode == "polling"
    assert settings.retention_days == 30


def test_modo_webhook_exige_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("MODE", "webhook")
    with pytest.raises(ValidationError, match="WEBHOOK_URL"):
        Settings()


def test_falta_el_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

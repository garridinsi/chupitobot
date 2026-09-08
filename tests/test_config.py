import logging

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


def test_webhook_sin_secreto_avisa_en_el_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Sin el secreto, Telegram no valida quién llama a la URL del webhook (revisión final
    §4). Debe avisar, pero arrancar: es un `logger.warning`, no un error.
    """
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("MODE", "webhook")
    monkeypatch.setenv("WEBHOOK_URL", "https://ejemplo.com/telegram")
    monkeypatch.delenv("WEBHOOK_SECRET_TOKEN", raising=False)
    with caplog.at_level(logging.WARNING):
        settings = Settings()
    assert settings.mode == "webhook"
    assert "WEBHOOK_SECRET_TOKEN" in caplog.text


def test_sin_super_admin_ids_nadie_es_superadmin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.delenv("SUPER_ADMIN_IDS", raising=False)
    settings = Settings()
    assert settings.super_admin_id_set == frozenset()
    assert settings.es_super_admin(7) is False
    assert settings.es_super_admin(0) is False


def test_super_admin_ids_tolera_espacios_y_entradas_vacias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("SUPER_ADMIN_IDS", " 111, 222,,  333 ,")
    settings = Settings()
    assert settings.super_admin_id_set == frozenset({111, 222, 333})
    assert settings.es_super_admin(111) is True
    assert settings.es_super_admin(999) is False


def test_super_admin_ids_con_entrada_no_numerica_falla_el_arranque(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("SUPER_ADMIN_IDS", "111,abc,333")
    with pytest.raises(ValidationError, match="SUPER_ADMIN_IDS"):
        Settings()


def test_webhook_con_secreto_no_avisa(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("MODE", "webhook")
    monkeypatch.setenv("WEBHOOK_URL", "https://ejemplo.com/telegram")
    monkeypatch.setenv("WEBHOOK_SECRET_TOKEN", "shh")
    with caplog.at_level(logging.WARNING):
        Settings()
    assert "WEBHOOK_SECRET_TOKEN" not in caplog.text

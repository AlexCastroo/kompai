"""Hito 11: cuentas (uno o varios móviles, su Drive) en la configuración."""

import json

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.domain.accounts import AccountDirectory

MADRE = {"phones": ["34611111111", "34622222222"]}
DRIVE = {"google_refresh_token": "t0ken", "drive_root_folder_id": "ROOT"}


def settings(accounts: dict, environment: str = "test") -> Settings:
    return Settings(_env_file=None, environment=environment, kompai_accounts=accounts)


def directory(accounts: dict, environment: str = "test") -> AccountDirectory:
    return AccountDirectory.from_settings(settings(accounts, environment))


def test_two_phones_one_account():
    d = directory({"madre": MADRE, "alex": {"phones": ["34600000001"]}})

    assert d.for_phone("34611111111").name == "madre"
    assert d.for_phone("34622222222").name == "madre"
    assert d.for_phone("34600000001").name == "alex"
    assert d.for_phone("34699999999") is None
    assert sorted(d.names()) == ["alex", "madre"]


def test_dev_without_accounts_each_phone_is_its_own_account():
    account = directory({}, environment="development").for_phone("34655555555")

    assert account.name == "34655555555"
    assert account.has_drive is False


def test_with_accounts_dev_also_rejects_unknown_numbers():
    assert directory({"madre": MADRE}, environment="development").for_phone("34655555555") is None


def test_production_without_accounts_does_not_start():
    with pytest.raises(ValidationError, match="KOMPAI_ACCOUNTS"):
        settings({}, environment="production")


@pytest.mark.parametrize(
    "bad",
    [
        {"Madre": MADRE},  # mayúsculas en el nombre
        {"madre con espacio": MADRE},
        {"madre": {"phones": ["+34 611 111 111"]}},  # con + o espacios: nunca respondería
        {"madre": MADRE, "otra": {"phones": ["34611111111"]}},  # un número en dos cuentas
        {"madre": {"phones": []}},
        {"madre": {**MADRE, "google_refresh_token": "t"}},  # Drive a medias
        {"madre": {**MADRE, "drive_root_folder_id": "R"}},
    ],
)
def test_invalid_accounts_do_not_start(bad):
    with pytest.raises(ValidationError):
        settings(bad)


def test_has_drive_and_json_from_env(monkeypatch):
    monkeypatch.setenv("KOMPAI_ACCOUNTS", json.dumps({"alex": {"phones": ["34600000001"], **DRIVE}}))

    s = Settings(_env_file=None)

    assert AccountDirectory.from_settings(s).for_phone("34600000001").has_drive is True
    assert "t0ken" not in repr(s)  # el token es secreto
    assert s.kompai_accounts["alex"].google_refresh_token.get_secret_value() == "t0ken"


# --- Revisión final ---


def test_config_errors_do_not_show_secrets():
    # Un KOMPAI_ACCOUNTS mal escrito sale en el log del contenedor: sin tokens ni contraseñas.
    bad = {"madre": {"phones": ["+34611111111"], "google_refresh_token": "SECRETOTOKEN", "drive_root_folder_id": "R"}}
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, database_url="postgresql+asyncpg://k:CLAVEDB@db/k", kompai_accounts=bad)
    assert "SECRETOTOKEN" not in str(exc.value) and "CLAVEDB" not in str(exc.value)
    assert "dígitos" in str(exc.value)  # el mensaje sigue siendo claro


def test_drive_login_prints_the_account_ready_to_paste():
    from scripts.drive_login import account_entry

    line = account_entry("madre", ["34611111111"], "1//tok", "ROOT")

    assert json.loads(line) == {
        "madre": {"phones": ["34611111111"], "google_refresh_token": "1//tok", "drive_root_folder_id": "ROOT"}
    }

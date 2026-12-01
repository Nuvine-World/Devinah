import pytest
from pydantic import ValidationError

from devinah.core.config import Settings


def test_environment_overrides_dotenv(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("DEVINAH_OLLAMA_MODEL=qwen3:4b\n")
    monkeypatch.setenv("DEVINAH_OLLAMA_MODEL", "qwen3:8b")
    assert Settings(_env_file=env_file).ollama_model == "qwen3:8b"


@pytest.mark.parametrize("timeout", [0, -1, 31])
def test_timeout_is_bounded(timeout):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, dependency_timeout_seconds=timeout)


def test_database_url_is_validated_and_hidden():
    settings = Settings(_env_file=None, database_url="postgresql://user:private@localhost/devinah")
    assert "private" not in repr(settings)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="https://localhost/database")

import pytest

from ask_repo.config import Settings


def test_settings_reads_database_url_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ALLOWED_REPOSITORY_ROOT", ".")

    settings = Settings.from_env()

    assert settings.database_url == "sqlite+pysqlite:///:memory:"
    assert settings.allowed_repository_root is not None


def test_settings_rejects_a_missing_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ALLOWED_REPOSITORY_ROOT", ".")

    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings.from_env()


def test_settings_repr_does_not_show_database_url():
    settings = Settings(database_url="postgresql+psycopg://user:secret@localhost/db")

    assert "secret" not in repr(settings)


def test_settings_rejects_missing_allowed_repository_root(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.delenv("ALLOWED_REPOSITORY_ROOT", raising=False)

    with pytest.raises(ValueError, match="ALLOWED_REPOSITORY_ROOT"):
        Settings.from_env()


def test_settings_rejects_non_directory_repository_root(monkeypatch, tmp_path):
    file_path = tmp_path / "not-a-directory.txt"
    file_path.write_text("text", encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ALLOWED_REPOSITORY_ROOT", str(file_path))

    with pytest.raises(ValueError, match="not an existing directory"):
        Settings.from_env()

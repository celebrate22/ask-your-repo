from sqlalchemy import inspect

from ask_repo.api.app import create_app_from_env


def test_app_from_env_configures_database_and_repository_root(monkeypatch, tmp_path):
    database_file = tmp_path / "ask-repo.sqlite3"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_file.as_posix()}")
    monkeypatch.setenv("ALLOWED_REPOSITORY_ROOT", str(tmp_path))

    app = create_app_from_env()

    assert app.state.allowed_repository_root == tmp_path.resolve()
    assert "repositories" in inspect(app.state.engine).get_table_names()
    app.state.engine.dispose()

import importlib.util
from pathlib import Path
from types import ModuleType

import keyring
import pytest

from triconfig import load_config

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = REPO_ROOT / "examples"


def _load_example(name: str) -> ModuleType:
    path = EXAMPLES_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"triconfig_example_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_root_example(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERVICE_API_TOKEN", "secret-token")
    root = _load_example("root")
    path = EXAMPLES_DIR / "root.yaml"

    loaded = load_config(root.AppConfig, [path])
    config = loaded.config

    assert loaded.loaded_paths == (path.resolve(),)
    assert [(job.name, job.command, job.timeout_seconds, job.retries) for job in config.jobs] == [
        ("cleanup", "./cleanup.sh --region eu-west-1", 60, 3),
        ("publish", "./publish.sh --region eu-west-1", 120, 3),
    ]
    assert config.api_token == "secret-token"
    assert config.log_level == "info"

    monkeypatch.setenv("APP_LOG_LEVEL", "debug")
    assert load_config(root.AppConfig, [path]).config.log_level == "debug"


def test_scoped_example() -> None:
    scoped = _load_example("scoped")
    path = EXAMPLES_DIR / "scoped.yaml"
    loaded = load_config(scoped.ScopedConfig, [path])
    config = loaded.config

    assert loaded.loaded_paths == (path.resolve(),)
    assert [(service.name, service.health, service.metrics) for service in config.services] == [
        ("api", "https://api.example.com:8080/api/health", "https://api.example.com:8080/metrics"),
        (
            "worker",
            "https://worker.example.com:9090/api/v2/health",
            "https://worker.example.com:9090/api/v2/worker-metrics",
        ),
    ]


def test_import_example() -> None:
    import_example = _load_example("import")
    loaded = load_config(import_example.ImportConfig, [EXAMPLES_DIR / "import-main.json"])
    config = loaded.config

    assert config.name == "main"
    assert [(entry.name, entry.order) for entry in config.entries] == [
        ("base", 10),
        ("shared", 22),
        ("x", 30),
        ("main", 40),
    ]
    assert config.imports == (Path("import-base.json"), Path("import-x.json"))
    assert loaded.loaded_paths == (
        (EXAMPLES_DIR / "import-main.json").resolve(),
        (EXAMPLES_DIR / "import-base.json").resolve(),
        (EXAMPLES_DIR / "import-x.json").resolve(),
    )


def test_advanced_example_round_trips(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    monkeypatch.setenv("TRICONFIG_EXAMPLE_DB_SCHEMA", "reporting")
    monkeypatch.delenv("TRICONFIG_EXAMPLE_LOG_LEVEL", raising=False)
    monkeypatch.setattr(keyring, "get_password", lambda _service, _user: "keyring-secret")
    advanced = _load_example("advanced")
    path = EXAMPLES_DIR / "advanced.json"

    loaded = load_config(advanced.AdvancedConfig, [path])
    config = loaded.config

    assert loaded.loaded_paths == (path.resolve(),)
    assert config.user_variable_values == {
        "DB_USER": "analytics",
        "DB_PASSWORD": "keyring-secret",
        "DB_SCHEMA": "reporting",
        "DB_NAME": "analytics",
    }
    assert config.log_level == "info"
    assert [type(database).__name__ for database in config.databases] == [
        "PrimaryDatabase",
        "SecondaryDatabase",
        "SecondaryDatabase",
    ]
    assert [
        (database.type, database.name, getattr(database, "priority", None), database.timeout_seconds)
        for database in config.databases
    ] == [
        ("primary", "db-p1", None, 10),
        ("secondary", "db-r1", 10, 30),
        ("secondary", "db-r2", 20, 30),
    ]
    assert [database.connection_url for database in config.databases] == [
        "postgresql://analytics:keyring-secret@db-p1.production.example.com:5432/analytics?schema=reporting",
        "postgresql://analytics:keyring-secret@db-r1.production.example.com:5432/analytics?schema=reporting",
        "postgresql://analytics:keyring-secret@db-r2.production.example.com:5432/analytics?schema=reporting",
    ]
    assert (
        config.defaults.connection_url
        == "postgresql://${DB_USER}:${DB_PASSWORD}@${HOST}:5432/${DB_NAME}?schema=${DB_SCHEMA}"
    )
    assert config.credentials.admin_token is None
    assert config.credentials.admin_token_file == Path("examples/advanced-token.txt")
    assert config.to_json(trailing_newline=True) == path.read_text(encoding="utf-8")

    monkeypatch.setenv("TRICONFIG_EXAMPLE_LOG_LEVEL", "debug")
    overridden = load_config(advanced.AdvancedConfig, [path]).config
    assert overridden.log_level == "debug"
    assert (
        overridden.databases[0].connection_url
        == "postgresql://analytics:keyring-secret@db-p1.production.example.com:5432/analytics?schema=reporting"
    )

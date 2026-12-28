# triconfig

**Fully declarative, Pydantic-based configuration for Python.**

You probably don't need it 90% of the time. But once your setup grows beyond a single config file location,
or you want to support placeholders, this library can save you a lot of time. Every feature is **opt-in**.

**API reference:** [trigary.github.io/triconfig/api](https://trigary.github.io/triconfig/api)

## Highlights

- **Config import & merging:** Compose multiple config files and control how they merge with declarative
  annotations.
- **Default resolution:** Let unset fields inherit values from other fields.
- **Scoped variables:** Validate and substitute `${var}` placeholders inside annotated strings during loading.
- **Environment overrides:** Override selected config fields from environment variables.

## Additional features

- **User-defined variables:** Back `${var}` placeholders with environment variables, OS keyring entries, literal
  text, or files.
- **Custom types & annotations:** Precise building blocks for fully declarative schemas.
- **Live-reloading wrapper:** Thread-safe `ConfigWrapper` watches config files and reloads automatically.
- **Multiple formats:** Load JSON/JSONC, YAML/YML, and TOML; export back to JSON.
- **Extensible:** Add your own features with simple mixins.

## Installation

Requires Python 3.14 or newer.

```bash
uv pip install git+https://github.com/Trigary/triconfig.git
```

## Simple example

Create `config.yaml` (JSON/JSONC and TOML are also supported):

```yaml
api_token: '${API_TOKEN}'
jobs:
  - name: cleanup
    command: './cleanup.sh --region ${REGION}'
  - name: publish
    command: './publish.sh --region ${REGION}'
    timeout_seconds: 120

defaults:  # Default values for jobs
  timeout_seconds: 60

variables:  # User-defined variables
  REGION:
    text: eu-west-1  # Variable value from hardcoded text
  API_TOKEN:
    env: SERVICE_API_TOKEN  # Variable value from environmental variable

imports: []  # Optional: import other config files and merge them into this one
```

```python
from pathlib import Path
from typing import Annotated, Literal
from pydantic import NonNegativeInt
from triconfig import *


class Defaults(ConfigBase):
    timeout_seconds: int = 10
    retries: NonNegativeInt = 3


class Job(ConfigBase):
    name: StrP  # Non-empty string
    command: StrPWithVar  # Non-empty string potentially containing a placeholder
    timeout_seconds: Annotated[int, DefaultVal.From("defaults.timeout_seconds")] = DefaultVal.UNSET
    retries: Annotated[NonNegativeInt, DefaultVal.From("defaults.retries")] = DefaultVal.UNSET


class AppConfig(ConfigRoot, ImportsMixin, DefaultsMixin, UserVariablesMixin, EnvOverridesMixin):
    env_prefix = "APP_"

    defaults: Defaults
    jobs: Annotated[list[Job], MergeList(dedupe_key="name", sort_key="name")]  # Concat lists when merging configs
    api_token: StrPWithVar
    log_level: Annotated[Literal["debug", "info"], EnvOverrideAllowed()] = "info"  # Override with APP_LOG_LEVEL env var


loaded = load_config(AppConfig, [Path("config.yaml")])
config = loaded.config
print([(job.name, job.timeout_seconds, job.retries) for job in config.jobs])  # [('cleanup',60,3), ('publish',120,3)]
```

## Additional examples

See [`examples/`](examples/README.md) for more complicated examples, such as how application-computed values can be used to
resolve placeholders via the `ScopedVar` annotation.

## List of features

Make sure to read the [documentation](https://trigary.github.io/triconfig/api) of each feature for more information.
Only a small, incomplete summary is included below for each feature.

### Basic types

- `StrP` - non-empty string type (`""` is rejected).
- `FrozenDict[K, V]` - immutable mapping type for config fields.
- `MultiValue[T]` - accepts one value or a list and exposes it as a tuple.

### Basic mixins

- `mixin_exactly_one(*fields)` - factory mixin requiring exactly one named field to be non-`None`.

### Basic library tools

- `ConfigBase` - frozen, extra-forbidding Pydantic base model with kebab-case aliases for config schemas.
- `ConfigRoot` - root-level config model accepted by `load_config()`, with `to_json()` export.
- `load_config(root_type, config_paths)` - loads, imports, merges, and validates config files into a root model.
- `ConfigWrapper` - thread-safe access to a loaded config with `reload()`, `stop()`, and optional file watching.

### Config root mixins

- `ConfigRootMixin` - base class for custom config root mixins; subclass it to develop custom root mixins.
- `DefaultsMixin` - resolves defaults; use by setting the field to `DefaultVal.UNSET` and annotating it with `DefaultVal.From("some.path")` to copy the value at that path.
- `EnvOverridesMixin` - enables environment-variable overrides for config fields, controlled per field by the `EnvOverrideAllowed` annotation.
- `ImportsMixin` - adds an `imports` field for loading and merging other config files relative to the importing file.
  - `MergeMeta` annotation - base class for custom merge annotations.
  - `MergeList`, `MergeDict`, and `MergeSet` annotations - control how various containers are merged together.
- `VariablesMixin` - validates placeholder annotations and resolves scoped variables through `scoped_value_resolver`.
  - `ScopedVar` annotation - declares scoped variable names for a field and its descendants.
  - `ScopedValueResolver` - pass an instance to `VariablesMixin.scoped_value_resolver` to automatically resolve `ScopedVar` values during loading.
  - `SupportsVar` annotation - adds `${var}` placeholder support to a string type.
  - `StrPWithVar` - non-empty string type supporting `${var}` placeholder syntax (it's annotated by `SupportsVar`).
- `UserVariablesMixin` - extends `VariablesMixin` by adding a `variables` config field and automatic `${var}` substitution.

## Development

### Initial setup

1. Install [uv](https://docs.astral.sh/uv/).
2. Install the runtime and development dependencies: `uv sync --locked --all-groups`

### Pre-commit hooks

Git hooks are managed with [prek](https://prek.j178.dev/), a drop-in alternative to pre-commit.

```bash
uv run prek run --all-files  # run all hooks manually
uv run prek install          # install the git pre-commit hook
```

Running all hooks is the only required check; they cover formatting, static analysis, type checking,
config validation, tests, and documentation builds. The same checks run in CI.

### Documentation

The documentation is built with [Sphinx](https://www.sphinx-doc.org/). To render and preview it locally:

```bash
uv run --locked --group docs sphinx-build -W -b html docs docs/_build/html
python3 -m http.server 8000 --directory docs/_build/html
```

### Updating dependencies

```bash
# Python dependencies
uv lock --upgrade                       # update all locked dependencies
uv lock --upgrade-package <package>     # update a single dependency

# pre-commit hooks
uv run prek update --freeze

# GitHub Actions workflows
# Please manually update .github/workflows/*
```

### Nonstandard practices

- Public API symbols are exported through package `__init__.py` files, with the root package re-exporting
  everything available from its public subpackages. (Ruff's `F401` is ignored there.)
- Everything under `impl/` is internal.
- Docstrings follow Sphinx/reStructuredText conventions.
- Overridden methods and `__init__` only get docstrings when there is substantial non-obvious information.
- Values of environment variables and OS keyring entries are not logged on purpose, but they might still get
  logged, so be prepared that logs can contain secrets in case of errors.

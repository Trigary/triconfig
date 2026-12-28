"""Root example mirroring the simple example in the root README (keep them in sync)."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import NonNegativeInt

from triconfig import (
    ConfigBase,
    ConfigRoot,
    DefaultsMixin,
    DefaultVal,
    EnvOverrideAllowed,
    EnvOverridesMixin,
    ImportsMixin,
    MergeList,
    StrP,
    StrPWithVar,
    UserVariablesMixin,
    load_config,
)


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


def main() -> None:
    loaded = load_config(AppConfig, [Path(__file__).with_name("root.yaml")])
    config = loaded.config
    print(
        [(job.name, job.timeout_seconds, job.retries) for job in config.jobs]
    )  # [('cleanup', 60, 3), ('publish', 120, 3)]


if __name__ == "__main__":
    main()

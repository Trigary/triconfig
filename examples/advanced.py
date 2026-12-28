"""Advanced example showcasing the main features, including a round-trippable JSON config."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NonNegativeInt, PositiveInt

from triconfig import (
    ConfigBase,
    ConfigRoot,
    ConfigWrapper,
    DefaultsMixin,
    DefaultVal,
    EnvOverrideAllowed,
    EnvOverridesMixin,
    FrozenDict,
    ImportsMixin,
    MergeDict,
    MergeList,
    MultiValue,
    ScopedValueResolver,
    ScopedVar,
    StrP,
    StrPWithVar,
    UserVariablesMixin,
    load_config,
    mixin_exactly_one,
)


class Defaults(ConfigBase):
    timeout_seconds: PositiveInt
    connection_url: StrP


class Database(ConfigBase):
    type: Literal["primary", "secondary"]
    name: StrP
    timeout_seconds: Annotated[PositiveInt, DefaultVal.From("defaults.timeout_seconds")] = DefaultVal.UNSET
    connection_url: Annotated[
        StrPWithVar, ScopedVar("HOST"), DefaultVal.From("defaults.connection_url"), Field(exclude=True)
    ] = DefaultVal.UNSET


class PrimaryDatabase(Database):
    type: Literal["primary"]


class SecondaryDatabase(Database):
    type: Literal["secondary"]
    priority: NonNegativeInt


type DatabaseEntry = Annotated[PrimaryDatabase | SecondaryDatabase, Field(discriminator="type")]


class AdminCredentials(ConfigBase, mixin_exactly_one("admin_token", "admin_token_file")):
    admin_token: StrP | None = None
    admin_token_file: Path | None = None  # Either the token directly or the file containing it must be specified


class ScopedResolver(ScopedValueResolver["AdvancedConfig"]):
    def resolve(
        self,
        root: AdvancedConfig,
        parent: BaseModel | None,
        current: BaseModel,
        var_name: str,
    ) -> str:
        if isinstance(current, Database):
            return {"HOST": f"{current.name}.{root.environment}.{root.domain}"}[var_name]
        raise ValueError(f"Unexpected placeholder {var_name} in {type(current).__name__}")


class AdvancedConfig(ConfigRoot, ImportsMixin, DefaultsMixin, EnvOverridesMixin, UserVariablesMixin):
    env_prefix = "TRICONFIG_EXAMPLE_"
    scoped_value_resolver = ScopedResolver()

    defaults: Defaults
    environment: Literal["development", "staging", "production"]
    domain: StrP
    log_level: Annotated[Literal["debug", "info", "warning", "error"], EnvOverrideAllowed()] = "info"

    administrators: MultiValue[StrP]
    labels: Annotated[FrozenDict[StrP, StrP], MergeDict()]
    databases: Annotated[tuple[DatabaseEntry, ...], MergeList(dedupe_key="name", sort_key="name")]
    credentials: AdminCredentials


def main() -> None:
    with ConfigWrapper(  # Pass watch=True to reload on config or file-variable changes
        lambda: load_config(AdvancedConfig, [Path(__file__).with_name("advanced.json")]),
        lambda config: config,
    ) as wrapper:
        print(wrapper.config.to_json())  # Matches examples/advanced.json exactly


if __name__ == "__main__":
    main()

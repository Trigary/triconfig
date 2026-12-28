"""Scoped variables example: the same placeholders resolve differently in each service's scope."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, PositiveInt

from triconfig import (
    ConfigBase,
    ConfigRoot,
    ScopedValueResolver,
    ScopedVar,
    StrP,
    StrPWithVar,
    VariablesMixin,
    load_config,
)


class Service(ConfigBase):
    name: StrP
    port: PositiveInt
    health: StrPWithVar = "https://${HOST}:${PORT}/health"  # Uses HOST and PORT from the service scope
    metrics: StrPWithVar = "https://${HOST}:${PORT}/metrics"  # Uses HOST and PORT from the service scope


class ScopeResolver(ScopedValueResolver["ScopedConfig"]):
    def resolve(self, root: ScopedConfig, parent: BaseModel | None, current: BaseModel, var_name: str) -> str:
        if isinstance(current, Service):
            values = {"HOST": f"{current.name}.{root.domain}", "PORT": str(current.port)}
            return values[var_name]
        raise ValueError(f"Unexpected placeholder {var_name} in {type(current).__name__}")


class ScopedConfig(ConfigRoot, VariablesMixin):
    scoped_value_resolver = ScopeResolver()

    domain: StrP  # Parent domain used to compute each service's HOST
    services: Annotated[list[Service], ScopedVar(("HOST", "PORT"))]  # Scope applies to every service's URLs


def main() -> None:
    loaded = load_config(ScopedConfig, [Path(__file__).with_name("scoped.yaml")])
    print(loaded.config.to_json())


if __name__ == "__main__":
    main()

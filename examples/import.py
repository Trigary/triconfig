"""Imports example: relative and transitive imports merge config files in order."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, NonNegativeInt

from triconfig import ConfigBase, ConfigRoot, ImportsMixin, MergeList, StrP, load_config


class Entry(ConfigBase):
    name: StrP
    order: NonNegativeInt


class ImportConfig(ConfigRoot, ImportsMixin):
    name: StrP = "default"  # Later files override earlier files
    entries: Annotated[tuple[Entry, ...], MergeList(dedupe_key="name", sort_key="order")] = Field(default_factory=tuple)


def main() -> None:
    loaded = load_config(ImportConfig, [Path(__file__).with_name("import-main.json")])
    print(loaded.config.to_json())
    print("Loaded files:", ", ".join(path.name for path in loaded.loaded_paths))  # Imported files in read order


if __name__ == "__main__":
    main()

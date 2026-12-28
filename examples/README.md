# Examples

Each example pairs a Python config schema with one or more config files. Run them from the repository root; examples
with setup requirements document them below.

## Root

Files: [`root.py`](https://github.com/Trigary/triconfig/blob/main/examples/root.py) and
[`root.yaml`](https://github.com/Trigary/triconfig/blob/main/examples/root.yaml).

Mirrors the usage example from [`../README.md`](https://github.com/Trigary/triconfig/blob/main/README.md). Set
`SERVICE_API_TOKEN` before running:

```bash
SERVICE_API_TOKEN=my-secret-token uv run python examples/root.py
```

## Scoped

Files: [`scoped.py`](https://github.com/Trigary/triconfig/blob/main/examples/scoped.py) and
[`scoped.yaml`](https://github.com/Trigary/triconfig/blob/main/examples/scoped.yaml).

Showcases scoped variables: the `HOST`/`PORT` scope is declared on the `services` field and inherited by every
service's URL placeholders, with `ScopedValueResolver` computing hosts from the root domain and service name.

```bash
uv run python examples/scoped.py
```

## Imports

Files: [`import.py`](https://github.com/Trigary/triconfig/blob/main/examples/import.py),
[`import-main.json`](https://github.com/Trigary/triconfig/blob/main/examples/import-main.json),
[`import-x.json`](https://github.com/Trigary/triconfig/blob/main/examples/import-x.json), and
[`import-base.json`](https://github.com/Trigary/triconfig/blob/main/examples/import-base.json).

Showcases relative and transitive imports:

```text
import-main.json            { name: main, entries: [shared:22, main:40]   }
  +-- import-base.json      { name: base, entries: [base:10,   shared:20] }
  +-- import-x.json         { name: x,    entries: [shared:21, x:30]      }
      \-- import-base.json  { name: base, entries: [base:10,   shared:20] }
```

The schema demonstrates merge precedence, deduplication, and sorting through `MergeList`.

```bash
uv run python examples/import.py
```

Output:

```json
{
  "imports": ["import-base.json", "import-x.json"],
  "name": "main",
  "entries": [
    { "name": "base", "order": 10 },
    { "name": "shared", "order": 22 },
    { "name": "x", "order": 30 },
    { "name": "main", "order": 40 }
  ]
}
```

## Advanced

Files: [`advanced.py`](https://github.com/Trigary/triconfig/blob/main/examples/advanced.py),
[`advanced.json`](https://github.com/Trigary/triconfig/blob/main/examples/advanced.json),
[`advanced-db-name.txt`](https://github.com/Trigary/triconfig/blob/main/examples/advanced-db-name.txt), and
[`advanced-token.txt`](https://github.com/Trigary/triconfig/blob/main/examples/advanced-token.txt).

Showcases the main features together:

- Custom types, annotations, and discriminated database subtypes
- Defaults, overrides, and scoped variables
- User-defined variables from environment, keyring, text, and file sources
- Environment overrides
- `ConfigWrapper`

Loading `advanced.json` and exporting it with `to_json()` produces the same file.
To make this work, the derived `connection_url` field (which depends on variables, defaults, and scoped resolution)
uses `exclude=True`.

The example needs an environment variable, a keyring entry, and a file-backed variable. Run it from the repository
root so the relative file path resolves correctly:

```bash
export TRICONFIG_EXAMPLE_DB_SCHEMA=reporting
uv run python -c "import keyring; keyring.set_password('triconfig-example', 'advanced', 'example-keyring-token')"
uv run python examples/advanced.py
```

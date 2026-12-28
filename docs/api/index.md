# API reference

The public API is organized into four packages. All public symbols are also re-exported from the root
`triconfig` package, so they can be imported from there directly.

- [`triconfig.main`](main.md) - configuration base models, config file loading, and the thread-safe
  live-reloading wrapper.
- [`triconfig.typedef`](typedef.md) - reusable scalar, container, and variable types for more precise config schemas.
- [`triconfig.mixin`](mixin.md) - opt-in root mixins for default resolution, environment overrides, scoped variables,
  etc.
- [`triconfig.annotation`](annotation.md) - annotations controlling merging, default resolution, environment overrides,
  `${var}` placeholder support, etc.

```{toctree}
:hidden:

main
typedef
mixin
annotation
```

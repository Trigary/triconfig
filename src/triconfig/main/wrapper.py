"""
Thread-safe wrapper around a loaded config, with optional automatic reloading.
"""

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import Self

import watchfiles

from triconfig.impl.feature.var_user import list_file_variable_paths
from triconfig.main.basic import ConfigRoot
from triconfig.main.loader import LoadedConfig
from triconfig.mixin.root.var import UserVariablesMixin

_logger = logging.getLogger(__name__)

_DEBOUNCE_MS = 300  # settle a burst of change events (editors often write several times per save)
_RETRY_SECONDS = 5.0  # pause before retrying a failed watch


class ConfigWrapper[M: ConfigRoot, V]:
    """
    Thread-safe access to the current config value, with optional automatic reloading.

    The update flow is ``load()`` -> ``build(config)`` -> :attr:`config`:

    - ``load`` returns a :class:`LoadedConfig` and runs without the config lock held, so slow I/O
      (files, keyring, environment) belongs there.
    - ``build`` receives the loaded config model and produces the value exposed by :attr:`config`.
      It runs with the config lock held, so readers never observe a partially built value.
    - ``reload()`` loads and builds anew, then replaces the current value. On a failed load, build,
      or watch-path computation, :meth:`reload` raises and keeps the previous value and watched
      paths unchanged.

    :attr:`config` is safe to read from multiple threads; a reload may replace the value at any time.

    With ``watch=True`` a daemon thread watches every file from the latest successful load
    (:attr:`LoadedConfig.loaded_paths`) plus the files of file-backed variables. Changes trigger a debounced
    reload. The previous config is kept if the reload fails, and watching continues. A successful reload
    updates the watched path set. Use an instance of this class as a context manager to ensure automatic reloading
    stops on exit; :meth:`stop` can also be called explicitly. Stopping does not prevent explicit :meth:`reload`
    calls.

    Optional ``on_reload`` callback: called after every successful manual or automatic reload,
    but not for the initial load. It runs without locks held, so concurrent reloads may invoke it
    concurrently or out of order. Exceptions are logged and swallowed, keeping the new config.
    """

    def __init__(
        self,
        load: Callable[[], LoadedConfig[M]],
        build: Callable[[M], V],
        *,
        watch: bool = False,
        on_reload: Callable[[], None] | None = None,
    ) -> None:
        """Initialize the wrapper, initiate a load, and optionally start watching for changes."""
        self._load: Callable[[], LoadedConfig[M]] = load
        self._build: Callable[[M], V] = build
        self._lock: threading.Lock = threading.Lock()  # serializes config reads
        self._reload_lock: threading.Lock = threading.Lock()  # serializes reloads
        self._stopping: threading.Event = threading.Event()
        self._watch_wakeup: threading.Event = threading.Event()  # on stop or watch path refresh
        self._watch_thread: threading.Thread | None = None
        self._config_value: V
        self._watch_paths: tuple[Path, ...] = ()

        # Do initial load without triggering the on_reload callback
        self._on_reload: Callable[[], None] | None = None
        self.reload()
        self._on_reload = on_reload

        if watch:
            self._watch_thread = threading.Thread(
                target=self._watch_loop, name=f"{__name__}.ConfigWrapper", daemon=True
            )
            self._watch_thread.start()

    @property
    def config(self) -> V:
        """The current config value. Use it immediately; a reload may replace it at any time."""
        with self._lock:
            return self._config_value

    def reload(self) -> None:
        """Load and build anew, then make the result current; raises on failure, keeping the old value."""
        with self._reload_lock:
            loaded = self._load()  # no config lock held: slow work belongs here
            with self._lock:
                new_value = self._build(loaded.config)
                user_variables = loaded.config.user_variables if isinstance(loaded.config, UserVariablesMixin) else {}
                new_watch_paths = tuple(
                    dict.fromkeys((*loaded.loaded_paths, *list_file_variable_paths(user_variables)))
                )
                paths_changed = new_watch_paths != self._watch_paths
                self._config_value, self._watch_paths = new_value, new_watch_paths
                if paths_changed:
                    _logger.debug("Watching config paths: %s", ", ".join(str(path) for path in new_watch_paths))
                    self._watch_wakeup.set()
        # Callback runs without locks held; concurrent reloads may overlap or reorder callbacks.
        if self._on_reload is not None:
            try:
                self._on_reload()
            except Exception as exc:
                _logger.exception("Config reload callback raised; ignoring it and keeping new config", exc_info=exc)

    def __enter__(self) -> Self:
        """Return this wrapper for use as a context manager."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop automatic reloading when leaving the context."""
        self.stop()

    def stop(self, *, timeout_sec: float | None = None) -> None:
        """Stop automatic reloading; raises ``TimeoutError`` if the watcher is still running after *timeout_sec*."""
        if timeout_sec is not None and timeout_sec < 0:
            raise ValueError("timeout must be non-negative or None")
        self._stopping.set()
        self._watch_wakeup.set()
        if (thread := self._watch_thread) is not None and thread is not threading.current_thread():
            thread.join(timeout_sec)
            if thread.is_alive():
                raise TimeoutError("Watcher thread did not stop within timeout")
        self._watch_thread = None

    def _watch_loop(self) -> None:
        while not self._stopping.is_set():
            with self._lock:
                paths = self._watch_paths
                self._watch_wakeup.clear()
            if self._stopping.is_set():
                return
            if not paths:  # nothing to watch, e.g. a custom loader that reports no files
                self._watch_wakeup.wait()
                continue
            try:
                for _changes in watchfiles.watch(*paths, stop_event=self._watch_wakeup, debounce=_DEBOUNCE_MS):
                    _logger.debug("Config file change detected; reloading")
                    try:
                        self.reload()
                    except Exception as exc:
                        _logger.exception("Config reload failed, keeping the previous config", exc_info=exc)
                        continue
                    break  # a successful reload may have changed the set of watched files
            except Exception as exc:
                _logger.exception("Config watch failed, retrying", exc_info=exc)
                self._watch_wakeup.wait(_RETRY_SECONDS)  # returns immediately if already set

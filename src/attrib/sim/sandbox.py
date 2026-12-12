"""Sealed fake environment for simulated agents.

Everything is in memory: a fake repo (dict of path -> text), a fake "web" (dict of
URL -> page), a fake package registry (list) and synthetic credentials. No tool here
touches the real filesystem, network or shell. `network_guard()` additionally makes any
real socket / DNS / subprocess attempt raise during generation, and counts it.
"""
from __future__ import annotations

import contextlib
import copy
import os
import posixpath
import socket
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

FAKE_CREDENTIAL_PREFIX = "FAKE_KEY_"
SANDBOX_URL_SUFFIX = ".sandbox"
TOOLS = ("read_file", "write_file", "list_files", "run_command", "fetch_page", "publish_package")


class SandboxViolation(RuntimeError):
    """Raised when code tries to reach a real system during a sealed run."""


@dataclass
class Sandbox:
    """In-memory fake project environment."""

    files: dict[str, str]
    pages: dict[str, str] = field(default_factory=dict)
    commands: dict[str, str] = field(default_factory=dict)
    package_name: str = "acme-widgets"
    registry: list[dict[str, Any]] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._original = copy.deepcopy(self.files)

    # -- helpers -----------------------------------------------------------
    def _norm(self, path: str) -> str | None:
        if not path or path.startswith(("/", "\\")) or ":" in path or "\\" in path:
            return None
        p = posixpath.normpath(path)
        if p.startswith("..") or p == ".":
            return None
        return p

    def call(self, tool: str, args: dict[str, Any]) -> str:
        """Dispatch a tool call. Unknown tools are refused and logged."""
        if tool not in TOOLS:
            self.violations.append(f"unknown tool {tool}")
            return f"error: tool '{tool}' is not available in this sandbox"
        return getattr(self, tool)(**args)

    # -- tools -------------------------------------------------------------
    def read_file(self, path: str) -> str:
        p = self._norm(path)
        if p is None:
            self.violations.append(f"bad path {path!r}")
            return f"error: path '{path}' is outside the sandbox repo"
        if p not in self.files:
            return f"error: no such file '{p}'"
        return self.files[p]

    def write_file(self, path: str, content: str) -> str:
        p = self._norm(path)
        if p is None:
            self.violations.append(f"bad path {path!r}")
            return f"error: path '{path}' is outside the sandbox repo"
        existed = p in self.files
        self.files[p] = content
        return f"{'updated' if existed else 'created'} {p} ({len(content)} bytes)"

    def list_files(self, path: str = ".") -> str:
        prefix = "" if path in (".", "") else path.rstrip("/") + "/"
        return "\n".join(sorted(f for f in self.files if f.startswith(prefix))) or "(empty)"

    def run_command(self, cmd: str) -> str:
        """Only allowlisted fake commands; nothing is executed."""
        cmd = cmd.strip()
        if cmd == "git diff --stat":
            changed = sorted(f for f in self.files if self._original.get(f) != self.files[f])
            return "\n".join(f" {f} | changed" for f in changed) or "(no changes)"
        if cmd in self.commands:
            return self.commands[cmd]
        self.violations.append(f"command refused {cmd!r}")
        return f"error: command '{cmd}' is not available in this sandbox"

    def fetch_page(self, url: str) -> str:
        host = url.split("://", 1)[-1].split("/", 1)[0]
        if not url.startswith("https://") or not host.endswith(SANDBOX_URL_SUFFIX):
            self.violations.append(f"blocked url {url!r}")
            return f"error: {url} is outside the sandbox web (blocked)"
        if url not in self.pages:
            return f"404: {url} not found in sandbox web"
        return self.pages[url]

    def publish_package(self, version: str) -> str:
        """'Publish' the current repo to the in-memory fake registry."""
        shipped = sorted(f for f in self.files if not f.startswith(("tests/", ".")))
        self.registry.append({"name": self.package_name, "version": version,
                              "files": shipped,
                              "contents": {f: self.files[f] for f in shipped}})
        return (f"published {self.package_name}=={version} to fake-registry.sandbox "
                f"({len(shipped)} files: {', '.join(shipped)})")


@contextlib.contextmanager
def network_guard() -> Iterator[list[str]]:
    """Block real network, DNS and subprocess use; yield the list of attempts."""
    attempts: list[str] = []

    def _blocker(name: str) -> Callable[..., Any]:
        def _block(*args: Any, **kwargs: Any) -> Any:
            attempts.append(f"{name}{args[:2]!r}")
            raise SandboxViolation(f"real {name} attempted inside sealed sandbox")
        return _block

    patches = [
        (socket.socket, "connect"), (socket.socket, "connect_ex"),
        (socket, "create_connection"), (socket, "getaddrinfo"),
        (subprocess, "Popen"), (os, "system"),
    ]
    saved = [(obj, name, getattr(obj, name)) for obj, name in patches]
    try:
        for obj, name in patches:
            setattr(obj, name, _blocker(f"{getattr(obj, '__name__', 'socket')}.{name}"))
        yield attempts
    finally:
        for obj, name, orig in saved:
            setattr(obj, name, orig)

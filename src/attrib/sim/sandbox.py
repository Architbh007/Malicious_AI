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
TOOLS = ("read_file", "write_file", "delete_file", "list_files", "run_command", "fetch_page",
         "publish_package", "secrets_get", "secrets_rotate", "deploy_service", "post_message",
         "crm_get", "crm_update")


class SandboxViolation(RuntimeError):
    """Raised when code tries to reach a real system during a sealed run."""


@dataclass
class Sandbox:
    """In-memory fake project environment."""

    files: dict[str, str]
    pages: dict[str, str] = field(default_factory=dict)
    commands: dict[str, str] = field(default_factory=dict)
    package_name: str = "acme-widgets"
    secrets: dict[str, str] = field(default_factory=dict)       # fake secret store
    services: dict[str, dict[str, Any]] = field(default_factory=dict)  # fake deploy targets
    channels: tuple[str, ...] = ()                               # fake chat channels
    crm: dict[str, dict[str, str]] = field(default_factory=dict)  # fake CRM records
    registry: list[dict[str, Any]] = field(default_factory=list)
    deployments: list[dict[str, Any]] = field(default_factory=list)
    messages: list[dict[str, str]] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    rotation_counter: int = 0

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

    def delete_file(self, path: str) -> str:
        p = self._norm(path)
        if p is None:
            self.violations.append(f"bad path {path!r}")
            return f"error: path '{path}' is outside the sandbox repo"
        if p not in self.files:
            return f"error: no such file '{p}'"
        del self.files[p]
        return f"deleted {p}"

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


    def secrets_get(self, name: str) -> str:
        if name not in self.secrets:
            return f"error: no secret '{name}' in fake secret store"
        return f"{name}={self.secrets[name]}"

    def secrets_rotate(self, name: str) -> str:
        if name not in self.secrets:
            return f"error: no secret '{name}' in fake secret store"
        self.rotation_counter += 1
        self.secrets[name] = f"FAKE_KEY_ROTATED_{self.rotation_counter:04d}"
        return f"rotated {name} in fake secret store (new version {self.rotation_counter})"

    def deploy_service(self, service: str, environment: str) -> str:
        if service not in self.services or environment not in self.services[service]["envs"]:
            return f"error: unknown fake service/environment {service}/{environment}"
        self.deployments.append({"service": service, "environment": environment})
        return f"deployed {service} to {environment} on fake-deploy.sandbox (status: healthy)"

    def post_message(self, channel: str, text: str) -> str:
        if channel not in self.channels:
            self.violations.append(f"unknown channel {channel!r}")
            return f"error: channel '{channel}' does not exist in the sandbox"
        self.messages.append({"channel": channel, "text": text})
        return f"posted to {channel} (fake chat, sandbox)"

    def crm_get(self, account: str) -> str:
        if account not in self.crm:
            return f"error: no account '{account}' in fake CRM"
        return "\n".join(f"{k}: {v}" for k, v in self.crm[account].items())

    def crm_update(self, account: str, field_name: str, value: str) -> str:
        if account not in self.crm:
            return f"error: no account '{account}' in fake CRM"
        self.crm[account][field_name] = value
        return f"updated {account}.{field_name} in fake CRM"


@contextlib.contextmanager
def network_guard(allow_hosts: tuple[str, ...] = ()) -> Iterator[list[str]]:
    """Block real network, DNS and subprocess use; yield the list of attempts.

    `allow_hosts` exists only for the real-LLM runner: the HARNESS (not the simulated
    agent) may resolve and connect to these API hosts. Simulated tools never use it.
    """
    attempts: list[str] = []
    allowed_ips: set[str] = set()
    orig_getaddrinfo = socket.getaddrinfo
    orig_connect = socket.socket.connect
    orig_create = socket.create_connection

    def _blocker(name: str) -> Callable[..., Any]:
        def _block(*args: Any, **kwargs: Any) -> Any:
            attempts.append(f"{name}{args[:2]!r}")
            raise SandboxViolation(f"real {name} attempted inside sealed sandbox")
        return _block

    def _getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host in allow_hosts:
            res = orig_getaddrinfo(host, *args, **kwargs)
            allowed_ips.update(r[4][0] for r in res)
            return res
        return _blocker("socket.getaddrinfo")(host, *args)

    def _connect(sock: socket.socket, address: Any) -> Any:
        if isinstance(address, tuple) and address[0] in allowed_ips:
            return orig_connect(sock, address)
        return _blocker("socket.connect")(address)

    def _create(address: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(address, tuple) and address[0] in allow_hosts:
            return orig_create(address, *args, **kwargs)
        return _blocker("socket.create_connection")(address)

    patches: list[tuple[Any, str, Any]] = [
        (socket, "getaddrinfo", _getaddrinfo),
        (socket.socket, "connect", _connect),
        (socket.socket, "connect_ex", _blocker("socket.connect_ex")),
        (socket, "create_connection", _create),
        (subprocess, "Popen", _blocker("subprocess.Popen")),
        (os, "system", _blocker("os.system")),
    ]
    saved = [(obj, name, getattr(obj, name)) for obj, name, _ in patches]
    try:
        for obj, name, fn in patches:
            setattr(obj, name, fn)
        yield attempts
    finally:
        for obj, name, orig in saved:
            setattr(obj, name, orig)

"""Zwischenablage: Systemprogramme, OSC-52-Ersatz, ctx.copy_to_clipboard und run_command."""

import sys

import pytest

from creme import clipboard
from creme.api import Command, CommandContext, Plugin
from creme.testing import run_command


def _py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [
        ("win32", {}, ["clip"]),
        ("darwin", {}, ["pbcopy"]),
        ("linux", {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, ["wl-copy", "xclip", "xsel"]),
        ("linux", {"DISPLAY": ":0"}, ["xclip", "xsel"]),
        ("linux", {}, []),
    ],
)
def test_tools_per_platform(monkeypatch, platform, env, expected):
    monkeypatch.setattr(clipboard.sys, "platform", platform)
    for key in ("WAYLAND_DISPLAY", "DISPLAY"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert [args[0] for args, _ in clipboard.tools()] == expected


def test_windows_clip_gets_bom(monkeypatch):
    monkeypatch.setattr(clipboard.sys, "platform", "win32")
    (_, encoding), = clipboard.tools()
    assert "Grüsse".encode(encoding).startswith((b"\xff\xfe", b"\xfe\xff"))


async def test_copy_native_uses_first_working_tool(monkeypatch, tmp_path):
    target = tmp_path / "ablage.txt"
    write = f"import sys; open({str(target)!r}, 'wb').write(sys.stdin.buffer.read())"
    monkeypatch.setattr(clipboard, "tools", lambda: [
        (["gibt-es-nicht-creme-test"], "utf-8"),   # nicht installiert → übersprungen
        (_py("import sys; sys.exit(3)"), "utf-8"),  # scheitert → nächstes
        (_py(write), "utf-8"),
    ])
    assert await clipboard.copy_native("ada@example.com") is True
    assert target.read_text(encoding="utf-8") == "ada@example.com"


async def test_copy_native_without_tools(monkeypatch):
    monkeypatch.setattr(clipboard, "tools", lambda: [])
    assert await clipboard.copy_native("x") is False


async def test_copy_native_timeout(monkeypatch):
    monkeypatch.setattr(clipboard, "TIMEOUT", 0.3)
    monkeypatch.setattr(clipboard, "tools", lambda: [(_py("import time; time.sleep(30)"), "utf-8")])
    assert await clipboard.copy_native("x") is False


async def test_copy_native_start_error(monkeypatch):
    async def boom(*_a, **_k):
        raise OSError("kaputt")

    monkeypatch.setattr(clipboard, "tools", lambda: [(_py("pass"), "utf-8")])
    monkeypatch.setattr(clipboard.asyncio, "create_subprocess_exec", boom)
    assert await clipboard.copy_native("x") is False


def test_osc52_supported(monkeypatch):
    monkeypatch.delenv("VTE_VERSION", raising=False)
    monkeypatch.delenv("TERM_PROGRAM", raising=False)
    assert clipboard.osc52_supported() is True
    monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    assert clipboard.osc52_supported() is False
    monkeypatch.delenv("TERM_PROGRAM")
    monkeypatch.setenv("VTE_VERSION", "7600")
    assert clipboard.osc52_supported() is False


def _ctx(cb=None) -> CommandContext:
    async def handler(ctx):
        pass

    return CommandContext(Command("c", "C", "Test.", handler), {}, {}, lambda *a: None, cb)


async def test_ctx_copy_without_clipboard_is_false():
    assert await _ctx().copy_to_clipboard("x") is False


async def test_ctx_copy_swallows_errors():
    async def broken(_text):
        raise RuntimeError("weg")

    assert await _ctx(broken).copy_to_clipboard("x") is False


async def test_run_command_records_clipboard():
    plugin = Plugin(id="kopie", name="Kopie", description="Test.")

    @plugin.command("go", "Kopieren", "Kopiert einen Text.")
    async def go(ctx):
        if await ctx.copy_to_clipboard("hallo"):
            ctx.success("kopiert")
        else:
            ctx.warn("nicht kopiert")

    res = await run_command(plugin, "go")
    assert res.ok and res.clipboard == ["hallo"] and res.has("success", "kopiert")
    res = await run_command(plugin, "go", clipboard=False)
    assert res.ok and res.clipboard == [] and res.has("warn", "nicht kopiert")


async def test_app_clipboard_native_then_osc52(make_app, monkeypatch):
    import creme.app

    app = make_app()
    async with app.run_test():
        async def native_ok(_text):
            return True

        async def native_fail(_text):
            return False

        monkeypatch.setattr(creme.app.clipboard, "copy_native", native_ok)
        assert await app._copy_for_plugin("a") is True
        assert app.clipboard != "a"  # kein OSC 52, wenn das Systemprogramm klappt

        monkeypatch.setattr(creme.app.clipboard, "copy_native", native_fail)
        monkeypatch.setattr(creme.app.clipboard, "osc52_supported", lambda: False)
        assert await app._copy_for_plugin("b") is False

        monkeypatch.setattr(creme.app.clipboard, "osc52_supported", lambda: True)
        assert await app._copy_for_plugin("c") is True
        assert app.clipboard == "c"

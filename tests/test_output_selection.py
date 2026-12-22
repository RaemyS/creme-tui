"""Ausgabe mit der Maus markieren und mit Ctrl+C kopieren."""

from datetime import datetime

import pytest

import creme.app
from creme.runner import OutputLine
from creme.ui.widgets import OutputView
from textual import events
from textual.color import Color
from textual.selection import SELECT_ALL


async def _drag(pilot, out, start, end):
    """Zieht von ``start`` bis und mit ``end``: (Spalte, Zeile) im Inhalt der Ausgabe."""
    pad = out.content_region.offset - out.region.offset
    await pilot.mouse_down(out, offset=pad + start)
    await pilot.hover(out, offset=pad + end)
    await pilot.mouse_up(out, offset=pad + end)
    await pilot.pause()


async def _ready(app, pilot, *lines) -> OutputView:
    await pilot.pause()
    out = app._q(OutputView)
    out.clear_all()
    for level, text in lines:
        out.add_line(OutputLine(level, text))
    await pilot.pause()
    return out


async def _copy(app, pilot) -> str:
    await pilot.press("ctrl+c")
    await app.workers.wait_for_complete(
        [w for w in app.workers if w.group == "clipboard"])
    await pilot.pause()
    return app.clipboard


async def test_drag_and_copy_within_a_line(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("out", "hello brave world"))
        await _drag(pilot, out, (8, 0), (12, 0))
        assert await _copy(app, pilot) == "brave"
        assert any("Zwischenablage" in n.message for n in app._notifications)
        # Die Markierung ist sichtbar, und zwar genau auf diesen Zeichen
        marked = out._selection_style().bgcolor
        strip = out.render_line(0)
        assert "".join(s.text for s in strip if s.style and s.style.bgcolor == marked) == "brave"


async def test_multiple_lines_without_icons_and_indent(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("success", "done"), ("out", "  {"), ("out", ""), ("out", "日本 wide"))
        await _drag(pilot, out, (0, 0), (4, 3))
        assert await _copy(app, pilot) == "done\n  {\n\n日本"
        # rückwärts gezogen: gleiches Ergebnis
        await _drag(pilot, out, (4, 3), (0, 0))
        assert app.screen.get_selected_text() == "done\n  {\n\n日本"


async def test_wrapped_lines_are_copied_as_one(make_app):
    app = make_app()
    words = " ".join(f"word{i}" for i in range(60))
    url = "https://example.com/" + "x" * 300
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("out", words), ("info", url), ("out", "end"))
        assert len(out.lines) > 5
        app.screen.selections = {out: SELECT_ALL}
        assert app.screen.get_selected_text() == f"{words}\n{url}\nend"


@pytest.mark.parametrize(("plain", "rows", "joins"), [
    ("ab cd", ["ab", "cd"], [" ", "\n"]),
    ("ab cd", ["ab ", "cd"], ["", "\n"]),
    ("abcd", ["ab", "cd"], ["", "\n"]),
    ("a  b", ["a", " b"], [" ", "\n"]),
    ("\nx", ["", "x"], ["\n", "\n"]),
    ("a\n  b", ["a", "  b"], ["\n", "\n"]),
    ("a\tb", ["a       b"], ["\n"]),
])
def test_line_joins(plain, rows, joins):
    assert OutputView._line_joins(plain, rows) == joins


async def test_new_output_does_not_scroll_while_selected(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, *[("out", f"line {i}") for i in range(100)])
        top = out.scroll_offset.y
        assert top > 0
        await _drag(pilot, out, (2, 1), (30, 1))
        assert app.screen.get_selected_text() == f"line {top + 1}"
        out.add_line(OutputLine("out", "more"))
        await pilot.pause()
        assert out.scroll_offset.y == top
        # Ein neuer Lauf hebt die Markierung auf und folgt der Ausgabe wieder
        out.add_rule("Next", datetime(2026, 1, 1))
        await pilot.pause()
        assert out.text_selection is None and out.scroll_offset.y == out.max_scroll_y


async def test_clear_drops_selection_and_nothing_is_copied(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("out", "text"))
        await _drag(pilot, out, (2, 0), (5, 0))
        out.clear_all()
        assert out.text_selection is None and out._joins == []
        assert await _copy(app, pilot) == ""
        app.copy_to_clipboard("")
        assert app.clipboard == ""


async def test_copy_without_clipboard_warns(make_app, monkeypatch):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        monkeypatch.setattr(creme.app.clipboard, "osc52_supported", lambda: False)
        out = await _ready(app, pilot, ("out", "text"))
        await _drag(pilot, out, (2, 0), (5, 0))
        await _copy(app, pilot)
        assert [n.severity for n in app._notifications] == ["warning"]


async def test_selected_text_stays_readable_in_every_theme(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("out", "plain"), ("err", "dim"), ("error", "bad"))
        out.add_line(OutputLine("out", "\x1b[7;31mreversed\x1b[0m", ansi=True))
        for name in list(app.available_themes):
            app.theme = name
            await pilot.pause()
            app.screen.selections = {out: SELECT_ALL}
            await pilot.pause()
            for y, text in enumerate(("plain", "dim", "bad", "reversed")):
                style = next(s.style for s in out.render_line(y) if s.text == text)
                assert style.color != style.bgcolor, name
                if name.startswith("ansi"):
                    continue
                assert not style.dim and not style.reverse
                fg, bg = Color.from_rich_color(style.color), Color.from_rich_color(style.bgcolor)
                assert bg != Color.from_rich_color(out.rich_style.bgcolor), name
                assert {fg.hex, bg.hex} == {Color.parse(app.theme_variables[v]).hex
                                            for v in ("foreground", "background")}


async def _mouse(app, pilot, out, x, y, button=1, clicks=1):
    """Klicks über App.on_event (der Pilot umgeht ihn), damit auch die Klick-Kette stimmt."""
    x, y = out.content_region.offset + (x, y)
    for _ in range(clicks):
        for kind in (events.MouseDown, events.MouseUp):
            app.post_message(kind(None, x, y, 0, 0, button, False, False, False, x, y))
        await pilot.pause()


async def test_double_click_selects_word_third_click_everything(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        app.CLICK_CHAIN_TIME_THRESHOLD = 30
        out = await _ready(app, pilot, ("out", "see (C:\\tmp\\a.txt), ok"), ("out", "second"))
        await _mouse(app, pilot, out, 10, 0)
        assert app.screen.get_selected_text() is None
        await _mouse(app, pilot, out, 10, 0)
        assert app.screen.get_selected_text() == "C:\\tmp\\a.txt"
        await _mouse(app, pilot, out, 10, 0)
        assert app.screen.get_selected_text() == "see (C:\\tmp\\a.txt), ok\nsecond"
        # Einzelner Klick hebt auf; Doppelklick auf Leerraum, Einrückung oder ins Leere markiert nichts
        for x, y in ((5, 0), (0, 1), (40, 1), (10, 5)):
            await _mouse(app, pilot, out, x, y, clicks=2)
            assert not app.screen.get_selected_text()


async def test_double_click_selects_wrapped_word(make_app):
    app = make_app()
    url = "https://example.com/" + "x" * 300
    async with app.run_test(size=(120, 40)) as pilot:
        app.CLICK_CHAIN_TIME_THRESHOLD = 30
        out = await _ready(app, pilot, ("out", "before"), ("info", f"{url} tail"), ("out", "after"))
        await _mouse(app, pilot, out, 5, 3, clicks=2)
        assert app.screen.get_selected_text() == url


async def test_right_click_copies_and_clears_selection(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("out", "hello world"))
        await _mouse(app, pilot, out, 3, 0, button=3)  # nichts markiert: nichts kopieren
        assert app.clipboard == ""
        await _drag(pilot, out, (2, 0), (6, 0))
        await _mouse(app, pilot, out, 20, 3, button=3)
        await app.workers.wait_for_complete([w for w in app.workers if w.group == "clipboard"])
        assert app.clipboard == "hello"
        assert app.screen.get_selected_text() is None


@pytest.mark.parametrize("hidden_by", ["session", "tab"])
async def test_output_written_while_hidden_uses_the_full_width(make_app, hidden_by):
    app = make_app()
    text = " ".join(f"word{i}" for i in range(40))
    async with app.run_test(size=(120, 40)) as pilot:
        out = await _ready(app, pilot, ("out", text))
        expected = [strip.text for strip in out.lines]
        first, tabs = app.session, app._q("#tabs")
        out.clear_all()
        if hidden_by == "session":
            await pilot.press("ctrl+n")
        else:
            tabs.active = "tab-history"
        await pilot.pause()
        assert not out.region.width
        out.add_line(OutputLine("out", text))
        out.add_line(OutputLine("out", "end"))
        out.rerender()  # z.B. Theme-Wechsel, während die Ausgabe verborgen ist
        await pilot.pause()
        if hidden_by == "session":
            await app.switch_session(first.number)
        else:
            tabs.active = "tab-output"
        await pilot.pause()
        await pilot.pause()
        out.add_line(OutputLine("out", "after"))
        assert [strip.text.rstrip() for strip in out.lines] == [*(row.rstrip() for row in expected), "  end", "  after"]
        assert len(out._joins) == len(out.lines)

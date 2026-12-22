"""Startbildschirm (BootScreen): Zeitplan, Darstellung, Überspringen."""

from creme.config import Config
from creme.registry import LoadError, discover
from creme.ui import splash
from creme.ui.splash import BootScreen, post_lines, post_steps, progress_bar, stage_text


def test_logo_rows_have_equal_width_and_narrow_chars():
    assert len({len(r) for r in splash.LOGO}) == 1
    assert set("".join(splash.LOGO)) <= {"█", " "}


def test_progress_bar():
    assert progress_bar(0, 10) == ("╸", "━" * 9)
    done, rest = progress_bar(0.5, 10)
    assert len(done) + len(rest) == 10 and done.endswith("╸")
    assert progress_bar(1.0, 10) == ("━" * 10, "")
    assert progress_bar(7, 10) == ("━" * 10, "")          # wird begrenzt


def test_stage_text_follows_progress():
    assert stage_text(0) == "Plugins laden …"
    assert stage_text(0.45) == "Maskottchen wecken …"
    assert stage_text(1.0) == "Bereit."


def test_post_lines_show_real_plugins_skips_and_errors(sample_plugins):
    reg = discover(Config({"plugins": {"disabled": ["system"]}}))
    reg.errors.append(LoadError("kaputt.py", "SyntaxError"))
    lines = post_lines(reg, "Palast (dunkel)")
    kinds = {(ln.kind, ln.text) for ln in lines}
    assert ("ok", "obsidian") in kinds and ("ok", "faultier") in kinds
    assert ("off", "system") in kinds
    assert ("fail", "kaputt.py") in kinds
    assert lines[0].kind == "head" and lines[-1].kind == "start"
    assert any(ln.detail == "Palast (dunkel)" for ln in lines)
    obsidian = next(ln for ln in lines if ln.text == "obsidian")
    assert "Befehle" in obsidian.detail


def test_post_steps_are_increasing():
    steps = post_steps(post_lines(None))
    assert steps == sorted(steps) and steps[0] == 0 and len(set(steps)) == len(steps)


async def test_splash_shows_at_start_and_any_key_skips(make_app):
    app = make_app(splash=True)
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, BootScreen)
        await pilot.press("x")
        await pilot.pause()
        assert not isinstance(app.screen, BootScreen)
        assert app.focused is app.query_one("#commands")


async def test_splash_click_skips(make_app):
    app = make_app(splash=True)
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.click(offset=(5, 5))
        await pilot.pause()
        assert not isinstance(app.screen, BootScreen)


async def test_splash_runs_through_all_phases_and_ends_by_itself(make_app):
    app = make_app(splash=True, theme="kiesel")
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        boot = app.screen
        boot.stop_timer()
        post, logo = boot.query_one("#boot-post"), boot.query_one("#boot-logo")
        seen_post = seen_logo = False
        while not boot.finished:
            boot.advance()
            if not boot.finished:
                seen_post |= post.display
                seen_logo |= logo.display
        await pilot.pause()
        assert seen_post and seen_logo
        assert not isinstance(app.screen, BootScreen)


async def test_notices_wait_until_splash_is_gone(make_app):
    app = make_app(splash=True, theme="gibtsnicht")
    app.config.error = "Testfehler"
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        assert not any("Testfehler" in n.message for n in app._notifications)
        app.screen.finish()
        await pilot.pause()
        assert any("Testfehler" in n.message for n in app._notifications)


def test_splash_follows_animations_by_default():
    assert Config({}).splash is True
    assert Config({"animations": False}).splash is False
    assert Config({"animations": False, "splash": True}).splash is True
    assert Config({"splash": False}).splash is False


def test_splash_has_no_textual_internal_clashes():
    inherited = set()
    for base in BootScreen.__mro__[1:]:
        inherited |= set(vars(base))
    own = [n for n, v in vars(BootScreen).items() if callable(v) and n.startswith("_") and not n.startswith("__")]
    assert not set(own) & inherited


def test_logo_is_two_coloured_and_fits_80_columns():
    from creme.ui.splash import LOGO, LOGO_WIDTH, TUI_COL
    assert {len(row) for row in LOGO} == {LOGO_WIDTH} and LOGO_WIDTH <= 78
    assert all(row[TUI_COL - 1] == " " for row in LOGO)  # Farbwechsel genau in der Lücke zwischen E und T


async def test_tagline_and_bar_are_centred_below_logo(make_app):
    from creme.ui.splash import LOGO_WIDTH, REVEAL, BootScreen
    app = make_app()
    async with app.run_test() as pilot:
        screen = BootScreen(autoplay=False)
        app.push_screen(screen); await pilot.pause()
        lines = str(screen.logo_text(REVEAL + 1)).split("\n")
        for line in (next(x for x in lines if "Toolset" in x), next(x for x in lines if "%" in x)):
            left, right = len(line) - len(line.lstrip()), LOGO_WIDTH - len(line.rstrip())
            assert abs(left - right) <= 1


async def test_top_bar_shows_name_in_two_colours(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause()
        text = app.query_one("#logo").render()
        assert str(text).strip().endswith("cremetui v1.0.0") and app.title == "cremetui"

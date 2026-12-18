import pytest

from creme.plugins.fs24 import hpa_to_inhg, inhg_to_hpa, plugin
from creme.testing import run_command


def test_conversion_matches_profile_function():
    # PowerShell: "{0} hPa = {1:N2} inHg" -f 1013, 1013*0.02953
    assert f"{hpa_to_inhg(1013):.2f}" == "29.91"
    assert inhg_to_hpa(hpa_to_inhg(1000)) == pytest.approx(1000)


async def test_hpa_command():
    res = await run_command(plugin, "hpa-to-inhg", {"hpa": 1013.25})
    assert res.ok and res.has("success", "1013.25 hPa = 29.92 inHg")
    assert not any(l.level == "warn" for l in res.lines)


async def test_inhg_command_with_decimals_setting():
    res = await run_command(plugin, "inhg-to-hpa", {"inhg": 29.92}, settings={"decimals": 1})
    assert res.ok and res.has("success", "29.92 inHg = 1013.2 hPa")


async def test_implausible_value_warns():
    res = await run_command(plugin, "hpa-to-inhg", {"hpa": 29.92})  # inHg versehentlich als hPa
    assert res.ok and res.has("warn", "ausserhalb")


def test_alias_from_profile():
    cmd = next(c for c in plugin.commands if c.id == "hpa-to-inhg")
    assert "fs24-convert-pressure" in cmd.aliases

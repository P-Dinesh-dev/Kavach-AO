"""tools.soft404: random made-up path probe, echo detection. Offline."""

from __future__ import annotations

import httpx
import respx

from tools.soft404 import check

PROBE = r"https://iiest\.ac\.in/kavach-[0-9a-f]{12}-\w+"


async def test_site_that_echoes_the_path_into_title_is_soft404_and_echoes():
    def echo(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        return httpx.Response(200, text=f"<html><title>Page not found: {path}</title></html>", headers={"content-type": "text/html"})

    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(url__regex=PROBE).mock(side_effect=echo)
        result = await check("iiest.ac.in")
    assert result.status == 200
    assert result.is_soft404 is True
    assert result.echoes_path is True
    assert result.probe_url.startswith("https://iiest.ac.in/kavach-")


async def test_real_404_is_not_soft404():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(url__regex=PROBE).mock(return_value=httpx.Response(404, text="Not here", headers={"content-type": "text/html"}))
        result = await check("https://iiest.ac.in/")
    assert result.status == 404
    assert result.is_soft404 is False
    assert result.echoes_path is False


async def test_200_without_echo_is_soft404_but_not_echoing():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(url__regex=PROBE).mock(
            return_value=httpx.Response(200, text="<title>Welcome</title>", headers={"content-type": "text/html"})
        )
        result = await check("iiest.ac.in")
    assert result.is_soft404 is True
    assert result.echoes_path is False


async def test_network_error_is_not_a_soft404():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(url__regex=PROBE).mock(side_effect=httpx.ReadTimeout("slow"))
        result = await check("iiest.ac.in")
    assert result.status is None
    assert result.is_soft404 is False

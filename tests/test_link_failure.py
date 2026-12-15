"""Telegram 链路故障判定测试

- 连接层异常算断连，服务端应答与程序 bug 不算
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import GetMe
from aiohttp import ClientError
from aiohttp_socks import (
    ProxyConnectionError,
    ProxyError,
    ProxyTimeoutError,
)

from finshin_adapter_tg._internal.session import SSLUnverifiedSession, is_link_failure
from finshin_sdk import bind_link_report


class TestIsLinkFailure(unittest.TestCase):
    """链路层判定"""

    LINK = (
        ProxyConnectionError("x"),
        ProxyTimeoutError("x"),
        ProxyError("x"),
        ClientError("x"),
        TelegramNetworkError(method=GetMe(), message="x"),
        ConnectionRefusedError("x"),
    )
    SERVER_OR_BUG = (
        TelegramBadRequest(method=GetMe(), message="x"),
        TypeError("x"),
        ValueError("x"),
    )

    def test_link_failure_classification(self) -> None:
        """连不上算断链，服务端明文答复与代码错都不算"""
        for exc in self.LINK:
            with self.subTest(type(exc).__name__):
                self.assertTrue(is_link_failure(exc))
        for exc in self.SERVER_OR_BUG:
            with self.subTest(type(exc).__name__):
                self.assertFalse(is_link_failure(exc))


async def _link_fail(self: object, bot: object, method: object, timeout: int) -> None:
    from aiogram.exceptions import TelegramNetworkError
    from aiogram.methods import GetMe

    raise TelegramNetworkError(method=GetMe(), message="链路断了")


class TestSessionLinkReporting(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.failures: list[tuple[str, BaseException, str | None]] = []
        bind_link_report(
            lambda api, error, proxy: self.failures.append((api, error, proxy)),
            lambda: None,
        )

    async def _make_request(self, report_link: bool) -> None:
        from aiogram import Bot
        from aiogram.client.session.aiohttp import AiohttpSession

        session = SSLUnverifiedSession(proxy=None, report_link=report_link)
        bot = Bot(token="123:abc", session=session)
        with patch.object(AiohttpSession, "make_request", _link_fail):
            with self.assertRaises(TelegramNetworkError):
                await session.make_request(bot, GetMe())

    async def test_probe_session_stays_off_the_counter(self) -> None:
        await self._make_request(False)
        self.assertEqual(self.failures, [])

    async def test_engine_session_reports_failure(self) -> None:
        await self._make_request(True)
        self.assertEqual([item[0] for item in self.failures], ["GetMe"])
        self.assertIsInstance(self.failures[0][1], TelegramNetworkError)


if __name__ == "__main__":
    unittest.main()

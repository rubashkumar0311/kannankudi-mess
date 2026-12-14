"""
telegram_notifier.py
--------------------
Telegram alert notifier for the Zerodha Algo Bot paper trading system.

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from a .env file.
If credentials are not set, falls back to clean console printing
so the bot never crashes due to missing Telegram config.

Usage:
    from telegram_notifier import TelegramNotifier
    notifier = TelegramNotifier()
    notifier.send_message("Hello from the bot!")
    notifier.send_trade_alert(symbol, side, entry, exit, pnl, reason)
    notifier.send_daily_summary(stats_dict)
    commands = notifier.poll_updates(timeout=1)
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Optional, List, Dict

try:
    from dotenv import load_dotenv
    load_dotenv()  # load .env if present
except ImportError:
    pass

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False


class TelegramNotifier:
    """
    Sends messages via Telegram Bot API or prints to console.

    Environment variables:
        TELEGRAM_BOT_TOKEN   - Bot token from @BotFather
        TELEGRAM_CHAT_ID     - Target chat ID (strict - only this chat is authorized)
    """

    def __init__(self) -> None:
        self.bot_token: Optional[str] = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id: Optional[str] = os.environ.get("TELEGRAM_CHAT_ID")
        self.enabled = bool(self.bot_token and self.chat_id and _HAS_REQUESTS)

        # Offset for getUpdates polling (avoid processing old messages)
        self._offset = 0

        if not self.enabled:
            missing = []
            if not self.bot_token:
                missing.append("TELEGRAM_BOT_TOKEN")
            if not self.chat_id:
                missing.append("TELEGRAM_CHAT_ID")
            if not _HAS_REQUESTS:
                missing.append("requests package")
            print(
                f"[TelegramNotifier] Running in console-only mode "
                f"(missing: {', '.join(missing)})"
            )

    # ------------------------------------------------------------------ #
    # Core send (timeout=10 on all Telegram API calls)
    # ------------------------------------------------------------------ #
    def send_message(self, text: str) -> bool:
        """Send a plain text message with 10s timeout."""
        if self.enabled:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
            }
            try:
                resp = requests.post(url, json=payload, timeout=10)
                return resp.status_code == 200
            except Exception as exc:
                print(f"[TelegramNotifier] Send failed: {exc}")
        # Console fallback (replace rupee symbol for clean Windows CMD output)
        console_text = self._to_console(text)
        print(f"\n{'=' * 60}\n{console_text}\n{'=' * 60}\n")
        return True

    # ------------------------------------------------------------------ #
    # Polling listener (strict chat ID check)
    # ------------------------------------------------------------------ #
    def poll_updates(self, timeout: int = 0) -> List[Dict]:
        """Poll Telegram for new messages from the authorized chat only.

        Parameters
        ----------
        timeout : int
            Long-poll timeout in seconds (0 = return immediately).

        Returns
        -------
        list of dicts with keys: text (str), chat_id (str)
        Only messages from TELEGRAM_CHAT_ID are returned.
        """
        if not self.enabled:
            return []

        url = f"https://api.telegram.org/bot{self.bot_token}/getUpdates"
        params = {
            "offset": self._offset,
            "limit": 100,
            "timeout": timeout,
            "allowed_updates": ["message"],
        }

        commands: List[Dict] = []

        try:
            resp = requests.get(url, params=params, timeout=timeout + 5)
            data = resp.json()
            if data.get("ok"):
                for update in data.get("result", []):
                    self._offset = update["update_id"] + 1
                    message = update.get("message", {})
                    if message:
                        msg_chat_id = str(message.get("chat", {}).get("id", ""))
                        text = message.get("text", "").strip()
                        # Strict chat ID check - only authorized chat
                        if msg_chat_id == self.chat_id and text:
                            commands.append({"text": text, "chat_id": msg_chat_id})
        except Exception as exc:
            print(f"[TelegramNotifier] Poll error: {exc}")

        return commands

    # ------------------------------------------------------------------ #
    # Trade alerts
    # ------------------------------------------------------------------ #
    def send_trade_alert(
        self,
        symbol: str,
        strategy: str,
        side: str,
        entry: float,
        exit_price: Optional[float] = None,
        shares: int = 0,
        pnl: Optional[float] = None,
        reason: str = "",
        hold_days: int = 0,
    ) -> bool:
        """Send a formatted trade entry / exit alert."""
        if exit_price is None:
            # Entry alert
            text = (
                f"<b>[BUY] PAPER BUY</b>\n"
                f"<b>Strategy:</b> {strategy}\n"
                f"<b>Symbol:</b> {symbol}\n"
                f"<b>Side:</b> {side}\n"
                f"<b>Entry:</b> INR {entry:,.2f}\n"
                f"<b>Shares:</b> {shares}\n"
                f"<b>Reason:</b> {reason}\n"
                f"<b>Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M IST')}"
            )
        else:
            # Exit alert
            pnl_str = f"INR {pnl:,.2f}" if pnl is not None else "N/A"
            pnl_emoji = "[WIN]" if pnl is not None and pnl > 0 else "[LOSS]"
            text = (
                f"<b>{pnl_emoji} PAPER EXIT</b>\n"
                f"<b>Strategy:</b> {strategy}\n"
                f"<b>Symbol:</b> {symbol}\n"
                f"<b>Side:</b> {side}\n"
                f"<b>Entry:</b> INR {entry:,.2f}  |  <b>Exit:</b> INR {exit_price:,.2f}\n"
                f"<b>Shares:</b> {shares}\n"
                f"<b>P&L:</b> {pnl_str}\n"
                f"<b>Reason:</b> {reason}\n"
                f"<b>Hold:</b> {hold_days} day(s)\n"
                f"<b>Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M IST')}"
            )
        return self.send_message(text)

    # ------------------------------------------------------------------ #
    # Daily summary
    # ------------------------------------------------------------------ #
    def send_daily_summary(self, stats: dict) -> bool:
        """Send end-of-day summary for both strategies."""
        lines = [
            "<b>[SUMMARY] DAILY PAPER TRADING SUMMARY</b>",
            f"<b>Date:</b> {datetime.now().strftime('%Y-%m-%d')}",
            "",
        ]
        for name in ("Strategy B", "Strategy C"):
            s = stats.get(name, {})
            lines.append(
                f"<b>{name}</b>\n"
                f"  Capital: INR {s.get('capital', 0):,.2f}\n"
                f"  Trades: {s.get('trades', 0)}  |  Wins: {s.get('wins', 0)}  |  "
                f"Win Rate: {s.get('win_rate', 0):.1f}%\n"
                f"  P&L: INR {s.get('pnl', 0):+,.2f}  |  Max DD: {s.get('max_dd', 0):.2f}%\n"
                f"  Open Positions: {s.get('open_positions', 0)}"
            )
        lines.append("")
        lines.append(
            f"<b>Total P&L:</b> INR {stats.get('total_pnl', 0):+,.2f}\n"
            f"<b>Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M IST')}"
        )
        return self.send_message("\n".join(lines))

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _to_console(text: str) -> str:
        """Replace rupee symbol and emojis for clean Windows CMD output."""
        return (
            text.replace("📈", "[BUY]")
            .replace("📉", "[SELL]")
            .replace("✅", "[WIN]")
            .replace("❌", "[LOSS]")
            .replace("📊", "[SUMMARY]")
            .replace("\u20b9", "INR ")
        )

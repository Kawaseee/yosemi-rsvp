"""Application configuration loaded from config.yaml and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    guild_id: int
    channel_id: int
    target_role_id: int
    send_start_notification: bool = True
    token: str = ""

    @classmethod
    def load(cls, path: str | Path = "config.yaml") -> "Config":
        load_dotenv()
        config_path = Path(path)
        if not config_path.exists():
            raise FileNotFoundError(
                f"設定ファイルがありません: {config_path}. "
                "config.example.yaml をコピーして作成してください。"
            )
        with config_path.open("r", encoding="utf-8") as file:
            values = yaml.safe_load(file) or {}

        required = ("guild_id", "channel_id", "target_role_id")
        missing = [key for key in required if key not in values]
        if missing:
            raise ValueError(f"config.yaml に必要な設定がありません: {', '.join(missing)}")

        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise ValueError(".env の DISCORD_TOKEN が設定されていません。")

        raw_start_notification = values.get("send_start_notification", True)
        if isinstance(raw_start_notification, str):
            send_start_notification = raw_start_notification.strip().lower() in {"1", "true", "yes", "on"}
        else:
            send_start_notification = bool(raw_start_notification)

        try:
            return cls(
                guild_id=int(values["guild_id"]),
                channel_id=int(values["channel_id"]),
                target_role_id=int(values["target_role_id"]),
                send_start_notification=send_start_notification,
                token=token,
            )
        except (TypeError, ValueError) as error:
            raise ValueError("guild_id / channel_id / target_role_id は整数で指定してください。") from error

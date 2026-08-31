"""Entry point for the Discord attendance bot."""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from attendance import AttendanceCog, AttendanceService, AttendanceView
from config import Config
from database import Database
from scheduler import Scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


class AttendanceBot(commands.Bot):
    def __init__(self, config: Config, database: Database) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)
        self.config = config
        self.database = database
        self.service = AttendanceService(self, database, config)
        self.scheduler = Scheduler(self.service)

    async def setup_hook(self) -> None:
        await self.database.initialize()
        self.add_view(AttendanceView(self.service))
        await self.add_cog(AttendanceCog(self.service))
        guild = discord.Object(id=self.config.guild_id)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        logger.info("Slash Commandを同期しました: %d件", len(synced))

    async def on_ready(self) -> None:
        logger.info("ログインしました: %s (id=%s)", self.user, self.user.id if self.user else "?")
        if not self.scheduler.is_running():
            self.scheduler.start()

    async def close(self) -> None:
        self.scheduler.stop()
        await super().close()

    async def on_app_command_error(self, interaction: discord.Interaction, error: discord.app_commands.AppCommandError) -> None:
        if isinstance(error, discord.app_commands.errors.CheckFailure):
            message = "このコマンドを実行する権限がありません。"
        else:
            logger.exception("Slash Commandでエラーが発生しました", exc_info=error)
            message = "処理中にエラーが発生しました。Botのログを確認してください。"
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


def main() -> None:
    config = Config.load()
    bot = AttendanceBot(config, Database("data/attendance.db"))
    bot.run(config.token, log_handler=None)


if __name__ == "__main__":
    main()

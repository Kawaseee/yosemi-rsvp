"""Discord UI, attendance formatting, and administrator slash commands."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Awaitable, Callable

import discord
from discord import app_commands
from discord.ext import commands

from config import Config
from database import Database, Event
from utils import JST, discord_timestamp, format_event_date, format_short_date, next_sunday

logger = logging.getLogger(__name__)

STATUS_LABELS = {"yes": "参加", "maybe": "未定", "no": "不参加"}


def manager_check(interaction: discord.Interaction) -> bool:
    member = interaction.user
    return isinstance(member, discord.Member) and (
        member.guild_permissions.administrator or member.guild_permissions.manage_guild
    )


class AttendanceView(discord.ui.View):
    """Persistent view. The event is resolved from the poll message ID."""

    def __init__(self, service: "AttendanceService") -> None:
        super().__init__(timeout=None)
        self.service = service

    async def handle(self, interaction: discord.Interaction, status: str) -> None:
        if interaction.guild_id != self.service.config.guild_id:
            await interaction.response.send_message("このサーバーでは利用できません。", ephemeral=True)
            return
        user = interaction.user
        if not isinstance(user, discord.Member) or user.bot:
            await interaction.response.send_message("Botアカウントは回答できません。", ephemeral=True)
            return
        if self.service.config.target_role_id not in {role.id for role in user.roles}:
            await interaction.response.send_message("対象Roleを持つメンバーのみ回答できます。", ephemeral=True)
            return

        event = await self.service.db.get_event_by_poll_message(interaction.message.id)
        if event is None:
            await interaction.response.send_message("この出欠募集は見つかりません。", ephemeral=True)
            return
        changed = await self.service.db.upsert_attendance(event.id, user.id, status)
        verb = "変更しました" if changed else "にしました"
        await interaction.response.send_message(
            f"👤 {user.display_name}さんが{discord_timestamp(event.event_date, 'F')}の回答を『{STATUS_LABELS[status]}』{verb}。",
            ephemeral=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @discord.ui.button(label="参加", emoji="✅", style=discord.ButtonStyle.success, custom_id="attendance:yes")
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button["AttendanceView"]) -> None:
        await self.handle(interaction, "yes")

    @discord.ui.button(label="未定", emoji="❓", style=discord.ButtonStyle.secondary, custom_id="attendance:maybe")
    async def maybe(self, interaction: discord.Interaction, button: discord.ui.Button["AttendanceView"]) -> None:
        await self.handle(interaction, "maybe")

    @discord.ui.button(label="不参加", emoji="❌", style=discord.ButtonStyle.danger, custom_id="attendance:no")
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button["AttendanceView"]) -> None:
        await self.handle(interaction, "no")


class ResetView(discord.ui.View):
    def __init__(self, on_confirm: Callable[[], Awaitable[None]]) -> None:
        super().__init__(timeout=60)
        self.on_confirm = on_confirm

    @discord.ui.button(label="削除する", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button["ResetView"]) -> None:
        await self.on_confirm()
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content="今週のイベントデータを削除しました。", view=self)

    @discord.ui.button(label="キャンセル", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button["ResetView"]) -> None:
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content="削除をキャンセルしました。", view=self)


class AttendanceService:
    def __init__(self, bot: commands.Bot, db: Database, config: Config) -> None:
        self.bot = bot
        self.db = db
        self.config = config

    def channel(self) -> discord.TextChannel | None:
        channel = self.bot.get_channel(self.config.channel_id)
        return channel if isinstance(channel, discord.TextChannel) else None

    def guild(self) -> discord.Guild | None:
        return self.bot.get_guild(self.config.guild_id)

    async def target_members(self) -> list[discord.Member]:
        guild = self.guild()
        if guild is None:
            raise RuntimeError(f"設定Guildが見つかりません: {self.config.guild_id}")
        role = guild.get_role(self.config.target_role_id)
        if role is None:
            raise RuntimeError(f"設定Roleが見つかりません: {self.config.target_role_id}")
        try:
            if not guild.chunked:
                await guild.chunk(cache=True)
        except discord.DiscordException:
            logger.exception("Guildメンバーの取得に失敗しました: guild_id=%s", guild.id)
        return [member for member in role.members if not member.bot]

    async def create_poll(self, event_date: date | None = None) -> tuple[Event, bool]:
        event_date = event_date or next_sunday(datetime.now(JST).date())
        event = await self.db.get_or_create_event(event_date)
        if event.poll_sent or event.poll_message_id:
            return event, False
        if not await self.db.claim_action(event.id, "poll"):
            return event, False
        channel = self.channel()
        if channel is None:
            await self.db.release_action(event.id, "poll")
            raise RuntimeError(f"設定Channelが見つかりません: {self.config.channel_id}")
        embed = discord.Embed(
            title="📅 今週の定例イベント",
            description="今週参加できますか？\n下のボタンから回答してください。",
            color=discord.Color.blurple(),
        )
        embed.add_field(
            name="日時",
            value=f"{discord_timestamp(event_date, 'F')}\n（日本時間の日曜日22:00）",
            inline=False,
        )
        embed.set_footer(text=f"event_id={event.id}")
        try:
            role_mention = f"<@&{self.config.target_role_id}>"
            message = await channel.send(
                content=role_mention,
                embed=embed,
                view=AttendanceView(self),
                allowed_mentions=discord.AllowedMentions(roles=True),
            )
        except discord.DiscordException:
            await self.db.release_action(event.id, "poll")
            logger.exception("出欠募集メッセージの送信に失敗しました")
            raise
        await self.db.set_poll_message_id(event.id, message.id)
        return event, True

    async def _send_once(self, event: Event, action: str, sender: Callable[[], Awaitable[discord.Message]]) -> bool:
        if not await self.db.claim_action(event.id, action):
            return False
        try:
            await sender()
        except discord.DiscordException:
            await self.db.release_action(event.id, action)
            logger.exception("定期メッセージ送信に失敗しました: action=%s event=%s", action, event.event_date)
            raise
        return True

    async def remind(self, event: Event) -> bool:
        members = await self.target_members()
        statuses = await self.db.statuses(event.id)
        unanswered = [member for member in members if member.id not in statuses]
        if not unanswered:
            return False
        channel = self.channel()
        if channel is None:
            raise RuntimeError(f"設定Channelが見つかりません: {self.config.channel_id}")
        mentions = " ".join(member.mention for member in unanswered)
        content = (
            "⚠️ 出欠確認のお願い\n\n次の定例イベントについて、\n"
            f"日時: {discord_timestamp(event.event_date, 'F')}\n"
            "まだ回答していない方は出欠回答をお願いします。\n\n"
            f"{mentions}\n\n上の出欠確認メッセージから回答してください。"
        )
        return await self._send_once(event, "reminder", lambda: channel.send(content=content))

    async def announce(self, event: Event) -> bool:
        members = await self.target_members()
        statuses = await self.db.statuses(event.id)
        yes = [member.display_name for member in members if statuses.get(member.id) == "yes"]
        maybe = [member.display_name for member in members if statuses.get(member.id) == "maybe"]
        channel = self.channel()
        if channel is None:
            raise RuntimeError(f"設定Channelが見つかりません: {self.config.channel_id}")
        lines = [
            "📢 次の定例イベント",
            "",
            discord_timestamp(event.event_date, "F"),
            "",
            f"✅ 参加予定：{len(yes)}名",
            *[f"・{name}" for name in yes],
            "",
            f"❓ 未定：{len(maybe)}名",
            *[f"・{name}" for name in maybe],
            "",
            f"{discord_timestamp(event.event_date, 'R')}開始です！",
        ]
        content = "\n".join(lines)
        # Discord content is limited to 2,000 characters. Keep names readable and safe.
        if len(content) > 2000:
            content = content[:1980].rstrip() + "\n…（人数が多いため一部省略）"
        return await self._send_once(event, "announcement", lambda: channel.send(content=content))

    async def start_notification(self, event: Event) -> bool:
        if not self.config.send_start_notification:
            return False
        channel = self.channel()
        if channel is None:
            raise RuntimeError(f"設定Channelが見つかりません: {self.config.channel_id}")
        return await self._send_once(
            event,
            "start",
            lambda: channel.send(content="🎉 定例イベント開始です！\n\n参加予定の皆さん、よろしくお願いします！"),
        )

    async def status_text(self, event: Event) -> str:
        members = await self.target_members()
        statuses = await self.db.statuses(event.id)
        counts = {"yes": 0, "maybe": 0, "no": 0}
        unanswered: list[str] = []
        for member in members:
            status = statuses.get(member.id)
            if status in counts:
                counts[status] += 1
            else:
                unanswered.append(member.display_name)
        names = []
        for label, status in (("参加", "yes"), ("未定", "maybe"), ("不参加", "no")):
            current = [member.display_name for member in members if statuses.get(member.id) == status]
            if current:
                names.append(f"{label}: {', '.join(current)}")
        return "\n".join(
            [
                f"📊 {discord_timestamp(event.event_date, 'd')}の出欠状況",
                "",
                f"✅ 参加：{counts['yes']}",
                f"❓ 未定：{counts['maybe']}",
                f"❌ 不参加：{counts['no']}",
                f"⚠️ 未回答：{len(unanswered)}",
                *names,
            ]
        )[:2000]


class AttendanceCog(commands.Cog):
    def __init__(self, service: AttendanceService) -> None:
        self.service = service

    async def _current_event(self) -> Event:
        event_date = next_sunday(datetime.now(JST).date())
        return await self.service.db.get_or_create_event(event_date)

    @app_commands.command(name="attendance_status", description="今週の出欠状況を表示します")
    @app_commands.check(manager_check)
    async def attendance_status(self, interaction: discord.Interaction) -> None:
        event = await self._current_event()
        await interaction.response.send_message(await self.service.status_text(event), ephemeral=True)

    @app_commands.command(name="attendance_create", description="今週の出欠募集を作成します")
    @app_commands.check(manager_check)
    async def attendance_create(self, interaction: discord.Interaction) -> None:
        event, created = await self.service.create_poll()
        message = "今週の出欠募集を作成しました。" if created else "今週の出欠募集はすでに存在します。"
        await interaction.response.send_message(message, ephemeral=True)

    @app_commands.command(name="attendance_remind", description="現在の未回答者に催促します")
    @app_commands.check(manager_check)
    async def attendance_remind(self, interaction: discord.Interaction) -> None:
        event = await self._current_event()
        sent = await self.service.remind(event)
        await interaction.response.send_message(
            "未回答者に催促を投稿しました。" if sent else "未回答者はいないか、すでに催促済みです。",
            ephemeral=True,
        )

    @app_commands.command(name="attendance_announce", description="現在の参加者一覧を投稿します")
    @app_commands.check(manager_check)
    async def attendance_announce(self, interaction: discord.Interaction) -> None:
        event = await self._current_event()
        sent = await self.service.announce(event)
        await interaction.response.send_message(
            "参加者一覧を投稿しました。" if sent else "参加者一覧はすでに投稿済みです。",
            ephemeral=True,
        )

    @app_commands.command(name="attendance_reset", description="今週のイベントデータを削除します")
    @app_commands.check(manager_check)
    async def attendance_reset(self, interaction: discord.Interaction) -> None:
        event = await self._current_event()

        async def confirm() -> None:
            await self.service.db.delete_event(event.id)

        await interaction.response.send_message(
            f"{format_short_date(event.event_date)}のイベントデータを削除します。よろしいですか？",
            view=ResetView(confirm),
            ephemeral=True,
        )

    @app_commands.command(name="attendance_help", description="利用可能なコマンドを表示します")
    @app_commands.check(manager_check)
    async def attendance_help(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            "利用可能な管理コマンド:\n"
            "/attendance_status /attendance_create /attendance_remind\n"
            "/attendance_announce /attendance_reset /attendance_help",
            ephemeral=True,
        )

"""
Discord Embedカード生成・投稿モジュール

色帯ルール:
  達成率 80%以上 → 緑
  達成率 50〜79% → 黄
  達成率 50%未満  → 赤
  データなし       → グレー
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
import discord
from collector import MemberReport
from analyzer import FeedbackAnalyzer

JST = timezone(timedelta(hours=9))
WEEKDAY_JP = ['月', '火', '水', '木', '金', '土', '日']

COLOR_GREEN  = discord.Color.from_str('#2ecc71')
COLOR_YELLOW = discord.Color.from_str('#f1c40f')
COLOR_RED    = discord.Color.from_str('#e74c3c')
COLOR_GRAY   = discord.Color.from_str('#95a5a6')


def _color(rate: Optional[float]) -> discord.Color:
    if rate is None:
        return COLOR_GRAY
    if rate >= 80:
        return COLOR_GREEN
    if rate >= 50:
        return COLOR_YELLOW
    return COLOR_RED


def _progress_bar(rate: Optional[float]) -> str:
    if rate is None:
        return '記録なし'
    filled = round(rate / 10)
    return '█' * filled + '░' * (10 - filled) + f'  {rate:.0f}%'


def _build_embed(report: MemberReport, feedback: str) -> discord.Embed:
    rate = report.achievement_rate
    now_jst = datetime.now(JST)

    # 集計対象の7日間（当日含む）
    end_date   = now_jst.date()
    start_date = end_date - timedelta(days=6)
    week_start = start_date.strftime('%m/%d')
    week_end   = end_date.strftime('%m/%d')

    embed = discord.Embed(
        title=f'📊 {report.member_name}さんの週次レポート',
        description=f'集計期間：{week_start} 〜 {week_end}',
        color=_color(rate),
    )

    # 達成率フィールド
    if rate is not None:
        rate_val = (
            f'{_progress_bar(rate)}\n'
            f'{report.achieved_count}/{len(report.morning_days)}日達成'
        )
    else:
        rate_val = '宣言チャンネルへの投稿がありませんでした'
    embed.add_field(name='📈 達成率', value=rate_val, inline=False)

    # 日付→DayRecord の辞書（MMDD形式でルックアップ）
    day_map = {day.date_str: day for day in report.days}

    # 7日間を全日表示（投稿のない日は「投稿なし」）
    current = start_date
    while current <= end_date:
        date_str  = current.strftime('%m%d')
        wd        = WEEKDAY_JP[current.weekday()]
        field_name = f'📅 {current.strftime("%m/%d")}({wd})'

        day = day_map.get(date_str)

        if day and day.morning:
            m = day.morning
            if day.achieved is True:
                status_str = '⭕️ 達成'
            elif day.achieved is False:
                status_str = '❌ 未達成'
            else:
                status_str = '－ 振り返りなし'

            lines = [
                f'目標：{m.goal}',
                f'達成：{status_str}',
            ]
            if day.evening and day.evening.comment:
                lines.append(f'振り返り：{day.evening.comment}')

            field_value = '\n'.join(lines)
        else:
            field_value = '投稿なし'

        embed.add_field(name=field_name, value=field_value[:1024], inline=False)
        current += timedelta(days=1)

    # AIフィードバックフィールド
    embed.add_field(name='💬 フィードバック', value=feedback[:1024], inline=False)
    embed.set_footer(text='🟩 80%以上  🟨 50〜79%  🟥 50%未満')

    return embed


async def _already_posted_this_week(channel: discord.TextChannel, bot_id: int) -> bool:
    """今週すでにレポートを投稿済みかチェックする（重複投稿防止）"""
    since = datetime.now(timezone.utc) - timedelta(days=7)
    try:
        async for msg in channel.history(after=since, limit=200):
            if msg.author.id != bot_id:
                continue
            for embed in msg.embeds:
                if embed.title and '週次レポート' in embed.title:
                    return True
    except Exception as e:
        print(f'重複チェックエラー（チェックをスキップします）: {e}')
    return False


class ReportGenerator:
    async def post_reports(
        self,
        report_channel: discord.TextChannel,
        member_reports: dict,
        analyzer: FeedbackAnalyzer,
        bot_user: discord.ClientUser,
        force: bool = False,
    ) -> None:
        """全メンバー分のEmbedカードをレポートチャンネルに投稿する"""
        if not force and await _already_posted_this_week(report_channel, bot_user.id):
            print('今週のレポートはすでに投稿済みです。スキップします。（強制実行: !report_force）')
            return

        now_jst = datetime.now(JST)
        header = (
            f'# 📅 週次レポート — {now_jst.strftime("%Y年%m月%d日")}\n'
            '過去7日間の目標達成状況をまとめました！お疲れさまでした🎉'
        )
        await report_channel.send(header)

        if not member_reports:
            await report_channel.send('今週は宣言チャンネルへの投稿がありませんでした。')
            return

        for report in member_reports.values():
            try:
                feedback = await analyzer.generate_feedback(report)
                embed = _build_embed(report, feedback)
                await report_channel.send(embed=embed)
            except discord.Forbidden:
                print(f'ERROR: {report.member_name} のレポート投稿に失敗しました（権限不足）。')
            except Exception as e:
                print(f'ERROR: {report.member_name} のレポート投稿中にエラーが発生しました: {e}')

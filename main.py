"""
Discord週次レポートBot エントリポイント

通常起動:  python main.py           → 毎週木曜 21:00 JST に自動投稿
手動送信:  python main.py --report  → 即座に投稿して終了（重複チェックあり）
強制送信:  python main.py --force   → 重複チェックなしで投稿して終了
"""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
import discord
from aiohttp import web
from discord.ext import commands, tasks
from dotenv import load_dotenv

from collector import MessageCollector
from analyzer import FeedbackAnalyzer
from reporter import ReportGenerator

load_dotenv()

JST          = timezone(timedelta(hours=9))
ANNOUNCE_CH  = os.getenv('ANNOUNCE_CHANNEL_NAME', '今日やること宣言🦑')
REPORT_CH    = os.getenv('REPORT_CHANNEL_NAME', '隔週報告☘️')
REPORT_HOUR  = int(os.getenv('REPORT_HOUR', '21'))
GUILD_ID     = int(os.getenv('GUILD_ID', '0'))

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

collector = MessageCollector()
analyzer  = FeedbackAnalyzer()
reporter  = ReportGenerator()


# ─── チャンネル取得 ────────────────────────────────────────────────────────────

def _get_channel(name: str) -> discord.TextChannel | None:
    if GUILD_ID:
        guild = bot.get_guild(GUILD_ID)
        return discord.utils.get(guild.text_channels, name=name) if guild else None
    for guild in bot.guilds:
        ch = discord.utils.get(guild.text_channels, name=name)
        if ch:
            return ch
    return None


# ─── レポート生成本体 ──────────────────────────────────────────────────────────

async def _run_report(force: bool = False) -> None:
    announce_ch = _get_channel(ANNOUNCE_CH)
    report_ch   = _get_channel(REPORT_CH)

    if announce_ch is None:
        print(f'ERROR: チャンネル「{ANNOUNCE_CH}」が見つかりません。チャンネル名を確認してください。')
        return
    if report_ch is None:
        print(f'ERROR: チャンネル「{REPORT_CH}」が見つかりません。チャンネル名を確認してください。')
        return

    print(f'週次レポート生成開始 (force={force})...')
    member_reports = await collector.collect(announce_ch)
    await reporter.post_reports(report_ch, member_reports, analyzer, bot.user, force=force)
    print('週次レポートの投稿が完了しました。')


# ─── 自動スケジューラー（毎分チェック） ───────────────────────────────────────

@tasks.loop(minutes=1)
async def _scheduler():
    now = datetime.now(JST)
    # 木曜日(weekday=3) の指定時刻ちょうどに実行
    if now.weekday() == 3 and now.hour == REPORT_HOUR and now.minute == 0:
        await _run_report(force=False)


@_scheduler.before_loop
async def _before_scheduler():
    await bot.wait_until_ready()


# ─── イベント ─────────────────────────────────────────────────────────────────

# 起動モードをon_readyで参照できるようにフラグで管理
_RUN_MODE = 'daemon'  # 'daemon' | 'report' | 'force'


@bot.event
async def on_ready():
    print('=' * 40)
    print(f'Bot起動: {bot.user} (ID: {bot.user.id})')
    print(f'宣言チャンネル    : {ANNOUNCE_CH}')
    print(f'レポートチャンネル: {REPORT_CH}')

    if _RUN_MODE == 'daemon':
        print(f'自動実行          : 毎週木曜 {REPORT_HOUR}:00 JST')
        print('=' * 40)
        _scheduler.start()
    else:
        force = (_RUN_MODE == 'force')
        print(f'手動送信モード (force={force})')
        print('=' * 40)
        await _run_report(force=force)
        await bot.close()


# ─── ヘルスチェック用ダミーサーバー ─────────────────────────────────────────────
# RenderのWeb ServiceはHTTPポートの待ち受けが無いとデプロイが完了しない。
# Bot自体はHTTPサーバーを必要としないため、判定を通すためだけに空レスポンスを返す。

async def _start_healthcheck_server() -> None:
    port = int(os.getenv('PORT', '8080'))
    app = web.Application()
    app.router.add_get('/', lambda request: web.Response(text='OK'))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    print(f'ヘルスチェック用サーバーをポート{port}で起動しました。')


# ─── 起動 ─────────────────────────────────────────────────────────────────────

async def _main(token: str) -> None:
    await _start_healthcheck_server()
    await bot.start(token)


if __name__ == '__main__':
    token = os.getenv('DISCORD_TOKEN', '')
    if not token or token.startswith('ここに'):
        raise SystemExit(
            'エラー: .env の DISCORD_TOKEN を設定してください。\n'
            '例: DISCORD_TOKEN=MTExxx...'
        )

    args = sys.argv[1:]
    if '--force' in args:
        _RUN_MODE = 'force'
    elif '--report' in args:
        _RUN_MODE = 'report'

    asyncio.run(_main(token))

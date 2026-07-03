"""
メッセージ収集・パース・集計モジュール

投稿フォーマット（今日やること宣言🦑チャンネル）:

【目標宣言】
0620
①今日の目標
②期限
③今日の一言

【振り返り】
0620⭕️
②一言コメント（どうだったか）
"""

import re
from datetime import datetime, timedelta, timezone, date
from dataclasses import dataclass, field
from typing import Optional
import discord

JST = timezone(timedelta(hours=9))
MORNING_MARKER = '【目標宣言】'
EVENING_MARKER = '【振り返り】'

_MMDD = r'(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])'
MMDD_RE        = re.compile(r'^' + _MMDD + r'$')
MMDD_STATUS_RE = re.compile(r'^' + _MMDD + r'(⭕️|✅|❌|〇|×|○|△)\s*(.*)?$')


@dataclass
class MorningEntry:
    date_str: str
    goal: str
    deadline: str
    morning_comment: Optional[str]


@dataclass
class EveningEntry:
    date_str: str
    achieved: bool
    comment: Optional[str]


@dataclass
class DayRecord:
    date_str: str
    date_obj: date
    morning: Optional[MorningEntry] = None
    evening: Optional[EveningEntry] = None

    @property
    def achieved(self) -> Optional[bool]:
        return self.evening.achieved if self.evening else None


@dataclass
class MemberReport:
    member_id: int
    member_name: str
    days: list = field(default_factory=list)

    @property
    def morning_days(self) -> list:
        return [d for d in self.days if d.morning is not None]

    @property
    def achievement_rate(self) -> Optional[float]:
        """達成率 = ⭕️件数 ÷ 朝の投稿日数 × 100"""
        m = self.morning_days
        if not m:
            return None
        achieved = sum(1 for d in m if d.achieved is True)
        return achieved / len(m) * 100

    @property
    def achieved_count(self) -> int:
        return sum(1 for d in self.morning_days if d.achieved is True)


# ─── 内部パーサー ──────────────────────────────────────────────────────────────

def _strip_prefix(line: str) -> str:
    """①②③などの番号プレフィックスを除去する"""
    for ch in ['①', '②', '③', '④', '⑤']:
        if line.startswith(ch):
            return line[len(ch):].strip()
    return line.strip()


def _parse_morning(lines: list) -> Optional[MorningEntry]:
    """【目標宣言】以降の行リストをパースする"""
    date_str = None
    start = 0
    for i, line in enumerate(lines):
        if MMDD_RE.match(line.strip()):
            date_str = line.strip()
            start = i + 1
            break
    if date_str is None:
        return None

    goal = deadline = morning_comment = None
    for line in lines[start:]:
        line = line.strip()
        if not line:
            continue
        if line.startswith('①'):
            goal = _strip_prefix(line)
        elif line.startswith('②'):
            deadline = _strip_prefix(line)
        elif line.startswith('③'):
            morning_comment = _strip_prefix(line)

    return MorningEntry(
        date_str=date_str,
        goal=goal or '（未記入）',
        deadline=deadline or '（未設定）',
        morning_comment=morning_comment,
    )


def _parse_evening(lines: list) -> Optional[EveningEntry]:
    """【振り返り】以降の行リストをパースする"""
    date_str = None
    achieved = None
    inline_comment = ''
    comment_start = 0

    for i, line in enumerate(lines):
        m = MMDD_STATUS_RE.match(line.strip())
        if m:
            date_str = m.group(1) + m.group(2)
            achieved = m.group(3) in ('⭕️', '✅', '〇', '○')
            inline_comment = m.group(4).strip() if m.group(4) else ''
            comment_start = i + 1
            break

    if date_str is None:
        return None

    comment = inline_comment or None
    if not comment:
        for line in lines[comment_start:]:
            text = _strip_prefix(line.strip())
            if text:
                comment = text
                break

    return EveningEntry(date_str=date_str, achieved=achieved, comment=comment)


def _to_date(date_str: str, ref: datetime) -> date:
    """MMDD文字列をdateオブジェクトに変換する（年はrefから推定）"""
    mm, dd = int(date_str[:2]), int(date_str[2:])
    year = ref.astimezone(JST).year
    try:
        return date(year, mm, dd)
    except ValueError:
        return ref.astimezone(JST).date()


# ─── メイン収集クラス ──────────────────────────────────────────────────────────

class MessageCollector:
    async def collect(self, channel: discord.TextChannel) -> dict:
        """過去7日分のメッセージを収集し、メンバーごとのMemberReportを返す"""
        since = datetime.now(timezone.utc) - timedelta(days=7)

        member_days: dict[int, dict[str, DayRecord]] = {}
        member_names: dict[int, str] = {}

        try:
            async for msg in channel.history(after=since, limit=2000, oldest_first=True):
                if msg.author.bot:
                    continue

                uid = msg.author.id
                member_names[uid] = msg.author.display_name
                content = msg.content
                raw_lines = content.split('\n')
                body_lines = [l for l in raw_lines if l.strip()]

                if MORNING_MARKER in content:
                    # 【目標宣言】マーカーあり
                    idx = next((i for i, l in enumerate(raw_lines) if MORNING_MARKER in l), None)
                    if idx is not None:
                        # 次のマーカーまで、またはメッセージ末尾までを朝パート対象にする
                        eve_idx = next((i for i, l in enumerate(raw_lines)
                                        if EVENING_MARKER in l), len(raw_lines))
                        morning_scope = [l for l in raw_lines[idx + 1:eve_idx] if l.strip()]
                        entry = _parse_morning(morning_scope)
                        if entry:
                            self._set_day(member_days, uid, entry.date_str,
                                          msg.created_at, morning=entry)

                if EVENING_MARKER in content:
                    # 【振り返り】マーカーあり
                    idx = next((i for i, l in enumerate(raw_lines) if EVENING_MARKER in l), None)
                    if idx is not None:
                        after_lines = [l for l in raw_lines[idx + 1:] if l.strip()]
                        entry = _parse_evening(after_lines)
                        if entry:
                            self._set_day(member_days, uid, entry.date_str,
                                          msg.created_at, evening=entry)

                elif MORNING_MARKER not in content and \
                        any(MMDD_STATUS_RE.match(l.strip()) for l in body_lines):
                    # マーカーなし・日付＋⭕️/❌ → 振り返りとして認識
                    entry = _parse_evening(body_lines)
                    if entry:
                        self._set_day(member_days, uid, entry.date_str,
                                      msg.created_at, evening=entry)

                elif any(MMDD_RE.match(l.strip()) for l in body_lines) and \
                     any(l.strip().startswith('①') for l in body_lines):
                    # マーカーなし・日付＋①②③ → 目標宣言として認識
                    entry = _parse_morning(body_lines)
                    if entry:
                        self._set_day(member_days, uid, entry.date_str,
                                      msg.created_at, morning=entry)

        except discord.Forbidden:
            print(f'ERROR: #{channel.name} へのアクセス権がありません。Botの権限を確認してください。')
            return {}
        except Exception as e:
            print(f'ERROR: メッセージ取得中にエラーが発生しました: {e}')
            return {}

        result: dict[int, MemberReport] = {}
        for uid, days_map in member_days.items():
            sorted_days = sorted(days_map.values(), key=lambda d: d.date_obj)
            result[uid] = MemberReport(
                member_id=uid,
                member_name=member_names[uid],
                days=sorted_days,
            )
        return result

    def _set_day(
        self,
        member_days: dict,
        uid: int,
        date_str: str,
        ref: datetime,
        morning: Optional[MorningEntry] = None,
        evening: Optional[EveningEntry] = None,
    ) -> None:
        if uid not in member_days:
            member_days[uid] = {}
        if date_str not in member_days[uid]:
            member_days[uid][date_str] = DayRecord(
                date_str=date_str,
                date_obj=_to_date(date_str, ref),
            )
        if morning:
            member_days[uid][date_str].morning = morning
        if evening:
            member_days[uid][date_str].evening = evening

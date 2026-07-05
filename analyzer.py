"""
Geminiを使ったパーソナライズフィードバック生成モジュール
"""

import asyncio
import os
from google import genai
from dotenv import load_dotenv
from collector import MemberReport

load_dotenv()

_MODEL = 'gemini-2.5-flash-lite'
_MAX_RETRIES = 3
_RETRY_BASE_DELAY_SEC = 2
_client: genai.Client | None = None


def _get_client() -> genai.Client:
    """Clientはここで初めて生成する（インポート時にAPIキー検証で落ちるのを防ぐ）"""
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.getenv('GEMINI_API_KEY', ''))
    return _client


def _build_prompt(report: MemberReport) -> str:
    rate = report.achievement_rate
    lines = [
        f'メンバー名: {report.member_name}',
        f'今週の達成率: {f"{rate:.0f}%" if rate is not None else "投稿なし"}',
        '',
        '【今週の詳細】',
    ]
    for day in report.morning_days:
        achieved_str = '達成' if day.achieved is True else ('未達成' if day.achieved is False else '振り返りなし')
        lines.append(f'- {day.date_str}: 目標「{day.morning.goal}」→ {achieved_str}')
        if day.evening and day.evening.comment:
            lines.append(f'  振り返り: {day.evening.comment}')

    lines += [
        '',
        '上記のデータをもとに、このメンバーへの個別フィードバックを日本語で3〜4文で書いてください。',
        '・具体的な目標内容や振り返りコメントに言及してください',
        '・来週に向けた具体的なアドバイスを1つ含めてください',
        '・励ましのトーンで、でも具体的に書いてください',
        '・「〇〇さん」と名前で呼びかけてください',
    ]
    return '\n'.join(lines)


def _fallback_feedback(report: MemberReport) -> str:
    rate = report.achievement_rate
    if rate is None:
        return '今週は宣言チャンネルへの投稿がありませんでした。来週はぜひ一言でも書いてみてください！'
    achieved = report.achieved_count
    total = len(report.morning_days)
    if rate >= 80:
        return f'今週は{total}日中{achieved}日達成と、とても高い達成率でした！来週もこの調子でいきましょう！'
    elif rate >= 50:
        return f'今週は{total}日中{achieved}日達成できました。できなかった日の原因を少し振り返ると、来週さらに良くなりそうです！'
    else:
        return f'今週は{total}日中{achieved}日の達成でした。まず1つだけ確実に終わらせることを意識してみましょう！'


class FeedbackAnalyzer:
    async def generate_feedback(self, report: MemberReport) -> str:
        if not os.getenv('GEMINI_API_KEY'):
            return _fallback_feedback(report)

        prompt = _build_prompt(report)
        last_error: Exception | None = None

        for attempt in range(_MAX_RETRIES):
            try:
                response = await _get_client().aio.models.generate_content(
                    model=_MODEL,
                    contents=prompt,
                )
                return response.text.strip()
            except Exception as e:
                last_error = e
                if attempt < _MAX_RETRIES - 1:
                    delay = _RETRY_BASE_DELAY_SEC * (2 ** attempt)
                    print(f'Gemini APIエラー ({report.member_name}, {attempt + 1}回目): {e} '
                          f'→ {delay}秒後にリトライします')
                    await asyncio.sleep(delay)

        print(f'Gemini APIエラー ({report.member_name}, {_MAX_RETRIES}回とも失敗): {last_error}')
        return _fallback_feedback(report)

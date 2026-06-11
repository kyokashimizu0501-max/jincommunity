"""
達成率ベースの固定フィードバック生成モジュール
"""

from collector import MemberReport


class FeedbackAnalyzer:
    def generate_feedback(self, report: MemberReport) -> str:
        rate = report.achievement_rate

        if rate is None:
            return '今週は宣言チャンネルへの投稿がありませんでした。来週はぜひ一言でも書いてみてください！'

        achieved = report.achieved_count
        total = len(report.morning_days)

        if rate >= 80:
            return (
                f'今週は{total}日中{achieved}日達成と、とても高い達成率でした！'
                'コツコツ続けていることが結果に表れています。'
                '来週もこの調子でいきましょう！'
            )
        elif rate >= 50:
            return (
                f'今週は{total}日中{achieved}日達成できました。'
                '半分以上クリアできているのは十分な成果です。'
                'できなかった日の原因を少し振り返ると、来週さらに良くなりそうです！'
            )
        else:
            return (
                f'今週は{total}日中{achieved}日の達成でした。'
                '難しい週だったかもしれませんが、宣言を続けていること自体が大切な一歩です。'
                'まず1つだけ確実に終わらせることを意識してみると、流れが変わってくるかもしれません！'
            )

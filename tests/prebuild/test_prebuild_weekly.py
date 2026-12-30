"""Exercise weekly rollups against the actual single-game renderer, with synthetic records."""
from datetime import date, datetime
import re
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from scripts import build_prebuild_weekly as weekly
from scripts import build_prebuild_report as report
from tests.prebuild.test_prebuild_report import record, BUG


def sample(game, problems, mode='只自检', day='2026-12-15', hour=9, seconds=600, demo=False):
    blocks, pending = [], set()
    for i, (code, title, level, status) in enumerate(problems, 1):
        detail = BUG.replace('BUG-001 简短问题标题', f'BUG-{i:03d} {title}').replace('P2', level)
        detail = detail.replace(report.FIXED, status).replace('F11、D12、T13、H08', code + '、D12')
        blocks.append(detail)
        if status == report.OPEN:
            pending.add(code)
    text = record('\n\n'.join(blocks), gate=report.HOLD if pending else report.WAIT, mode=mode)
    text = text.replace('| 游戏 | 演示项目 |', f'| 游戏 | {game} |').replace('| 日期 | 2026-12-19 |', f'| 日期 | {day} |')
    text = text.replace('| 构建 | 演示项目 |', '| 构建 | B-016 |')
    if demo:
        text = text.replace('| 首要原因 | 演示项目 |', '| 首要原因 | 模拟示例 |')
    for code in pending:
        text = re.sub(r'(\| '+code+r' [^\n]+)通过 \|', r'\1待修复 |', text)
    timer = None
    if seconds is not None:
        start = int(datetime.fromisoformat(f'{day}T{hour:02d}:00:00+08:00').timestamp()*1000)
        events = [['自检', start]]
        tick = start + 1000*seconds
        if mode in ('只修复', '自检并修复'):
            events.extend([['修复', tick], ['复验', tick+132000]])
            tick += 212000
        events.extend([['生成报告', tick], ['完成', tick+77000]])
        timer = dict(mode=mode, events=events, approved=[f'BUG-{i+1:03d}' for i in range(len(problems))])
        if mode == '只修复':
            timer['origin'] = dict(game=game, build='B-016', titles={
                f'BUG-{i+1:03d}': issue[1] for i, issue in enumerate(problems)})
    return report.build(text, timer)


class TestWeekly(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.monday = date(2026, 12, 14)
        self.a = ('F11', '广告播放未暂停音乐', 'P2', weekly.OPEN)
        self.fixed = (*self.a[:3], weekly.FIXED)

    def add(self, name, outputs, ext='md'):
        path = self.base/(name+'.'+ext)
        path.write_text(outputs['PrebuildReport.'+ext], encoding='utf-8')

    def result(self, demo=False):
        return weekly.overview([self.base], self.monday, demo)

    def test_zip_dupes_and_fixes(self):
        data = sample('拼图', [self.a])
        self.add('转发 (1)', data)
        with ZipFile(self.base/'工程组.zip', 'w') as book:
            for k, v in data.items():
                book.writestr('游戏/周报/'+k, v)
        self.add('复验', sample('拼图', [self.fixed], '只修复', hour=11), 'html')
        report_data = self.result()
        self.assertEqual((report_data['runs'], report_data['files']['duplicates']), (2, 2))
        self.assertEqual(report_data['counts'], {weekly.FIXED: 1})
        self.assertEqual(report_data['games'][0]['check'], 600000)
        self.assertEqual(report_data['issues'][0]['hits'], 2)
        self.assertEqual(report_data['sample_count'], 1)

    def test_named_exports_and_original_count_once(self):
        data = sample('星港拼图', [self.a])
        for kind in ('md', 'html'):
            self.add('星港拼图_B-016_2026-12-15_第01轮', data, kind)
            self.add('PrebuildReport', data, kind)
        result = self.result()
        self.assertEqual((result['runs'], result['files']['duplicates']), (1, 3))
        self.assertEqual(result['counts'], {weekly.OPEN: 1})

    def test_concurrent_runs_with_same_timestamp(self):
        for i in range(2):
            data = sample('星港拼图', [self.a])
            tag = '<!-- FB-Prebuild-Run ' + str(i)*32 + ' -->'
            for ext in ('md', 'html'):
                data['PrebuildReport.' + ext] += tag
                self.add('星港拼图_B-016_2026-12-15_第0' + str(i+1) + '轮', data, ext)
        result = self.result()
        self.assertEqual((result['runs'], result['files']['duplicates']), (2, 2))
        self.assertEqual(result['issues'][0]['hits'], 2)

    def test_repeat_counted_once_per_game_and_missing_not_fixed(self):
        self.add('甲', sample('甲', [self.a, ('F11', '音量异常', 'P1', weekly.OPEN)]))
        self.add('二次', sample('甲', [], hour=11))
        self.add('乙', sample('乙', [self.a], seconds=300), 'html')
        d = self.result()
        self.assertEqual(d['counts'], {weekly.OPEN: 3})
        self.assertEqual(d['repeats'][0]['games'], ['乙', '甲'])
        self.assertEqual(d['repeats'][0]['count'], 3)
        self.assertEqual(d['median'], 600000)

    def test_untimed_tie_and_missing(self):
        self.add('甲', sample('甲', [self.a], seconds=None))
        self.add('冲突', sample('甲', [self.fixed], mode='自检并修复', seconds=None), 'html')
        data = self.result()
        self.assertEqual(data['counts'], {weekly.CONFLICT: 1})
        self.assertEqual(data['untimed'], 2)
        self.assertIsNone(data['median'])
        self.assertIsNone(data['games'][0]['check'])
        self.assertTrue(data['warnings'])

    def test_interval_mock_escape_and_empty(self):
        self.assertEqual(weekly.week_start('2026-W51'), self.monday)
        self.assertEqual(weekly.week_start('2026-12-20'), self.monday)
        self.add('周一', sample('<script>甲&乙</script>', [], day='2026-12-14'))
        self.add('本周末', sample('周日', [], day='2026-12-20'))
        self.add('上周', sample('上周', [], day='2026-12-13'))
        self.add('下周', sample('下周', [], day='2026-12-21'))
        self.add('示例', sample('游戏', [self.a], demo=True))
        d = self.result()
        self.assertEqual(d['runs'], 2)
        self.assertEqual(d['files']['outside'], 2)
        self.assertEqual(d['files']['excluded'], 1)
        self.assertEqual(self.result(demo=True)['runs'], 1)
        page = weekly.render(d)
        self.assertIn('&lt;script&gt;甲&amp;乙&lt;/script&gt;', page)
        self.assertNotIn('<script>甲', page)
        self.assertIn('没有确认缺陷', page)

    def test_localized_dates_from_pre_patch_v16(self):
        data = sample('甲', [self.a])
        for ext in ('md', 'html'):
            text = data['PrebuildReport.' + ext].replace('2026-12-15', '2026年12月15日')
            text = text.replace('2026年12月15日T', '2026-12-15T')
            self.assertEqual(weekly.parse(text)['day'], '2026-12-15')
            with self.assertRaisesRegex(ValueError, '日期无效'):
                weekly.parse(text.replace('2026年12月15日', '2026年2月30日'))

    def test_bad_data_and_conflicting_copy_not_silently_accepted(self):
        self.add('甲', sample('甲', [self.a]))
        self.add('甲冲突', sample('甲', []))
        self.add('乙', sample('乙', [self.a]))
        data = sample('丙', [self.a])
        data['PrebuildReport.md'] = data['PrebuildReport.md'].replace('确认缺陷 1', '确认缺陷 2')
        self.add('明细缺失', data)
        (self.base/'损坏.zip').write_bytes(b'broken')
        d = self.result()
        self.assertEqual(d['runs'], 1)
        self.assertEqual(len(d['warnings']), 3)
        with self.assertRaises(ValueError):
            weekly.overview([self.base], date(2020, 1, 6))

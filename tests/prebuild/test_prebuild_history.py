"""Offline, multi-round V1.6 to V1.7 checks. All records are disposable."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import build_prebuild_report as report
from scripts import build_prebuild_weekly as weekly
from scripts.build_prebuild_kit import package
from scripts.prebuild import quality_reports
from tests.prebuild.test_prebuild_report import original, record, game_zip


def initial(game='小岛', day='2026-12-14', count=1):
    text = original(game)
    text = text.replace('| 构建 | 演示项目 |', '| 构建 | 10 |').replace('2026-12-19', day)
    issue = text.split('### BUG-001 ')[1].split('## QA 独立补验')[0]
    blocks = ''.join(f'### BUG-{i:03d} 问题{i}'+issue[len('简短问题标题'):] for i in range(1, count+1))
    return text.split('### BUG-001 ')[0]+blocks+'## QA 独立补验'+text.split('## QA 独立补验')[1]


def observed(seed, change='已确认', trigger='通过', normal='通过', adjacent='通过'):
    values = {'原因与依据': '本轮按 F11 重新核对音乐暂停规则', '前置条件': '大厅已开声音',
              '复验步骤': '播放并关闭激励', '预期结果': '关闭后音乐恢复', '正常与相邻回归': '另验插屏',
              '直接影响': '音乐暂停', '间接影响': '共用声道', '风险依据': '仅本地验证',
              '变更核对': change+'｜对照音频模块提交 123 的差异', '原触发实测': trigger+'｜A1 激励期间声轨检查',
              '正常对照实测': normal+'｜A2 音乐暂停后返回', '相邻路径实测': adjacent+'｜A3 插屏结束返回',
              '修复内容': '研发调整音频恢复逻辑', '改动文件': 'audio.ts resume',
              '未验证与限制': '待外部设备复核', '负责人及下一步': '研发核对真机'}
    for k, v in values.items():
        seed = seed.replace(k+'｜待填写', k+'｜'+v)
    return seed


def filled_round(block, day='2026-12-15', gate=report.WAIT, status='通过'):
    text = record(mode='只自检', gate=gate, game='小岛')
    text = text.replace('| 构建 | 演示项目 |', '| 构建 | 11 |').replace('2026-12-19', day)
    text = re.sub(r'(\| F11 [^\n]+)通过 \|', r'\1'+status+' |', text)
    return text.replace('## QA 独立补验', block+'\n\n## QA 独立补验')


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base/'FB-Prebuild-Reports'
        self.path = self.root/'小岛/11/02/PrebuildRecord.md'
        self.cmd = [sys.executable, '-I', 'FB-Prebuild/build_prebuild_report.py']
        with ZipFile(package(self.base/'kit.zip')) as z:
            z.extractall(self.base)

    def call(self, *args, ok=True):
        run = subprocess.run(self.cmd+[str(self.path), *args], cwd=self.base, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0 if ok else 1, run.stderr)
        return run.stdout if ok else run.stderr

    def legacy(self, text, folder='小岛/10/01'):
        path = self.root/folder/'PrebuildReport.md'
        path.parent.mkdir(parents=True)
        path.write_text(report.build(text)['PrebuildReport.md'].replace('V1.7', 'V1.6'))
        return path

    def begin(self):
        self.call('--start', '只自检')
        self.call('--phase', '生成报告')
        return self.path.read_text().split('## 修复问题明细与影响范围')[1].split('## QA 独立补验')[0].strip()

    def test_installed_round_and_weekly(self):
        old = self.legacy(initial(count=4))
        before = old.read_bytes()
        self.legacy(initial('其他游戏', count=8), '其他游戏/10/01')
        self.legacy(initial().replace('问题1','测试样例').replace('首要原因 | 演示项目', '首要原因 | 模拟示例'), '模拟')
        seed = self.begin()
        blocks = re.split('(?=^### BUG-)', seed, flags=re.M)[1:]
        self.assertEqual(len(blocks), 4)
        checks = [observed(blocks[0]), observed(blocks[1], trigger='失败'),
                  observed(blocks[2], adjacent='受阻'), observed(blocks[3], change='未确认', trigger='受阻')]
        source = filled_round('\n\n'.join(checks), gate=report.HOLD, status=report.OPEN)
        self.path.write_text(source)
        self.call()
        outputs = {p.suffix: p for p in (self.root/'提交').iterdir()}
        self.assertEqual(set(outputs), {'.md','.html'})
        self.assertIn('第01轮', outputs['.md'].stem)
        self.assertEqual(old.read_bytes(), before)
        for path in outputs.values():
            parsed = weekly.parse(path.read_text())
            self.assertEqual([x['state'] for x in parsed['bugs']],
                             [weekly.FIXED, weekly.OPEN, weekly.CHANGED, weekly.BLOCKED])
            self.assertEqual(parsed['times'][1:3], [None, None])
            self.assertIn('变更核对', parsed['bugs'][0]['recheck'])
        data = weekly.overview([old, self.root/'提交'], weekly.week_start('2026-12-15'))
        self.assertEqual(data['runs'], 2)
        self.assertEqual(data['files']['duplicates'], 1)
        self.assertEqual(data['counts'], {s:1 for s in weekly.STATES[:-1]})
        self.assertIn('无法复验 1', weekly.render(data))
        self.assertIn('未关闭 3 个', weekly.render(data))
        self.assertEqual(weekly.render(data).count('只读复验依据'), 4)
        self.assertIn('受阻｜A3 插屏结束返回', weekly.render(data))
        self.assertIn('相邻路径实测', self.path.with_name('QARegression.md').read_text())
        for path in outputs.values():
            with self.assertRaises(ValueError):
                weekly.parse(path.read_text().replace('通过｜A3', '受阻｜A3'))
        self.call()
        self.assertEqual(len(list((self.root/'提交').iterdir())), 2)
        self.path = self.root/'小岛/12/03/PrebuildRecord.md'
        seed = self.begin()
        self.assertNotIn('### BUG-001', seed)
        self.assertEqual(seed.count('### BUG-'), 3)
        self.assertNotIn('通过｜A3', seed)
        self.assertIn(' · 11 · BUG-003 · 已改未验证', seed)

    def test_withdraw_misclassification_preserves_audit_only(self):
        old = self.legacy(initial().replace('可观察状态、数值或次数变化', '旧预期必须改播放器'))
        before = old.read_bytes()
        seed = self.begin()
        self.assertNotIn('旧预期必须改播放器', seed)
        for field in ('原因与依据', '前置条件', '复验步骤', '预期结果', '正常与相邻回归', '风险依据'):
            self.assertIn(field+'｜待填写', seed)
        evidence = '撤销误报｜研发负责人｜需求单 A27 的确认记录｜F11 只要求暂停，原要求更换播放器有误'
        block = (observed(seed).replace('已确认｜对照音频模块提交 123 的差异', evidence)
                 .replace('研发调整音频恢复逻辑', '未修改').replace('audio.ts resume', '未修改'))
        for bad in ('撤销误报', '撤销误报｜AI｜旧报告｜无需修改', '撤销误报｜负责人｜待确认｜旧标准有误'):
            with self.assertRaises(ValueError):
                report.parse(filled_round(block.replace(evidence, bad)))
        for wrong in ('失败', '受阻'):
            with self.assertRaises(ValueError):
                report.parse(filled_round(block.replace('通过｜A3', wrong+'｜A3')))
        with self.assertRaises(ValueError):
            report.parse(filled_round(block.replace('改动文件｜未修改', '改动文件｜audio.ts')))
        bundle, sha = game_zip(self.base, '小岛')
        source = filled_round(block, gate=report.READY).replace('未取得', sha)
        self.path.write_text(source)
        self.call('--zip', str(bundle))
        self.assertEqual(old.read_bytes(), before)
        md = self.path.with_name('PrebuildReport.md')
        self.assertIn('确认缺陷 0', md.read_text())
        self.assertIn('已撤销 1', md.read_text())
        self.assertIn('未关闭编号 无', md.read_text())
        self.assertNotIn('BUG-001', self.path.with_name('QARegression.md').read_text())
        self.assertEqual(report.read_source(md.read_bytes())[2], [])
        with self.assertRaises(ValueError):
            report.repair_origin(md, ['BUG-001'])
        quality = []
        for path in (md, md.with_suffix('.html')):
            row = weekly.parse(path.read_text())
            self.assertEqual(row['bugs'][0]['state'], report.WITHDRAWN)
            self.assertIn(evidence, path.read_text())
            html = path.suffix == '.html'
            meta = quality_reports.summary(path.read_text(), html)
            quality.append(quality_reports.parse(path.read_text(), html, meta))
        self.assertEqual(quality[0]['bugs'], [])
        self.assertEqual(quality[0]['key'], quality[1]['key'])
        data = weekly.overview([old, self.root/'提交'], weekly.week_start('2026-12-15'))
        self.assertEqual(data['runs'], 2)
        self.assertEqual(data['issues'], [])
        self.assertEqual(data['counts'], {})
        self.assertEqual(data['withdrawn'][0]['id'], 'BUG-001')
        self.assertIn('已撤销 1 项', weekly.render(data))
        self.path = self.root/'小岛/12/03/PrebuildRecord.md'
        self.assertEqual(self.begin(), '')
        self.path.write_text(initial(day='2026-12-16'))
        self.call()
        self.path = self.root/'小岛/13/04/PrebuildRecord.md'
        self.assertIn('BUG-001 问题1', self.begin())

    def test_invalid_closure_missing_issue_and_wrong_game(self):
        self.legacy(initial())
        seed = observed(self.begin())
        source = filled_round(seed)
        for text in [filled_round(''), source.replace('问题1','改名'), source.replace('小岛','其他'),
                     source.replace('变更核对｜已确认','变更核对｜未确认'),
                     source.replace('通过｜A2 音乐暂停后返回','通过｜未执行'),
                     source.replace('通过｜A2 音乐暂停后返回','通过｜未执行，设备不可用'),
                     source.replace('已确认｜对照音频模块提交 123 的差异','已确认｜未修改'),
                     source.replace('2026-12-15','2026-12-13'),
                     source.replace('自动判定', '待修复'), source.replace(' · 10 · ', ' · 42 · '),
                     source.replace('BUG-001', 'BUG-002'), source.replace('现象与修前证据｜','现象与修前证据｜错误')]:
            self.path.write_text(text)
            self.call(ok=False)
            self.assertFalse(self.path.with_name('PrebuildReport.md').exists())
        self.path.write_text(source)
        self.call('--phase','修复',ok=False)
        self.call()
        self.assertIn('已修复并验证 1', self.path.with_name('PrebuildReport.md').read_text())
        self.path = self.root/'小岛/12/03/PrebuildRecord.md'
        self.assertEqual(self.begin(), '')
        new = initial(day='2026-12-16').replace('问题1', '新问题')
        self.path.write_text(new)
        self.call(ok=False)
        self.path.write_text(new.replace('BUG-001','BUG-002'))
        self.call()
        self.assertIn('BUG-002',self.path.with_name('PrebuildReport.md').read_text())

    def test_missing_from_later_report_and_conflicting_titles(self):
        old = self.legacy(initial())
        self.legacy(filled_round(''), '空白')
        self.assertIn('BUG-001', self.begin())
        self.legacy(initial().replace('问题1','重号'), '重号')
        self.path = self.root/'小岛/12/03/PrebuildRecord.md'
        self.assertIn('冲突', self.call('--start','只自检',ok=False))
        self.assertFalse(self.path.exists())
        self.call('--start','只自检','--game','小岛','--source',str(old))
        self.assertIn('BUG-001 问题1',self.path.read_text())

    def test_submitted_copy_and_nonstandard_folder(self):
        old = self.legacy(initial())
        submitted = self.root / '提交/小岛_10_2026-12-14_第01轮.md'
        submitted.parent.mkdir()
        old.rename(submitted)
        self.path = self.root/'other/PrebuildRecord.md'
        self.assertIn('--game', self.call('--start','只自检',ok=False))
        self.call('--start','只自检','--game','小岛')
        self.assertIn('BUG-001 问题1', self.path.read_text())

    def test_same_day_fix_reopen_and_resume(self):
        self.call('--start','只自检')
        self.path.write_text(initial(day='2026-12-15'))
        self.call('--phase','生成报告')
        self.call()
        self.path = self.root/'小岛/11/fixed/PrebuildRecord.md'
        self.path.write_text(filled_round(observed(self.begin())))
        self.call()
        self.path = self.root/'小岛/11/reopened/PrebuildRecord.md'
        self.assertEqual(self.begin(), '')
        self.path.write_text(initial(day='2026-12-15').replace('| 构建 | 10 |','| 构建 | 11 |'))
        self.call()
        self.path = self.root/'小岛/12/next/PrebuildRecord.md'
        self.assertIn(' · 11 · BUG-001 · 待修复', self.begin())
        data = weekly.overview([self.root/'提交'], weekly.week_start('2026-12-15'))
        self.assertEqual(data['runs'], 3)
        self.assertEqual(data['counts'], {weekly.OPEN: 1})
        self.assertEqual(data['issues'][0]['hits'], 3)

    def test_week_boundary_and_partial_checks_cannot_release(self):
        self.legacy(initial(day='2026-12-13'))
        seed = observed(self.begin(), adjacent='受阻')
        data = filled_round(seed, status='待核验')
        self.path.write_text(data.replace('待研发核验', '可交平台首测'))
        self.call(ok=False)
        self.path.write_text(data)
        self.call()
        report_data = weekly.overview([self.root], weekly.week_start('2026-12-15'))
        self.assertEqual(report_data['runs'], 1)
        self.assertEqual(report_data['counts'], {weekly.CHANGED: 1})
        self.assertIn('2026-12-13',report_data['issues'][0]['recheck']['历史来源'])

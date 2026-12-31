"""Synthetic V1.6 engineering records. No real project or platform access."""
from pathlib import Path
from datetime import date
from contextlib import redirect_stdout
from io import StringIO
import hashlib
import json
from unittest.mock import patch
import re
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import build_prebuild_report as report
from scripts.build_prebuild_kit import FILES, ROOT, package

TEMPLATE = (ROOT / FILES['PrebuildReport.template.md']).read_text(encoding='utf-8')
ENTRY = (ROOT / FILES['AGENTS.md']).read_text(encoding='utf-8')
BUG, QA = re.findall(r'```md\n(.*?)\n```', ENTRY, re.S)
BUG = BUG.replace('P0/P1/P2/P3', 'P2').replace('待修复/已改未验证/已修复并验证', report.FIXED)
BUG = BUG.replace('是/否', '否').replace('高/中/低', '中')
BUG = re.sub(r'现象与修前证据｜.*', '现象与修前证据｜实测｜F11 广告暂停｜激励开始｜背景音乐继续播放｜录屏 A1｜对照关停广告后恢复', BUG)
BUG = re.sub(r'预期结果｜.*', '预期结果｜激励开始后暂停背景音乐', BUG)
QA = QA.replace('高/中/低', '高')


def record(bugs='', qa='', gate=report.WAIT, mode='自检并修复', game='演示项目'):
    source = TEMPLATE.replace('| 模式 | 只自检 |', f'| 模式 | {mode} |')
    source = source.replace('| 日期 | 待填写 |', '| 日期 | 2026-12-19 |')
    source = source.replace('待填写', '演示项目')
    source = source.replace('待核对', '测试依据').replace('未验证', '模拟验证')
    source = source.replace('| 模拟验证 | | |', '| 模拟验证 | D01 记录 | 无 |')
    source = source.replace('| 模拟验证 | | 待核验 |', '| 模拟验证 | 样例结果 | 待核验 |')
    source = source.replace('待研发核验', gate).replace('| 待核验 |', '| 通过 |')
    source = source.replace('| 游戏 | 演示项目 |', f'| 游戏 | {game} |')
    # Synthetic report data only. Static ZIP runs must leave runtime cases open.
    index = []
    for scene, (parent, device) in report.SCENARIOS.items():
        prefix = f'| {scene} | {parent} | 模拟验证 | '
        if mode == '查 ZIP':
            result = '仅静态检查，待补运行证据 | 待核验 |'
            source = re.sub(r'^(\| ' + parent + r' \|.*)通过 \|$', r'\1待核验 |', source, flags=re.M)
        else:
            result = (device or '本地实测') + f'｜证据索引 TEST-{parent} | 通过 |'
            index.append(f'实测索引｜TEST-{parent}｜{scene}｜{device or "本地实测"}｜录屏 A1｜操作后响应符合预期')
        source = source.replace(prefix + '样例结果 | 通过 |', prefix + result)
    source = source.replace('## 发布核验', '\n'.join(index) + '\n\n## 发布核验')
    names = report.name_audit
    data = names.read_table(names.template(names.SLOTS))[1:]
    for row in data:
        item = game + '.zip' if row[1] == '上传 ZIP 文件名' else 'fixture/' + row[1]
        row[2:6] = [item, 'zh', f'「{game}」', '位置依据']
        if row[0] == names.PACKED and gate != report.READY:
            row[4:6] = [names.PENDING, '尚无候选包']
    if gate != report.READY:
        source = re.sub(r'^(\| F1[78] [^\n]+)通过 \|$', r'\1待核验 |', source, flags=re.M)
    source = source[:source.index('| 阶段 |')] + names.table(data) + '\n\n' + source[source.index('## 项目与改动'):]
    return source.replace('## 修复问题明细与影响范围', '## 修复问题明细与影响范围\n\n' + bugs).replace(
        '## QA 独立补验', '## QA 独立补验\n\n' + qa)


def game_zip(folder, game='演示项目'):
    path = Path(folder) / (game + '.zip')
    with ZipFile(path, 'w') as archive:
        archive.writestr('index.html', '<script src="https://connect.facebook.net/en_US/fbinstant.8.0.js"></script>')
        archive.writestr('fbapp-config.json', '{"instant_games":{"navigation_menu_version":"NAV_BAR"}}')
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def original(game="演示项目"):
    source = record(BUG.replace(report.FIXED, report.OPEN), gate=report.HOLD, mode='只自检', game=game)
    return re.sub(r'(\| F11 [^\n]+)通过 \|', r'\1待修复 |', source)


class TestReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.zip, self.sha = game_zip(self.folder)


    def test_name_audit_in_all_reports_and_legacy_sources(self):
        names = report.name_audit
        start = TEMPLATE.index('| 阶段 |')
        self.assertEqual(TEMPLATE[start:TEMPLATE.index('## 项目与改动')].strip(),
                         names.template(names.SLOTS))
        source = record(gate=report.READY, mode='只自检').replace('未取得', self.sha)
        for document in report.build(source, bundle=self.zip).values():
            self.assertIn(names.SECTION, document)
            self.assertIn('专项结论　通过', document)
            self.assertIn('真实分享预览', document)
        legacy = (source.split('## ' + names.SECTION)[0] + '### D02 名称记录\n'
                  + '| 位置 | 语言 | 通过 | 一致 | 同构建核验 |\n' * 10 + source[source.index('## 项目与改动'):])
        self.assertEqual(report.read_source(legacy.encode())[1]['游戏'], '演示项目')
        with self.assertRaises(ValueError):
            report.parse(legacy)

    def test_mobile_evidence_and_static_mode(self):
        source = record(gate=report.READY).replace('未取得', self.sha)
        for output in report.build(source, bundle=self.zip).values():
            for scene in report.SCENARIOS:
                self.assertIn(scene, output)
        with self.assertRaisesRegex(ValueError, '缺iOS真机'):
            report.parse(source.replace('iOS真机｜证据索引 TEST-D16', '本地实测｜模拟长按', 1))
        self.assertEqual(report.parse(record(mode='查 ZIP'))[-1]['D12'], '待核验')

    def test_mobile_observations_are_not_patch_verdicts(self):
        source = record(gate=report.READY, mode='只自检').replace('未取得', self.sha)
        for result in (
            'Android真机｜未执行第二次点击，Pixel 7 / Android 14 / FB 500，首次点开始后已出声，录屏 A1',
            'Android真机｜Pixel 7 / Android 14 / FB 500，首次点开始后已出声，未执行第二次点击，录屏 A1',
            'Android 真机 ｜ 录屏 A1',
            'Android真机｜首次手势后正常播放，未复现无声，录屏 A1',
            'Android真机｜桌面模拟作对照，真机首击后出声，录屏 A1',
            'Android真机｜关闭音乐后仍无声，开启后出声，录屏 A2',
        ):
            with self.subTest(result=result):
                text = source.replace('Android真机｜证据索引 TEST-D12', result, 1)
                for output in report.build(text, bundle=self.zip).values():
                    self.assertIn(result, output)

    def test_mobile_pass_rejects_contradictory_evidence(self):
        source = record(gate=report.READY, mode='只自检').replace('未取得', self.sha)
        for result in (
            'Android真机｜仅桌面模拟，未取得真机',
            'Android真机｜Pixel 7，已复现首次手势后无声',
            'Android真机｜Pixel 7，首次手势后仍无声，录屏 A1',
            'Android真机｜测试用模拟证据',
            'Android真机｜仅静态检查',
            'Android真机｜真机待补，QA 跟进',
            'Android真机｜录屏 A1，复验失败',
            'Android真机｜未执行',
            'Android真机｜通过',
            'Android真机｜',
            'iOS真机｜录屏 A1',
        ):
            with self.subTest(result=result), self.assertRaisesRegex(ValueError, 'Android 冷启动'):
                report.build(source.replace('Android真机｜证据索引 TEST-D12', result, 1), bundle=self.zip)
        with self.assertRaisesRegex(ValueError, 'iOS 下拉系统工具栏返回'):
            report.parse(source.replace('iOS真机｜证据索引 TEST-D03', 'iOS真机｜恢复后仍无法点击，录屏 B2', 1))

    def test_mobile_device_gap_and_partial_gestures(self):
        source = record(qa=QA, gate=report.READY, mode='只自检').replace('未取得', self.sha)
        source = source.replace('Android真机｜证据索引 TEST-D12 | 通过',
                                '已核源码，仅缺真机，QA 补测首击，交接=QA-001 | 外部待验', 1)
        with self.assertRaisesRegex(ValueError, 'D12 不得记通过'):
            report.parse(source)
        source = re.sub(r'^(\| D12 \|.*)通过 \|$', r'\1外部待验 |', source, flags=re.M)
        for scene, result in (
            ('Android 四向平移与双指缩放', 'Android真机｜本作仅横向平移，边界停止，双指缩放不适用，录屏 G1'),
            ('iOS 长按加速、前进等控件', 'iOS真机｜松手后输入已释放，仍惯性滑行，录屏 G2'),
            ('iOS 下拉系统工具栏返回', 'iOS真机｜首击恢复焦点，下一次点击正常，录屏 G3'),
            ('iOS 切后台返回', 'iOS真机｜首击确认继续，无穿透，随后拖动有效，录屏 G4'),
        ):
            row = next(line for line in source.splitlines() if line.startswith('| ' + scene + ' |'))
            source = source.replace(row, row.replace(report.SCENARIOS[scene][1] + '｜证据索引 TEST-' +
                                                     report.SCENARIOS[scene][0], result))
            self.assertIn(result, source)
        _, meta, bugs, _, checks = report.parse(source)
        self.assertEqual((meta['首包结论'], bugs, checks['D12']), (report.READY, [], '外部待验'))
        self.assertEqual((len(report.SCENARIOS), len(checks)), (15, 106))

    def test_name_evidence_blocks_release_even_with_no_open_bug(self):
        source = record(gate=report.READY).replace('未取得', self.sha)
        for raw, why in [('「旧标题」', 'F18'), ('无字标', 'F18'), ('待核验', '本地缺口')]:
            wrong = source.replace('fixture/分享图 | zh | 「演示项目」', 'fixture/分享图 | zh | ' + raw)
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, why):
                report.build(wrong, bundle=self.zip)
        with self.assertRaisesRegex(ValueError, 'F17'):
            report.parse(source.replace('演示项目', '演示项目！'))
        with ZipFile(self.zip, 'w') as archive:
            archive.writestr('index.html', '<title>旧版</title>')
            archive.writestr('fbapp-config.json', '{"instant_games":{"navigation_menu_version":"NAV_BAR"}}')
        sha = hashlib.sha256(self.zip.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, '包内 HTML 标题'):
            report.build(source.replace(self.sha, sha), bundle=self.zip)

    def test_zero_with_pending_device(self):
        source = record(qa=QA, gate=report.READY).replace('模拟验证 | D12、T01、H08 | 通过 |',
                                                        '交接=QA-001 | D12、T01、H08 | 外部待验 |', 1)
        source = source.replace('未取得', self.sha)
        outputs = report.build(source, bundle=self.zip)
        self.assertIn('确认缺陷 0', outputs['PrebuildReport.md'])
        self.assertIn('QA-001', outputs['QARegression.md'])
        self.assertNotIn('BUG-001', outputs['PrebuildReport.html'])
        self.assertEqual(len(report.parse(source)[-1]), 106)

    def test_changed_and_fixed_grouping(self):
        edited = BUG.replace('BUG-001', 'BUG-002').replace(report.FIXED, report.CHANGED)
        outputs = report.build(record(BUG + '\n\n' + edited, QA))
        md, qa, html = (outputs[k] for k in ('PrebuildReport.md', 'QARegression.md', 'PrebuildReport.html'))
        self.assertIn('确认缺陷 2', md)
        self.assertLess(md.index('### BUG-002'), md.index('### BUG-001'))
        self.assertLess(qa.index('### 中 · BUG-001'), qa.index('待研发先处理（1）'))
        self.assertGreater(qa.index('### 中 · BUG-002'), qa.index('待研发先处理（1）'))
        for field in ('直接影响', '间接影响', '正常与相邻回归', '预期结果', 'BUG-001', 'BUG-002', 'QA-001'):
            self.assertTrue(all(field in doc for doc in outputs.values()))
        for target in re.findall(r'href="#([^"]+)"', html):
            self.assertIn('id="' + target + '"', html)

    def test_hold_for_unfixed_even_minor(self):
        issue = BUG.replace(report.FIXED, report.OPEN).replace('P2', 'P3')
        source = re.sub(r'(\| F11 [^\n]+)通过 \|', r'\1待修复 |', record(issue, gate=report.HOLD))
        self.assertIn('待修复 1', report.build(source)['PrebuildReport.md'])
        with self.assertRaises(ValueError):
            report.build(source.replace(report.HOLD, report.WAIT))

    def test_read_only_does_not_require_a_proposed_patch(self):
        source = re.sub(r'^- (修复内容|改动文件)｜.*\n', '', original(), flags=re.M)
        docs = report.build(source)
        for key in ('PrebuildReport.md', 'PrebuildReport.html'):
            self.assertIn('验收目标', docs[key])
            self.assertIn('排查线索', docs[key])
            self.assertIn('预期结果', docs[key])
            self.assertNotIn('修复建议', docs[key])
            self.assertNotIn('拟检查或修改位置', docs[key])
        md = docs['PrebuildReport.md']
        legacy = md.replace('验收目标', '修复建议').replace('排查线索', '拟检查或修改位置')
        for body in (md, legacy, source):
            self.assertEqual(report.read_source(body.encode())[2][0]['状态'], report.OPEN)
        with self.assertRaises(ValueError):
            report.parse(record(re.sub(r'^- 改动文件｜.*\n', '', BUG, flags=re.M)))

    def test_patch_description_not_confused_with_no_change(self):
        for state in (report.FIXED, report.CHANGED):
            issue = BUG.replace(report.FIXED, state)
            issue = re.sub('修复内容｜.*', '修复内容｜无填充时恢复按钮并显示正确提示', issue)
            issue = re.sub('改动文件｜.*', '改动文件｜无障碍.ts', issue)
            self.assertEqual(report.parse(record(issue))[2][0]['状态'], state)
            for field in ('修复内容', '改动文件'):
                for missing in ('无', '无改动', '无修改。', '未修改，待确认', '未修复', '没有修改代码'):
                    with self.subTest(field=field, value=missing), self.assertRaisesRegex(ValueError, '缺补丁'):
                        report.parse(record(re.sub(field+'｜.*', field+'｜'+missing, issue)))

    def test_repair_scenarios_are_not_failure_labels(self):
        for evidence in (
            '无填充时重试提示正常，库存不变，有填充时只发一次',
            '失败后重试成功，余额从 100 降至 90，重试只扣一次',
            '验证失败后重试正常，奖励仅发一次',
            '未登录时不发奖，登录后正常到账',
            '待机后恢复正常，重复扣费未复现',
            '通过｜A1 无填充时零发奖，A2 完播只发一次',
        ):
            with self.subTest(evidence=evidence):
                bug = re.sub('修后验证｜.*', '修后验证｜' + evidence, BUG)
                source = record(bug, gate=report.READY).replace('未取得', self.sha)
                outputs = report.build(source, bundle=self.zip)
                self.assertIn(evidence, outputs['PrebuildReport.md'])
                self.assertEqual(report.read_source(outputs['PrebuildReport.md'].encode())[2][0]['状态'],
                                 report.FIXED)

    def test_fixed_rejects_missing_or_contradictory_verification(self):
        for evidence in (
            '无', '未执行复测', '待验证', '失败', '复验未通过', '已复测，原触发仍失败，仍重复扣费',
            '未完成验证', '未通过验证', '待复核', '无。', '原触发失败，仍扣费',
            '已复测，仍重复扣费', '失败｜A1 仍扣两次', '受阻｜缺测试环境', '通过｜', '通过｜未执行',
        ):
            with self.subTest(evidence=evidence):
                bug = re.sub('修后验证｜.*', '修后验证｜' + evidence, BUG)
                with self.assertRaisesRegex(ValueError, 'BUG-001.*修后验证'):
                    report.parse(record(bug))

    def test_ready_allows_external_followup_in_complete_fields(self):
        note = '运营待核对同构建主页名称，游戏内已核实'
        qa = re.sub('补验原因｜.*', '补验原因｜' + note, QA)
        source = record(qa=qa, gate=report.READY).replace('未取得', self.sha)
        source = source.replace('模拟验证 | D12、T01、H08 | 通过 |',
                                '交接=QA-001 | D12、T01、H08 | 外部待验 |', 1)
        source = source.replace('位置依据', '游戏内已核实，待填写后台回执')
        self.assertIn(note, report.build(source, bundle=self.zip)['PrebuildReport.md'])

    def test_ready_still_rejects_unfilled_template_fields(self):
        ok = record(qa=QA, gate=report.READY).replace('未取得', self.sha)
        for before, after in (
            ('| 游戏 | 演示项目 |', '| 游戏 | 待填写 |'),
            ('位置依据', '待填写'),
            ('| 演示项目 | | | | |', '| 演示项目 | 待核对 | | | |'),
            ('QA-001 独立补验标题', 'QA-001 待填写'),
            ('补验原因｜已核范围、缺什么真实环境和证据', '补验原因｜待核对'),
        ):
            with self.subTest(field=before):
                self.assertIn(before, ok)
                with self.assertRaises(ValueError):
                    report.parse(ok.replace(before, after))

    def test_fail_closed(self):
        ok = record(BUG, QA, report.READY).replace('未取得', self.sha)
        for source in (TEMPLATE, ok.replace('F18 |', 'F17 |'), ok.replace('QA-001', 'BUG-001'),
                       re.sub(r'^\| L6.3 .*$', '', ok, flags=re.M), ok.replace('间接影响｜', '直接影响｜'),
                       ok.replace(self.sha, '无摘要'), ok.replace('F11、D12', 'F99、D12'),
                       ok.replace(report.FIXED, report.CHANGED), ok.replace(' 自检并修复 |', ' 查 ZIP |'),
                       ok.replace(' 通过 |', ' 待核验 |', 1), record(BUG+'\n\n'+BUG),
                       ok.replace('修后验证｜实跑', '修后验证｜未实跑')):
            with self.assertRaises(ValueError):
                report.build(source, bundle=self.zip)

    def test_zip_required_and_rechecked(self):
        source = record(gate=report.READY).replace('未取得', self.sha)
        for bundle in (None, self.folder / 'absent.zip'):
            with self.assertRaisesRegex(ValueError, 'ZIP'):
                report.build(source, bundle=bundle)
        with self.assertRaisesRegex(ValueError, '不符'):
            report.build(source.replace(self.sha, 'a'*64), bundle=self.zip)
        with self.assertRaisesRegex(ValueError, '指定实际'):
            report.build(record().replace('未取得', self.sha))
        for value in report.build(source, bundle=self.zip).values():
            self.assertIn(self.zip.name, value)
            self.assertIn('SHA-256 一致', value)
        with ZipFile(self.zip, 'a') as z:
            z.writestr('extra.txt', 'changed')
        with self.assertRaisesRegex(ValueError, '不符'):
            report.build(source, bundle=self.zip)
        self.zip.write_bytes(b'corrupt')
        damaged = hashlib.sha256(self.zip.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, '须暂缓'):
            report.build(source.replace(self.sha, damaged), bundle=self.zip)

    def test_scoped_repair_never_releases_package(self):
        text = record(BUG, mode='只修复', gate=report.READY).replace('未取得', self.sha)
        with self.assertRaisesRegex(ValueError, '局部复验'):
            report.parse(text)

    def test_invalid_ids_before_start_and_valid_baseline(self):
        raw = self.folder / '初检记录.md'
        raw.write_text(original(), encoding='utf-8')
        fixed = self.folder / '已修复.md'
        fixed.write_text(record(BUG), encoding='utf-8')
        output = self.folder / '新一轮' / 'PrebuildRecord.md'
        for src, ids in [(None, ['BUG-001']), (raw, ['BUG-999']), (raw, ['BUG-001', 'BUG-999']),
                         (raw, ['BUG-001', 'BUG-001']), (fixed, ['BUG-001'])]:
            with self.assertRaises(ValueError):
                report.start_clock(output, '只修复', ids, src)
            self.assertFalse(output.parent.exists())
        for n, src in enumerate([raw, self.folder / '初检报告.md']):
            if n:
                src.write_text(report.build(original())['PrebuildReport.md'], encoding='utf-8')
            path = self.folder / str(n) / output.name
            report.start_clock(path, '只修复', ['BUG-001'], src)
            timer = json.loads(path.with_name(report.CLOCK).read_text(encoding='utf-8'))
            self.assertEqual(timer['origin']['sha256'], hashlib.sha256(src.read_bytes()).hexdigest())
            self.assertEqual(timer['origin']['titles'], {'BUG-001': '简短问题标题'})
            for phase in ('修复', '复验', '生成报告', '完成'):
                timer = report.advance(timer, phase)
            text = record(BUG, mode='只修复')
            self.assertIn('仅授权 BUG-001', report.build(text, timer)['PrebuildReport.md'])
            for bad in (text.replace('简短问题标题', '另一问题'), text.replace('演示项目', '另一款')):
                with self.assertRaisesRegex(ValueError, '不符'):
                    report.build(bad, timer)
        self.assertEqual(raw.read_text(encoding='utf-8'), original())

    def test_dates_are_normalized(self):
        raw = record().replace('2026-12-19', '2024年2月29日')
        for output in report.build(raw).values():
            self.assertIn('2024-02-29', output)
            self.assertNotIn('2024年2月29日', output)
        self.assertEqual(report.parse(raw.replace('2024年2月29日', '2024/2/9'))[1]['日期'], '2024-02-09')
        for bad in ['2026年2月29日', '2026-13-01', '今天']:
            with self.assertRaisesRegex(ValueError, '日期无效'):
                report.build(raw.replace('2024年2月29日', bad))

    def test_escape_and_order(self):
        high = BUG.replace('BUG-001', 'BUG-002').replace('QA优先级｜中', 'QA优先级｜高')
        text = record(BUG+'\n\n'+high).replace('演示项目', r'<script>go()</script>\|测试')
        outputs = report.build(text)
        self.assertNotIn('<script>go()', outputs['PrebuildReport.html'])
        self.assertIn('&lt;script&gt;go()&lt;/script&gt;|测试', outputs['PrebuildReport.html'])
        qa = outputs['QARegression.md']
        self.assertLess(qa.index('BUG-002'), qa.index('BUG-001'))

    def test_clean_install_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with ZipFile(package(folder / 'kit.zip')) as archive:
                self.assertEqual(set(archive.namelist()), {'FB-Prebuild/' + name for name in FILES})
                archive.extractall(folder)
            path = folder / '报告 01' / 'PrebuildRecord.md'
            path.parent.mkdir()
            source = record(BUG, QA)
            path.write_text(source, encoding='utf-8')
            cmd = [sys.executable, '-I', 'FB-Prebuild/build_prebuild_report.py', str(path)]
            result = subprocess.run(cmd, cwd=folder, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            for name, content in report.build(source).items():
                self.assertEqual(path.with_name(name).read_text(encoding='utf-8'), content)
            self.assertEqual(path.read_text(encoding='utf-8'), source)

    def test_submissions_numbering_and_rerender(self):
        root = self.folder / 'FB-Prebuild-Reports'
        def submit(run, game='星港拼图', build='1.2.0', day='2026年12月19日', mode='只自检'):
            path = root / '项目' / run / 'PrebuildRecord.md'
            path.parent.mkdir(parents=True, exist_ok=True)
            text = record(mode=mode, game=game)
            text = text.replace('| 构建 | 演示项目 |', f'| 构建 | {build} |').replace('2026-12-19', day)
            path.write_text(text, encoding='utf-8')
            with redirect_stdout(StringIO()):
                paths = report.generate(path)
            for name, target in paths.items():
                self.assertEqual(target.parent, root.resolve() / '提交')
                self.assertEqual(target.read_bytes(), path.with_name(name).read_bytes())
            self.assertEqual(paths['PrebuildReport.md'].stem, paths['PrebuildReport.html'].stem)
            return paths['PrebuildReport.html']
        first = submit('首检')
        self.assertEqual(first.name, '星港拼图_1.2.0_2026-12-19_第01轮.html')
        first.unlink()
        first.with_suffix('.md').unlink()
        self.assertEqual(submit('查包', mode='查 ZIP').name, '星港拼图_1.2.0_2026-12-19_第02轮.html')
        self.assertEqual(submit('首检'), first)
        self.assertEqual(submit('第三次').name, '星港拼图_1.2.0_2026-12-19_第03轮.html')
        for run, kwargs in [('换游戏', dict(game='拼图二')), ('换构建', dict(build='1.2.1')),
                            ('次日', dict(day='2026/12/20'))]:
            self.assertTrue(submit(run, **kwargs).name.endswith('_第01轮.html'))

    def test_safe_names_preexisting_files_and_isolated_folder(self):
        folder = self.folder / '提交'
        folder.mkdir()
        occupied = folder / '演示项目_演示项目_2026-12-19_第01轮.md'
        occupied.write_text('another report', encoding='utf-8')
        record_path = self.folder / 'PrebuildRecord.md'
        record_path.write_text(record(), encoding='utf-8')
        with redirect_stdout(StringIO()):
            outputs = report.generate(record_path)
        self.assertTrue(outputs['PrebuildReport.md'].name.endswith('第02轮.md'))
        self.assertEqual(occupied.read_text(encoding='utf-8'), 'another report')
        occupied.unlink()
        with redirect_stdout(StringIO()):
            self.assertEqual(report.generate(record_path), outputs)
        self.assertEqual(report.filename_part('A/B:2*?'), 'A-B-2-')
        self.assertNotIn('\\', report.filename_part(r'X\..\test'))
        self.assertLessEqual(len(report.filename_part('长标题' * 70).encode()), 88)



class TestTiming(unittest.TestCase):
    def timer(self, phases, mode='自检并修复', approved=None):
        timer = {'mode': mode, 'approved': approved or [], 'events': [['自检', 1000]]}
        if mode == '只修复':
            timer['origin'] = dict(game='演示项目', build='B1', titles={'BUG-001': '简短问题标题'})
        for phase, ms in phases:
            with patch.object(report, 'now_ms', return_value=ms):
                timer = report.advance(timer, phase)
        return timer

    def test_repeated_cycles_pause_and_total(self):
        timer = self.timer([('修复', 6000), ('复验', 6500), ('暂停', 7300), ('修复', 17300),
                            ('复验', 17800), ('生成报告', 19000), ('完成', 19017)])
        self.assertEqual(timer['stages_ms'], {'自检': 5000, '修复': 1000, '复验': 2000, '生成报告': 17})
        self.assertEqual((timer['active_ms'], timer['elapsed_ms'], timer['paused_ms']), (8017, 18017, 10000))
        for value in report.build(record(BUG), timer).values():
            for stamp in ('00:00:08.017', '00:00:18.017', '00:00:10.000', '00:00:00.017'):
                self.assertIn(stamp, value)
        self.assertEqual(report.duration(90_123_456), '25:02:03.456')

    def test_read_only_modes_and_missing_clock(self):
        self.assertIn('| 模式 | 只自检 |', TEMPLATE)
        for mode in report.READ_ONLY:
            content = record(mode=mode)
            self.assertIn('未计时', report.build(content)['PrebuildReport.md'])
            clock = self.timer([('生成报告', 2500), ('完成', 2502)], mode)
            self.assertIsNone(clock['stages_ms']['修复'])
            self.assertIsNone(clock['stages_ms']['复验'])
            self.assertEqual(report.build(content, clock)['QARegression.md'].count('未执行'), 2)
            for action in ('修复', '复验'):
                with self.assertRaises(ValueError):
                    self.timer([(action, 2000)], mode)
            with self.assertRaises(ValueError):
                report.build(record(BUG, mode=mode), clock)

    def test_allowlist_and_mode(self):
        actions = [('修复', 2000), ('复验', 2400), ('生成报告', 2500), ('完成', 2599)]
        clock = self.timer(actions, '只修复', ['BUG-001'])
        text = record(BUG, mode='只修复')
        self.assertIn('仅授权 BUG-001', report.build(text, clock)['PrebuildReport.md'])
        for invalid in (text.replace('只修复', '自检并修复'), text.replace('BUG-001', 'BUG-002'),
                        record(BUG+'\n\n'+BUG.replace('BUG-001','BUG-002'), mode='只修复')):
            with self.assertRaises(ValueError):
                report.build(invalid, clock)
        with self.assertRaises(ValueError):
            report.build(text, self.timer(actions[2:], '只修复', ['BUG-001']))

    def test_no_rewind_resume_after_final_or_skipped_report(self):
        for actions in [[('生成报告', 999)], [('完成', 1200)],
                        [('生成报告', 1300), ('完成', 1400), ('自检', 1500)]]:
            with self.assertRaises(ValueError):
                self.timer(actions)

    def test_portable_timer_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with ZipFile(package(folder / 'kit.zip')) as archive:
                archive.extractall(folder)
            path = folder / '示例 01' / 'PrebuildRecord.md'
            cmd = [sys.executable, '-I', 'FB-Prebuild/build_prebuild_report.py', str(path)]
            def call(*args, ok=True):
                result = subprocess.run(cmd+list(args), cwd=folder, capture_output=True)
                self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
            call('--start', '只修复', ok=False)
            call('--start', '只自检')
            self.assertEqual(path.read_text(encoding='utf-8'), TEMPLATE.replace(
                '| 日期 | 待填写 |', f'| 日期 | {date.today().isoformat()} |'))
            call('--start', '自检并修复', ok=False)
            call('--phase', '修复', ok=False)
            call('--phase', '生成报告')
            call(ok=False)  # incomplete report is not finalized
            path.write_text(record(mode='只自检'), encoding='utf-8')
            call()
            state = path.with_name('PrebuildTiming.json')
            snapshot = state.read_bytes()
            exports = sorted((path.parent/'提交').iterdir())
            self.assertEqual(len(exports), 2)
            times = json.loads(snapshot)
            self.assertEqual(times['events'][-1][0], '完成')
            self.assertEqual(times['active_ms'], times['elapsed_ms'])
            self.assertEqual(times['active_ms'], times['stages_ms']['自检']+times['stages_ms']['生成报告'])
            call()
            call('--phase', '自检', ok=False)
            self.assertEqual(snapshot, state.read_bytes())
            self.assertEqual(sorted((path.parent/'提交').iterdir()), exports)
            for name, text in report.build(path.read_text(encoding='utf-8'), times).items():
                self.assertEqual(path.with_name(name).read_text(encoding='utf-8'), text)


if __name__ == '__main__':
    unittest.main()

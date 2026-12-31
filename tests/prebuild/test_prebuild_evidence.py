"""Confirmed findings vs leads, device evidence and external follow-up. No game or tool ZIP."""
import re
import unittest

from scripts import build_prebuild_report as report
from tests.prebuild.test_prebuild_report import BUG, QA, original, record


def field(text, name, value):
    return re.sub(r'^- ' + name + '｜.*$', '- ' + name + '｜' + value, text, flags=re.M)


def status(text, key, value):
    return re.sub(r'^(\| ' + re.escape(key) + r' \|.*)通过 \|$', r'\g<1>' + value + ' |', text, flags=re.M)


class FindingEvidenceTests(unittest.TestCase):
    def test_cloud_save_risk_vs_measured_rollback(self):
        text = original().replace('F11、D12、T13、H08', 'D05、T10')
        text = status(text.replace('待修复 |', '通过 |'), 'D05', '待修复')
        text = field(text, '原因与依据', '根因待核，缺后台合并日志')
        text = field(text, '预期结果', '冷启动读到已上传的第 8 关')
        for lead in ('只看源码，未见双端互斥，未做换端实测，未观察到回档',
                     '静态｜T10｜查看保存代码｜未做双端互斥｜save.js 19｜仅查代码',
                     '实测｜T10｜上传后冷启动｜疑似回档｜录屏 S1｜相同账号',
                     '实测｜T10｜上传后冷启动｜读到第 3 关｜无证据｜相同账号',
                     '实测｜T10｜上传后冷启动｜读到第 3 关｜录屏 S1｜未排除'):
            with self.subTest(lead=lead), self.assertRaisesRegex(ValueError, 'BUG-001'):
                report.build(field(text, '现象与修前证据', lead))
        observed = '实测｜T10｜第 8 关上传确认后换端冷启动｜读到第 3 关｜录屏 S1｜同账号同构建同模式'
        docs = report.build(field(text, '现象与修前证据', observed))
        self.assertIn('确认缺陷 1', docs['PrebuildReport.md'])
        self.assertIn('根因待核', docs['PrebuildReport.html'])

    def test_static_violation_needs_direct_proof(self):
        text = status(record(BUG.replace(report.FIXED, report.OPEN), mode='查 ZIP', gate=report.HOLD),
                      'F11', '待修复')
        with self.assertRaisesRegex(ValueError, '查 ZIP'):
            report.parse(text)
        text = field(text, '预期结果', '明文要求｜D12 音频专项｜播放必须使用 Web Audio API')
        text = field(text, '现象与修前证据', '静态｜D12｜首页直接调用｜HTML Audio 播放｜main.js 12｜已排除格式探测')
        self.assertEqual(report.parse(text)[2][0]['状态'], report.OPEN)
        for trigger in ('未使用库代码', '未确认可达', '仅静态命中'):
            with self.subTest(trigger=trigger), self.assertRaisesRegex(ValueError, '静态直接违规'):
                report.parse(text.replace('首页直接调用', trigger))

    def test_unverified_patch_and_explicit_requirement(self):
        for name, value in [('预期结果', '必须增加双端互斥锁'), ('修复内容', '新增互斥锁并拒绝第二端启动'),
                            ('改动文件', '重构音频管理器'), ('正常与相邻回归', '所有按钮增加 500ms 防抖'),
                            ('预期结果', '每次操作都必须上传云端'), ('预期结果', '明文要求｜无｜必须加锁')]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'BUG-001'):
                report.parse(field(original(), name, value))
        report.parse(field(original(), '预期结果', '明文要求｜项目验收单 R12｜必须增加双端互斥锁'))
        old = field(original(), '现象与修前证据', '早期记录的故障描述')
        self.assertEqual(report.read_source(old.encode())[2][0]['id'], 'BUG-001')


class ScenarioEvidenceTests(unittest.TestCase):
    def test_normal_design_and_observed_failures(self):
        pairs = (
            ('iOS 长按加速、前进等控件', '松手已释放，惯性滑行后停下', '松手后仍在加速，实测失败'),
            ('iOS 下拉系统工具栏返回', '首击恢复焦点，下次点击生效', '首击恢复焦点，下次仍无响应'),
            ('商店广告领钻石限次', '按项目每日 5 次，第 6 次无奖励', '第 6 次仍发奖，结论失败'),
            ('钻石图标跨页面一致性', '结算改用高亮图，到账资源仍是钻石', '商店误显示金币，实测失败'),
            ('多语言缺译与切换刷新', '资源含占位符，切换后展示数值 8', '实测失败，切换后仍显示 {0}'),
        )
        for scene, control, failure in pairs:
            with self.subTest(scene=scene):
                _, device = report.SCENARIOS[scene]
                env = (device or '本地实测') + '｜'
                report.check_scenario_pass(scene, device, env + control)
                with self.assertRaisesRegex(ValueError, '冲突'):
                    report.check_scenario_pass(scene, device, env + failure)

    def test_primary_observation_and_comparison(self):
        scene = 'iOS 切后台返回'
        for result in ('切后台恢复后可操作，仅桌面模拟时有延迟，真机录屏 A2 正常',
                       '首击恢复焦点，下一次点击有效｜对照=仅桌面模拟时无法操作'):
            report.check_scenario_pass(scene, 'iOS真机', 'iOS真机｜' + result)
        for result in ('实际无法操作，故障依旧', '仍无法点击｜对照=桌面操作正常',
                       '仅桌面模拟时正常', '待核验｜对照=真机通过', '证据索引 DOES-NOT-EXIST'):
            with self.subTest(result=result), self.assertRaisesRegex(ValueError, scene):
                report.check_scenario_pass(scene, 'iOS真机', 'iOS真机｜' + result)

    def test_index_bound_to_environment_and_scene(self):
        text = record()
        line = next(s for s in text.splitlines() if s.startswith('实测索引｜TEST-D03｜iOS 切后台返回'))
        for wrong in ('', line.replace('iOS真机', '本地实测'), line.replace('录屏 A1', '待补'),
                      line.replace('操作后响应符合预期', '实际无法操作，故障依旧'), line + '\n' + line):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                report.parse(text.replace(line, wrong))
        report.parse(text)

    def test_handoff_missing_wrong_and_reused(self):
        text = status(record(qa=QA.replace('F01、D12、T01', 'D03')), 'D03', '外部待验')
        text = text.replace('iOS真机｜证据索引 TEST-D03 | 通过 |', '缺机，QA 补验返回，交接=QA-001 | 外部待验 |')
        for route in ('', '交接=QA-002', '交接=BUG-001', '交接=运营｜待补'):
            with self.subTest(route=route), self.assertRaisesRegex(ValueError, '外部待验'):
                report.parse(text.replace('交接=QA-001', route))
        with self.assertRaisesRegex(ValueError, '未关联 D03'):
            report.parse(text.replace('关联项｜D03', '关联项｜D12'))
        docs = report.build(text)
        self.assertIn('平台与设备补验（1）', docs['QARegression.md'])
        self.assertIn('确认缺陷 0', docs['PrebuildReport.md'])
        self.assertIn('交接=QA-001', docs['PrebuildReport.html'])

    def test_external_owner_and_bug_route(self):
        text = status(record(), 'L1.1', '外部待验')
        with self.assertRaisesRegex(ValueError, 'L1.1'):
            report.parse(text)
        text = text.replace('模拟验证 | 外部待验 |', '交接=运营｜核对伙伴资格 | 外部待验 |')
        self.assertIn('平台与设备补验（0）', report.build(text)['QARegression.md'])
        text = status(original(), 'D12', '外部待验').replace(
            'Android真机｜证据索引 TEST-D12 | 通过 |', '缺机，交接=BUG-001 | 外部待验 |')
        docs = report.build(text)
        self.assertIn('待研发先处理（1）', docs['QARegression.md'])
        self.assertIn('独立补验 0', docs['PrebuildReport.md'])

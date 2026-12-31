#!/usr/bin/env python3
"""Render one V1.7 Markdown record into three local reports. No game execution."""
import argparse
import hashlib
from datetime import datetime, timezone
import json
import tempfile
import time
import unicodedata
from uuid import uuid4
from collections import Counter
from html import escape as esc
from pathlib import Path
import re
from string import Template
import sys

if __package__:
    from . import name_audit
    from .prebuild_recheck import check_observation, check_target, concrete
    from .check_game_zip import inspect_bundle
    from .prebuild_recheck import FIXED, CHANGED, OPEN, BLOCKED, WITHDRAWN, CLOSED, RECHECK, outcome
else:
    # Keep the portable scripts usable under python -I in a read-only checkout.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import name_audit
    from prebuild_recheck import check_observation, check_target, concrete
    from check_game_zip import inspect_bundle
    from prebuild_recheck import FIXED, CHANGED, OPEN, BLOCKED, WITHDRAWN, CLOSED, RECHECK, outcome

TITLE = '# 研发首包自检报告 · V1.7'
SUMMARY, BUGS, EXTRA = '摘要', '修复问题明细与影响范围', 'QA 独立补验'
MATRIX = {
    '高频专项必检': ('F', 7, (3, 4)),
    '内部与历史必检': ('TH', 5, (1, 2)),
    '工程检查与回归': ('D', 5, (2, 3)),
    '发布核验': ('L', 5, (3,)),
}
IDS = {f'{k}{i:02d}' for k, n in zip('FTHD', (18, 15, 13, 30)) for i in range(1, n + 1)}
IDS.update(f'L{i}.{j}' for i, n in enumerate((4, 6, 6, 3, 8, 3), 1) for j in range(1, n + 1))
LEGACY = TITLE.replace('V1.7', 'V1.6')
HOLD, WAIT, READY = '暂缓交测', '待研发核验', '可交平台首测'
LEVELS = ('P0', 'P1', 'P2', 'P3')
LOCAL = ('通过', '不适用', '外部待验', '待核验', OPEN)
COMMON = '关联项 QA优先级 前置条件 复验步骤 预期结果 正常与相邻回归'.split()
FIELDS = ('等级 状态 模块 新增回归 现象与修前证据 原因与依据 修复内容 改动文件 直接影响 间接影响 '
          '回归风险 风险依据 修后验证 未验证与限制 负责人及下一步').split()
NOTICE = '研发留存。独立首轮与人工二测定稿后再对照，重点回归不替代团队必检。'
TASKS = ('重点回归', '平台与设备补验', '待研发先处理')
EMPTY = '本次范围内未登记确认缺陷，未验证项仍按摘要与逐项记录处理。'


def require(ok, message):
    if not ok:
        raise ValueError(message)


PHASES = ('自检', '修复', '复验', '生成报告')
PAUSE, END = '暂停', '完成'
READ_ONLY = ('只自检', '查 ZIP')
MODES = (*READ_ONLY, '只修复', '自检并修复')
CLOCK = 'PrebuildTiming.json'


def now_ms():
    return time.time_ns() // 1_000_000


def save_clock(path, timer):
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        json.dump(timer, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    Path(stream.name).replace(path)


def report_day(value):
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y年%m月%d日'):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError('日期无效，请填写真实日期 YYYY-MM-DD')


def read_source(raw, *, include_withdrawn=False):
    source = raw.decode('utf-8-sig').replace('\r\n', '\n')
    if '\n## 实际耗时\n' in source:
        title = source.splitlines()[0]
        require(title in (TITLE, LEGACY) and '\n## 摘要\n' in source, '原报告格式不完整')
        source = title + '\n\n## 摘要\n' + source.split('\n## 摘要\n', 1)[1]
        for old, key in (('修复建议', '修复内容'), ('拟检查或修改位置', '改动文件')):
            source = source.replace('\n- ' + old + '｜', '\n- ' + key + '｜')
        for key in ('修复内容', '改动文件', '修后验证'):
            source = source.replace('\n- ' + field_label(key, True) + '｜', '\n- ' + key + '｜')
        source = source.replace('\n无独立补验项。\n', '\n').replace('\n' + EMPTY + '\n', '\n')
    sections, meta, bugs, extras, checks = parse(source, history=True)
    # History needs the closing event. Repair consumers only receive actual defects.
    if not include_withdrawn:
        bugs = [b for b in bugs if b['状态'] != WITHDRAWN]
    return sections, meta, bugs, extras, checks


def repair_origin(path, ids):
    """Validate before creating any new records. Pin the selected titles to this source."""
    require(path is not None and path.is_file(), '只修复须用 --source 指定原 PrebuildRecord.md 或 PrebuildReport.md')
    raw = path.read_bytes()
    _, meta, bugs, _, _ = read_source(raw)
    eligible = {b['id']: b['title'] for b in bugs if b['状态'] not in CLOSED}
    missing = sorted(set(ids) - eligible.keys())
    require(not missing, '原记录中不存在或已验证修复的编号 ' + '、'.join(missing))
    return dict(game=meta['游戏'], build=meta['构建'], sha256=hashlib.sha256(raw).hexdigest(),
                titles={k: eligible[k] for k in ids})


def report_root(record):
    return next((p for p in record.resolve().parents if p.name == 'FB-Prebuild-Reports'), None)


def history_for(record, game, source=None, demo=False):
    """Fold the last explicit observation of each issue, even across builds and weeks."""
    root = report_root(record)
    if source:
        paths = [source]
    elif root:
        paths = sorted(root.rglob('PrebuildReport.md'))
        # Use a submitted Markdown copy if the original round was moved.
        paths += sorted((root / '提交').glob('*.md'))
        for candidate in root.rglob('PrebuildRecord.md'):
            if not candidate.with_name('PrebuildReport.md').exists():
                clock = candidate.with_name(CLOCK)
                if clock.is_file() and not clock.is_symlink():
                    if json.loads(clock.read_text(encoding='utf-8'))['events'][-1][0] == END:
                        paths.append(candidate)
    else:
        paths = []
    prior, seen = {}, set()
    for path in paths:
        if path.is_symlink() or path.parent.resolve() == record.parent.resolve():
            require(not source, '请指定其他轮次的原始 Markdown 文件，不能使用符号链接')
            continue
        if not source and (not path.resolve().is_relative_to(root) or '.rounds' in path.parts):
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        text = raw.decode('utf-8-sig').replace('\r\n', '\n')
        if not source:
            summary = text.partition('\n## 摘要\n')[2].partition('\n## ')[0]
            hints = dict(r for r in rows(summary) if len(r) == 2)
            if hints.get('游戏') != game:
                continue
        clock = path.with_name(CLOCK)
        if clock.exists() and (not root or path.parent != root / '提交'):
            require(not clock.is_symlink(), '历史计时文件不能是符号链接')
            if json.loads(clock.read_text(encoding='utf-8'))['events'][-1][0] != END:
                require(not source, '指定的历史轮次尚未完成')
                continue
        _, meta, bugs, _, _ = read_source(raw, include_withdrawn=True)
        require(meta['游戏'] == game, '历史来源与游戏不符')
        simulated = bool(re.search('模拟示例|模拟案例|非真实验收|样例数据', game + meta['首要原因']))
        if simulated != demo:
            require(not source, '模拟与正式记录不能混用')
            continue
        if meta['模式'] == '查 ZIP':
            require(not source, '查 ZIP 不能作为只读复验基线')
            continue
        stamps = re.findall(r'\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d', text.partition('\n## 摘要\n')[0])
        end = datetime.fromisoformat(stamps[1]).timestamp() if len(stamps) == 2 else None
        for bug in bugs:
            ident = bug['id']
            key = int(ident[4:])
            item = {k: v for k, v in bug.items() if k not in ('refs', *RECHECK)}
            item.update(day=meta['日期'], build=meta['构建'], end=end, digest=digest)
            old = prior.get(key)
            if old:
                require((old['id'], old['title']) == (ident, item['title']),
                        f'{ident} 历史编号或标题冲突，请核对后用 --source 指定可信完整基线')
                if old['day'] > item['day']:
                    continue
                if old['day'] == item['day']:
                    if None in (end, old['end']) or old['end'] == end:
                        require(old['状态'] == item['状态'] and old['现象与修前证据'] == item['现象与修前证据'],
                                f'{ident} 历史先后不明，请核对后用 --source 指定可信完整基线')
                    elif old['end'] > end:
                        continue
            prior[key] = item
    return {prior[k]['id']: prior[k] for k in sorted(prior)}


def provenance(b):
    return ' · '.join((b['day'], b['build'], b['id'], b['状态'], b['digest'][:12]))


def seed_history(history):
    blocks = []
    for ident, old in history.items():
        if old['状态'] in CLOSED:
            continue
        item = dict(old, 状态='自动判定', 新增回归='否', 修后验证='见本轮只读复验',
                    历史来源=provenance(old))
        # Preserve the original observation, never seed a diagnosis or test oracle.
        for k in ('原因与依据', '修复内容', '改动文件', '直接影响', '间接影响', '风险依据',
                  '未验证与限制', '负责人及下一步', *COMMON[2:], *RECHECK[1:]):
            item[k] = '待填写'
        blocks.append(f"### {ident} {old['title']}\n\n" +
                      '\n'.join(f'- {k}｜{item[k]}' for k in (*FIELDS, *COMMON, *RECHECK)))
    return '\n\n'.join(blocks)


def start_clock(record, mode, ids, origin=None, game=None, demo=False):
    path = record.with_name(CLOCK)
    require(mode in MODES and bool(ids) == (mode == '只修复'), '只修复模式必须且仅此模式可传 --bugs')
    require(all(re.fullmatch(r'BUG-\d{3,}', ident) for ident in ids) and len(set(ids)) == len(ids),
            '请按原报告填写唯一 BUG 编号')
    require(origin is None or mode in ('只修复', '只自检'), '--source 仅用于只修复或只自检')
    require(not (game or demo) or mode == '只自检', '--game 和 --demo 仅用于只自检')
    baseline = repair_origin(origin, ids) if mode == '只修复' else None
    require(not any(record.with_name(n).exists() for n in
                    (record.name, CLOCK, 'PrebuildReport.md', 'PrebuildReport.html', 'QARegression.md'))
            and not path.is_symlink(), '请使用新的轮次目录')
    template = Path(__file__).with_name('PrebuildReport.template.md')
    if not template.is_file():
        template = Path(__file__).resolve().parents[1] / 'templates/prebuild' / template.name
    contents = template.read_text(encoding='utf-8').replace('| 模式 | 只自检 |', f'| 模式 | {mode} |')
    contents = contents.replace('| 日期 | 待填写 |', f'| 日期 | {datetime.now().date().isoformat()} |')
    if baseline:
        game = baseline['game'].replace('|', r'\|')
        contents = contents.replace('| 游戏 | 待填写 |', f'| 游戏 | {game} |')
    timer = {'mode': mode, 'approved': ids, 'origin': baseline,
             'run_id': uuid4().hex, 'events': [['自检', now_ms()]]}
    if mode == '只自检':
        root = report_root(record)
        if origin and not game:
            game = read_source(origin.read_bytes())[1]['游戏']
        if not game and root:
            parts = record.resolve().relative_to(root).parts
            if len(parts) == 4:
                game = parts[0]
            else:
                require(not any(root.rglob('PrebuildReport.md')) and not any((root / '提交').glob('*.md'))
                        and not any(root.rglob(CLOCK)), '请用 --game 指定正式游戏名，以便核对历史轮次')
        if game:
            require(filled(game) and game.strip() == game and not re.search(r'[\r\n]', game), '请核实游戏名')
            history = history_for(record, game, origin, demo)
            timer.update(history=history, history_game=game, demo=demo)
            contents = contents.replace('| 游戏 | 待填写 |', '| 游戏 | ' + game.replace('|', r'\|') + ' |')
            seeded = seed_history(history)
            if seeded:
                contents = contents.replace('## ' + BUGS, '## ' + BUGS + '\n\n' + seeded, 1)
            highest = max((int(k[4:]) for k in history), default=0)
            print(f'历史未关闭 {sum(b["状态"] not in CLOSED for b in history.values())} 项，新增从 BUG-{highest+1:03d} 开始')
            for k, b in history.items():
                print(k, b['title'], b['状态'], b['build'], b['day'])
    record.parent.mkdir(parents=True, exist_ok=True)
    with record.open('x', encoding='utf-8') as stream:
        stream.write(contents)
    save_clock(path, timer)


def totals(timer):
    mode, events = timer['mode'], timer['events']
    require(mode in MODES and events and events[0][0] == '自检', '计时起点错误')
    if mode == '只修复':
        origin = timer.get('origin')
        require(origin and origin['titles'] and set(origin['titles']) == set(timer['approved']),
                '指定修复缺少原记录或授权编号不符，请用 --source 另起一轮')
    spans = Counter()
    for i, (phase, stamp) in enumerate(events):
        require(phase in (*PHASES, PAUSE, END) and type(stamp) is int and stamp >= 0, '阶段或时刻错误')
        require(mode not in READ_ONLY or phase not in ('修复', '复验'), '只读模式不能进入修复或复验')
        if i:
            previous, start = events[i-1]
            require(previous != END and stamp >= start, '本轮已结束或时钟倒退，不能续计')
            spans[previous] += stamp - start
            if phase == END:
                require(previous == '生成报告', '请在整理报告前切换到生成报告阶段')
    return {'stages_ms': {p: spans.get(p) for p in PHASES},
            'active_ms': sum(spans[p] for p in PHASES), 'paused_ms': spans[PAUSE],
            'elapsed_ms': events[-1][1] - events[0][1]}


def advance(timer, phase):
    require(timer['events'][-1][0] != END, '计时已封存，请另起一轮')
    updated = dict(timer, events=timer['events'] + [[phase, now_ms()]])
    values = totals(updated)
    if phase == END:
        updated.update(values)
    return updated


def duration(ms):
    if ms is None:
        return '未执行'
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}.{millis:03}'


def timestamp(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone().isoformat(timespec='milliseconds')


def validate_history(timer, meta, bugs):
    prior = (timer or {}).get('history', {})
    if timer and 'history_game' in timer:
        require(timer['history_game'] == meta['游戏'], '游戏名与复验来源不符')
        simulated = bool(re.search('模拟示例|模拟案例|非真实验收|样例数据', meta['游戏'] + meta['首要原因']))
        require(simulated == timer['demo'], '请隔离正式记录和模拟示例，示例启动时加 --demo')
    pending = {k for k, b in prior.items() if b['状态'] not in CLOSED}
    require(pending <= {b['id'] for b in bugs}, '遗漏历史未关闭编号，请逐项复验或说明受阻依据')
    highest = max((int(k[4:]) for k in prior), default=0)
    fresh = []
    for b in bugs:
        ident = b['id']
        old = prior.get(ident)
        if old:
            require(b['title'] == old['title'], f'{ident} 历史标题不符')
            if ident in pending:
                require(b.get('历史来源') == provenance(old) and
                        b['现象与修前证据'] == old['现象与修前证据'], f'{ident} 历史来源或修前证据不符')
                continue
            require(b['状态'] == OPEN, f'{ident} 已关闭，仅复发时可重开')
        else:
            fresh.append(int(ident[4:]))
        require('历史来源' not in b, f'{ident} 无已绑定的历史未关闭问题')
    if prior:
        require(meta['日期'] >= max(b['day'] for b in prior.values()), '本轮日期早于历史来源，请核对日期')
        require(sorted(fresh) == list(range(highest+1, highest+1+len(fresh))),
                f'新问题须从 BUG-{highest+1:03d} 接续编号')


def timing_report(timer, meta, bugs):
    """Produce the same accounting for all report formats, including untimed records."""
    mode = meta['模式']
    scope = '只读检查，未授权修改' if mode in READ_ONLY else '明确授权的低风险修复'
    if mode == '只自检':
        validate_history(timer, meta, bugs)
        count = sum('历史来源' in b for b in bugs)
        if count:
            scope += f' · 历史只读复验 {count} 项，用时计入自检'
    if timer is None:
        require(mode != '只修复', '缺少本轮授权编号记录')
        values = ['未执行' if mode in READ_ONLY and p in ('修复', '复验') else '未计时' for p in PHASES]
        total = '未计时'
        note = '缺少阶段计时记录，不能用于耗时统计。'
    else:
        require(mode == timer['mode'], '自检模式与起始记录不符')
        data = totals(timer)
        require(timer['events'][-1][0] == END, '计时未结束')
        approved = set(timer['approved'])
        if mode == '只修复':
            origin = timer['origin']
            require(origin['game'] == meta['游戏'], '游戏与原记录不符')
            require(approved and approved <= {b['id'] for b in bugs}, '报告缺少授权编号')
            require(all(b['title'] == origin['titles'][b['id']] for b in bugs if b['id'] in approved),
                    '指定问题的标题与原记录不符，保留原编号和标题')
            require(all(b['状态'] == OPEN or b['id'] in approved for b in bugs), '存在授权范围以外的修复')
            scope = '仅授权 ' + '、'.join(sorted(approved)) + '　原构建 ' + origin['build'] + '　仅限局部复验'
        stages = data['stages_ms']
        if mode not in READ_ONLY and any(b['状态'] != OPEN for b in bugs):
            require(stages['修复'] is not None, '记录了改动但缺修复计时')
        if mode not in READ_ONLY and any(b['状态'] == FIXED for b in bugs):
            require(stages['复验'] is not None, '记录了验证修复但缺复验计时')
        values = [duration(stages[p]) for p in PHASES]
        total = duration(data['active_ms'])
        start, end = timer['events'][0][1], timer['events'][-1][1]
        note = (f"{timestamp(start)} 至 {timestamp(end)}　总历时 {duration(data['elapsed_ms'])}　"
                f"暂停 {duration(data['paused_ms'])}。执行合计不含暂停。生成报告含整理记录和首次写出，"
                "不含计时回填及其后操作。")
    pairs = list(zip((*PHASES, '执行合计'), [*values, total]))
    md = '\n'.join(['## 实际耗时', '', scope, '', '| ' + ' | '.join(k for k, _ in pairs) + ' |',
                    '|---|---|---|---|---|', '| ' + ' | '.join(v for _, v in pairs) + ' |', '', note])
    html = ('<div class="timing"><strong>实际耗时</strong>　' + esc(scope) + '<div>' +
            ''.join(f'<span>{k}<b>{v}</b></span>' for k, v in pairs) +
            '</div><small>' + esc(note) + '</small></div>')
    if timer and timer.get('run_id'):
        require(re.fullmatch('[0-9a-f]{32}', timer['run_id']), '轮次标识无效')
        marker = f"<!-- FB-Prebuild-Run {timer['run_id']} -->"
        md += '\n' + marker
        html += marker
    return md, html


cells = name_audit.cells


def rows(body):
    return [cells(s) for s in body.splitlines()
            if s.startswith('|') and s.endswith('|') and not re.match(r'^\|\s*:?-', s)]


def filled(value):
    return value.strip() not in ('', '-', '未知', '待填写', '待核对', '未验证', '待补', '待核验')


def valid_fix_evidence(value):
    """Accept a labelled result or legacy prose. A failure scenario can be a passing test."""
    label, sep, note = value.partition('｜')
    if sep and label.strip() in ('通过', '失败', '受阻', '未通过', '未验证'):
        if label.strip() != '通过':
            return False
        value = note.strip()
    value = value.rstrip('。.!！ \t')
    if not filled(value) or value in ('无', '无异常', '通过', '未', '待', '失败', '受阻'):
        return False
    if re.match(r'无(?:验证|复测|复验|证据)|未(?:执行|实跑|完成验证|验证|复测|复验|测试)|'
                r'待(?:验证|复测|复验|测试|核验|复核)|无法(?:验证|复测|复验)', value):
        return False
    # Match an explicit negative verdict, not a scenario such as 验证失败后重试.
    return not re.search(
        r'(?:仍然?|依然)(?:重复扣费|重复扣款|有问题)|'
        r'(?:未通过|不通过|未修复|(?:仍然?|依然)(?:失败|复现)|'
        r'(?:^|原触发|验证|复验|复测|测试|回归)(?:失败|受阻|未执行))'
        r'(?=$|[，。；：、,:;\s]|验证|复测|复验|测试)', value)


def check_template_fields(sections, entries):
    """Check template slots only. External follow-up prose may mention 待核对."""
    placeholders = ('待填写', '待核对')
    for name, body in sections.items():
        if name == '每周复盘记录':
            continue
        for row in rows(body):
            require(not any(cell in placeholders for cell in row), f'{name} 仍有模板占位')
    for entry in entries:
        require(entry['title'].strip() not in placeholders, f"{entry['id']} 标题仍有模板占位")
    # The D02 name and source are the only free-standing placeholder in the template.
    require(not re.search(r'^正式游戏名与同构建依据待填写(?:。|$)', sections['高频专项必检'], re.M),
            'D02 正式游戏名与同构建依据仍有模板占位')


def has_patch_detail(value):
    # Reject explicit absence, not a scenario or file name such as 无填充 or 无障碍.ts.
    value = value.strip().rstrip('。.!！')
    return filled(value) and not re.match(
        r'^(?:无(?:改动|修改|修复|变更|补丁|文件)?|未(?:修改|改动|改|修复|修|变更)|没有(?:修改|改动|修复|变更))'
        r'(?=$|[，。；：、,:;｜\s（(]|任何|相关|代码|文件|工程|源码|内容|记录|本项)', value)


def records(body, prefix, read_only=False):
    result = []
    require(not body or body.startswith('### '), f'{prefix} 请按模板逐项追加，无记录时留空')
    for block in re.split(r'^### ', body, flags=re.M):
        if not block.strip():
            continue
        lines = block.strip().splitlines()
        match = re.fullmatch(r'(' + prefix + r'-\d{3,}) (.+)', lines[0])
        require(match, f'{prefix} 标题格式错误，请使用 ### {prefix}-001 标题')
        ident, title = match.groups()
        data = {}
        for line in lines[1:]:
            if not line.strip():
                continue
            key, sep, value = line.removeprefix('- ').partition('｜')
            require(line.startswith('- ') and sep and key not in data and filled(value),
                    f'{ident} 字段重复、空缺或格式错误，请核查 {key}')
            data[key] = value.strip()
        keys = set(COMMON + (FIELDS if prefix == 'BUG' else ['补验原因']))
        if prefix == 'BUG' and read_only and '历史来源' not in data:
            data.setdefault('修复内容', '未修改，见预期结果')
            data.setdefault('改动文件', '未修改，见现象与修前证据')
        if prefix == 'BUG' and '历史来源' in data:
            keys.update(RECHECK)
            state = outcome(data)
            require(data.get('状态') in ('自动判定', state), f'{ident} 状态与只读复验依据不符，应为{state}')
            data['状态'] = state
        require(set(data) == keys, f'{ident} 缺失或多余字段 {sorted(keys ^ set(data))}')
        refs = set(re.split(r'[、,，\s]+', data['关联项']))
        require(refs <= IDS, f'{ident} 检查编号错误 {refs - IDS}')
        require(data['QA优先级'] in ('高', '中', '低'), f'{ident} QA 优先级错误')
        if prefix == 'BUG':
            require(data['状态'] in (FIXED, CHANGED, OPEN, BLOCKED, WITHDRAWN) and data['等级'] in LEVELS
                    and data['新增回归'] in ('是', '否') and data['回归风险'] in ('高', '中', '低'),
                    f'{ident} 等级、状态、新增回归或风险错误')
            if data['状态'] in (FIXED, CHANGED):
                require(all(has_patch_detail(data[k]) for k in ('改动文件', '修复内容')), f'{ident} 缺补丁信息')
            if data['状态'] == FIXED:
                require(valid_fix_evidence(data['修后验证']),
                        f'{ident} 修后验证缺少依据或与已修复状态冲突')
        result.append(dict(data, id=ident, title=title, refs=refs))
    require(len({int(x['id'].split('-')[1]) for x in result}) == len(result), f'{prefix} 编号重复')
    return result


def check_findings(bugs, extras, mode):
    for item in bugs + extras:
        ident = item['id']
        for field in ('预期结果', '正常与相邻回归'):
            check_target(ident, field, item[field])
        if '状态' not in item or '历史来源' in item:
            continue
        parts = [v.strip() for v in item['现象与修前证据'].split('｜')]
        require(len(parts) == 6 and parts[0] in ('实测', '静态') and all(map(concrete, parts[1:])),
                f'{ident} 确认缺陷须填实测或静态｜适用依据｜触发条件｜实际异常｜证据位置｜排除正常设计的依据。'
                '缺证时在原检查项列待核验或外部待验，不登记新 BUG')
        kind, _, trigger, actual, _, _ = parts
        check_observation(ident, actual, item['预期结果'])
        require(mode != '查 ZIP' or kind == '静态', f'{ident} 查 ZIP 只支持静态直接违规')
        require(not (kind == '静态' and trigger.startswith(('不可达', '未确认可达', '仅静态命中', '未使用'))),
                f'{ident} 缺静态直接违规或可达依据，请列待核验')
        if mode in READ_ONLY:
            for field in ('修复内容', '改动文件', '负责人及下一步'):
                check_target(ident, field_label(field, True), item[field])


MOBILE = '### 移动端与跨页面回归'
# The device is the minimum evidence needed for a pass, never inferred from source.
SCENARIOS = {
    'Android 冷启动与首次手势音乐': ('D12', 'Android真机'),
    'Android 音乐循环与转场连续性': ('D12', 'Android真机'),
    'iOS 长按加速、前进等控件': ('D16', 'iOS真机'),
    'iOS 下拉系统工具栏返回': ('D03', 'iOS真机'),
    'iOS 切后台返回': ('D03', 'iOS真机'),
    'iOS 通关弹窗后白屏': ('D04', 'iOS真机'),
    'iOS 指定关卡与高负载场景': ('D27', 'iOS真机'),
    'Android 指定关卡与高负载场景': ('D27', 'Android真机'),
    'Android 四向平移与双指缩放': ('D27', 'Android真机'),
    '多语言缺译与切换刷新': ('D17', None),
    '钻石图标跨页面一致性': ('D20', None),
    '提示图标跨页面一致性': ('D07', None),
    '商店广告领提示限次': ('D10', None),
    '商店广告领钻石限次': ('D10', None),
    '统计项与可用功能对应': ('D22', None),
}


def scenario_index(body):
    """Resolve only evidence declared in this build. No external files or URLs are opened."""
    index = {}
    for line in body.splitlines():
        if not line.startswith('实测索引｜'):
            continue
        parts = [v.strip() for v in line.split('｜')[1:]]
        require(len(parts) == 5 and all(map(concrete, parts)) and parts[1] in SCENARIOS,
                '请按实测索引｜编号｜场景｜环境｜同构建来源｜实测结果登记')
        key, scene, env, _, observed = parts
        require((key, scene) not in index and not observed.startswith('证据索引'),
                f'{scene} 实测索引重复或缺原始结果')
        index[key, scene] = (env, observed)
    return index


def check_scenario_pass(scene, device, result, index=None):
    """Check observation labels and explicit contradictions, not patch descriptions."""
    label, _, note = result.partition('｜')
    env = re.sub(r'\s+', '', label)
    # Only the primary device observation can prove or contradict the verdict.
    note = note.partition('｜对照=')[0].strip()
    if note.startswith('证据索引'):
        key = note[len('证据索引'):].strip()
        entry = (index or {}).get((key, scene))
        require(entry and entry[0] == env, f'{scene} 证据索引未登记或环境不符，请核对同构建来源和结果')
        note = entry[1]
    text = re.sub(r'\s+', '', note).rstrip('。.!！')
    allowed = (device,) if device else ('本地实测', 'iOS真机', 'Android真机')
    missing = f'{scene} 缺{device or "实测环境"}及实测证据'
    require(env in allowed and name_audit.evidence(text) and concrete(text)
            and '证据索引' not in text and not text.startswith(('仅桌面模拟', '只桌面模拟', '无法判断', '未能确认'))
            and text not in ('无异常', '正常', '已通过', '待复核', '未实测', '未执行', '未测试',
                             '未实跑', '待验证', '无证据', '无实测证据', '未执行测试', '未完成验证'),
            missing)

    if env.endswith('真机'):
        # Legacy free text may describe a comparison in its own clause.
        primary = '，'.join(part for part in re.split(r'[，,。；;]', text)
                           if not part.startswith(('仅桌面模拟时', '只桌面模拟时')))
        # A simulation may be a comparator. Reject claims that it was the only evidence.
        no_device = re.search(
            r'(?:仅|只)(?:有|做了?|使用|用|在|通过)?(?:桌面|电脑|浏览器|本地模拟|模拟|静态|源码|代码|WebKit)'
            r'|(?:未取得|未获取|未使用|未上|未做|未进行|未执行|没有|缺少|暂无|缺|无|待补)(?:对应|指定端|该端|Android|iOS)*真机'
            r'|真机(?:实测|测试|验证)?(?:未测|未实测|未执行|未验证|未测试|待验|待测|待补|不可用)'
            r'|^(?:测试用)?(?:模拟器|桌面模拟|浏览器模拟|模拟数据|模拟证据|静态检查)$',
            primary, re.I)
        require(not no_device, missing + '，仅有模拟或缺真机时请按范围列待验')

    # A skipped extra tap or a failed ad request can be part of a successful test.
    # Match a verdict or a missing test, not an arbitrary verb at the start of a note.
    conflict = re.search(
        r'(?:^|[，,。；;：:｜])(?:本次|本轮|结果|结论|实测|测试|复验|验证|回归)?'
        r'(?:失败|受阻|未通过|不通过|未执行|未验证|未实测|未测试|待核验|外部待验|待修复|无法复验)'
        r'(?=$|[，,。；;：:｜])'
        r'|(?<![未不无])(?:已|仍|仍然|再次|稳定|可以|可)复现'
        r'|(?:仍然?|依然|实际)(?:白屏|卡死|卡住|断音|无法操作|无法点击|无响应|有异常|有问题|失败|重复扣费|重复扣款)'
        r'|(?:^|[，,。；;：:｜])(?:故障依旧|无法操作|无法点击|无响应)(?=$|[，,。；;：:｜])'
        r'|(?:^|[，,。；;｜])(?:音乐开启[，,]?)?首次(?:有效)?手势后(?:仍然?)?无声(?=$|[，,。；;｜])'
        r'|(?:未通过|不通过|未修复|验证失败|测试失败|实测失败)(?=$|[，,。；;：:｜])',
        text)
    require(not conflict, f'{scene} 实测记录与通过判定冲突，请核实结果及证据')


def check_handoff(label, key, note, tasks):
    """A route names an existing task, or the external party and its next action."""
    route = note.rpartition('交接=')[2].strip()
    if route in tasks:
        require(key in tasks[route]['refs'], f'{label} 交接编号 {route} 未关联 {key}')
        return
    owner, _, action = route.partition('｜')
    require(owner in ('研发', '运营', '平台', '后台', '审批') and concrete(action),
            f'{label} 外部待验须关联有效 QA/BUG 编号，或注明外部负责人及补验动作。'
            '请补交接=QA-001、交接=BUG-001 或交接=运营｜具体动作')


def check_scenarios(body, checks, mode, *, history=False):
    if history and MOBILE not in body:
        return  # Historical reports retain their original scope.
    require(body.count(MOBILE) == 1, '须保留移动端与跨页面回归表')
    records = rows(body.split(MOBILE)[1])
    index = scenario_index(body) if not history else {}
    require(records and records[0] == ['场景', '归属', '本地依据或缺口', '实测环境与结果或补验', '判定'],
            '请保留移动端与跨页面回归表头')
    seen = set()
    for row in records[1:]:
        require(len(row) == 5 and row[0] in SCENARIOS and row[0] not in seen,
                f'{row[0]} 场景重复、未知或列数错误')
        scene, parent, local, result, status = row
        seen.add(scene)
        key, device = SCENARIOS[scene]
        require(parent == key and status in LOCAL, f'{scene} 请核对归属和判定')
        require(name_audit.evidence(local), f'{scene} 缺本地依据、不适用理由或具体缺口')
        if status == '不适用':
            continue
        require(checks[key] != '不适用', f'{scene} 已适用，{key} 不得记不适用')
        require(name_audit.evidence(result), f'{scene} 缺结果或补验安排')
        if status == '通过':
            require(mode != '查 ZIP', f'{scene} 静态查包不能证明实际运行通过')
            if not history:
                check_scenario_pass(scene, device, result, index)
        elif status == OPEN:
            require(checks[key] == OPEN, f'{scene} 须在 {key} 标待修复并关联 BUG')
        elif status == '待核验':
            require(checks[key] in ('待核验', OPEN), f'{scene} 本地未验，{key} 不能放行')
        else:
            require(checks[key] in ('外部待验', '待核验', OPEN), f'{scene} 尚缺外部证据，{key} 不得记通过')
    require(seen == SCENARIOS.keys(), '回归场景遗漏 ' + '、'.join(sorted(SCENARIOS.keys() - seen)))


def check_handoffs(sections, bugs, extras):
    tasks = {b['id']: b for b in bugs + extras if b.get('状态') != WITHDRAWN}
    routed = set()
    for scene, key, _, note, status in rows(sections['工程检查与回归'].split(MOBILE)[1])[1:]:
        if status == '外部待验':
            check_handoff(scene, key, note, tasks)
            routed.add(key)
    for name in MATRIX:
        for row in rows(sections[name].split('### ')[0])[1:]:
            key, note, status = row[0], row[-2], row[-1]
            if status != '外部待验':
                continue
            if name == '高频专项必检':
                note = row[4]
            if key in routed and '交接=' not in note:
                continue  # Aggregated D status, already routed per scene.
            check_handoff(key, key, note, tasks)


def parse(source, *, history=False):
    parts = re.split(r'^## (.+)$', source, flags=re.M)
    require(parts[0].strip() in (TITLE, LEGACY), '请使用 V1.7 模板')
    sections = dict(zip(parts[1::2], (p.strip() for p in parts[2::2])))
    expected = [SUMMARY, BUGS, EXTRA, '高频专项必检', '项目与改动', '内部与历史必检',
                '工程检查与回归', '发布核验', '每周复盘记录']
    legacy = history and name_audit.SECTION not in sections
    if not legacy:
        expected.insert(4, name_audit.SECTION)
    require(list(sections) == expected and len(parts) == 2 * len(expected) + 1, '保留模板全部二级标题及原顺序')
    pairs = rows(sections[SUMMARY])[1:]
    require(all(len(r) == 2 and filled(r[1]) for r in pairs), '请补齐摘要，有缺口时写明具体原因')
    meta = dict(pairs)
    require(len(meta) == len(pairs) == 14 and
            {'游戏', '构建', '日期', '模式', '首包结论', '首要原因', 'ZIP SHA-256'} <= meta.keys(),
            '摘要字段缺失或重复')
    meta['日期'] = report_day(meta['日期'])
    sections[SUMMARY] = re.sub(r'(?m)^\|\s*日期\s*\|[^\n]*$', f"| 日期 | {meta['日期']} |", sections[SUMMARY])
    if legacy:
        require('### D02 名称记录' in sections['高频专项必检'], '缺 D02 名称记录')
        names = rows(sections['高频专项必检'].split('### D02 名称记录')[1])[1:]
        require(len(names) >= 9 and all(len(r) == 5 and filled(r[-1]) for r in names),
                '请保留 D02 各位置，并说明证据或缺口')
    features = rows(sections['项目与改动'])[1:]
    require(features and all(len(r) == 5 and filled(r[0]) for r in features), '缺项目与改动范围')
    gate = meta['首包结论']
    require(gate in (HOLD, WAIT, READY) and meta['模式'] in MODES, '模式或结论错误')
    bugs = records(sections[BUGS], 'BUG', meta['模式'] in READ_ONLY)
    extras = records(sections[EXTRA], 'QA')
    for b in bugs:
        if '历史来源' in b or b['状态'] in (BLOCKED, WITHDRAWN):
            require(parts[0].strip() == TITLE and meta['模式'] == '只自检' and '历史来源' in b,
                    '只读复验字段仅供 V1.7 只自检使用')
    if meta['模式'] in READ_ONLY:
        require(all((b['状态'] == OPEN or '历史来源' in b) and b['新增回归'] == '否' for b in bugs),
                '只读检查的新问题只能记待修复，不得登记新增回归')
    if not history:
        check_findings(bugs, extras, meta['模式'])
    checks = {}
    for name, (prefix, n, evidence) in MATRIX.items():
        for row in rows(sections[name].split('### ')[0])[1:]:
            key = row[0]
            require(len(row) == n and key in IDS and key not in checks and
                    key[0] in prefix, f'{key} 编号、列数或所属表错误')
            status = row[-1]
            require(status in LOCAL, f'{key} 本地判定错误')
            require(all(filled(row[i]) for i in evidence), f'{key} 缺依据，受阻须写明原因与补验方式')
            checks[key] = status
    require(set(checks) == IDS, f'缺少编号 {sorted(IDS - set(checks))}')
    if not legacy:
        sheet, failures, counts = name_audit.audit(name_audit.read_table(sections[name_audit.SECTION]), meta['游戏'])
        sections[name_audit.SECTION] = sheet
        for key in failures:
            require(checks[key] == OPEN and gate == HOLD, f'名称专项 {key} 不通过，须标待修复、关联 BUG 并暂缓交测')
        for key in ('F17', 'F18'):
            if counts[name_audit.PENDING]:
                require(checks[key] in (OPEN, '待核验') and gate != READY, f'名称专项还有本地缺口，{key} 不可放行')
            elif counts[name_audit.EXTERNAL]:
                require(checks[key] in (OPEN, '外部待验', '待核验'), f'名称专项还有平台缺口，{key} 不可记通过')
            else:
                require(checks[key] != '不适用', f'{key} 必须核对正式名')
    check_scenarios(sections['工程检查与回归'], checks, meta['模式'], history=history)
    if not history:
        check_handoffs(sections, bugs, extras)
    must_fix = {key for key, state in checks.items() if state == OPEN}
    pending = [b for b in bugs if b['状态'] == OPEN]
    require(must_fix <= set().union(*(b['refs'] for b in pending)), '待修复检查项缺关联的待修复 BUG')
    require(all(b['refs'] & must_fix for b in pending), '请在相关表中标明待修复项')
    require(not pending or gate == HOLD, '存在待修复问题，须暂缓交测')
    for b in bugs:
        if b['状态'] in (BLOCKED, CHANGED) and '历史来源' in b:
            require(any(checks[k] in ('待核验', '外部待验', OPEN) for k in b['refs']),
                    f"{b['id']} 缺复验证据，请在关联检查项标记缺口")
    if gate == READY:
        require(meta['模式'] != '只修复', '指定修复属于局部复验，不能放行整包。请记待研发核验或暂缓交测')
        require(not legacy or all(filled(r[2]) and filled(r[3]) or '外部待验' in r[-1] for r in names),
                '名称记录须分列 F17 和 F18 的结果，无法本地核对的在证据列说明外部待验')
        require(meta['模式'] != '查 ZIP' and all(b['状态'] in CLOSED for b in bugs)
                and '待核验' not in checks.values(), '仅查 ZIP、已改未验证、无法复验或缺本地验证，不能交测')
        require(re.fullmatch(r'[a-fA-F0-9]{64}', meta['ZIP SHA-256']), '缺最终 ZIP SHA-256')
        check_template_fields(sections, bugs + extras)
    bugs.sort(key=lambda b: (b['状态'] in CLOSED, b['等级'], b['id']))
    return sections, meta, bugs, extras, checks


def qa_groups(bugs, extras):
    groups = {k: [] for k in TASKS}
    for b in bugs + extras:
        kind = TASKS[1] if '状态' not in b else TASKS[0] if b['状态'] == FIXED else TASKS[2]
        keys = ['关联项']
        if '状态' in b:
            keys += ['等级', '状态', '模块', '直接影响', '间接影响', '回归风险', '风险依据',
                     '修后验证', '未验证与限制', '负责人及下一步']
            if '历史来源' in b:
                keys.extend(RECHECK)
        else:
            keys.append('补验原因')
        keys += COMMON[2:]
        groups[kind].append((b, keys))
    for group in groups.values():
        group.sort(key=lambda x: ('高中低'.index(x[0]['QA优先级']), x[0].get('等级', ''), x[0]['id']))
    return groups


def qa_markdown(meta, groups):
    lines = ['# QA 重点回归清单 · V1.7', NOTICE,
             ' · '.join(meta[k] for k in ('游戏', '构建', '日期', '模式', '首包结论')),
             'ZIP SHA-256　' + meta['ZIP SHA-256'], meta['首要原因'],
             '仅核对同一构建。先处理高优先级，记录实测结果和证据。待研发先处理项在修复并复验后再安排。']
    if any(groups.values()):
        index = ['| 顺序 | 优先级 | 编号 | 复核场景 | 安排 |', '|---|---|---|---|---|']
        tasks = [(name, item) for name, group in groups.items() for item, _ in group]
        tasks.sort(key=lambda t: (t[0] == TASKS[2], '高中低'.index(t[1]['QA优先级'])))
        for order, (name, item) in enumerate(tasks, 1):
            title = item['title'].replace('|', r'\|')
            index.append(f"| {order} | {item['QA优先级']} | {item['id']} | {title} | {name} |")
        lines.append('\n'.join(index))
    else:
        lines.append('本次未登记重点回归或独立补验场景，仍需按原范围独立测试。')
    for name, group in groups.items():
        lines.append(f'## {name}（{len(group)}）')
        for b, keys in group:
            lines.append(f"### {b['QA优先级']} · {b['id']} {b['title']}")
            lines.append('\n'.join(f"- **{k}**　{b[k]}" for k in keys))
    return '\n\n'.join(lines) + '\n'


def table_html(body):
    """Render only template tables and plain paragraphs. Record content is never executable."""
    output = []
    table = False
    for line in body.splitlines() + ['']:
        if line.startswith('|') and line.endswith('|'):
            if re.match(r'^\|\s*:?-', line):
                continue
            tag = 'td' if table else 'th'
            if not table:
                output.append('<div class="scroll"><table>')
            output.append('<tr>' + ''.join(f'<{tag}>{esc(v)}</{tag}>' for v in cells(line)) + '</tr>')
            table = True
        else:
            if table:
                output.append('</table></div>')
                table = False
            if line.strip():
                tag = 'h3' if line.startswith('### ') else 'p'
                output.append(f'<{tag}>{esc(line.removeprefix("### "))}</{tag}>')
    return ''.join(output)


def field_label(key, read_only):
    if read_only:
        return {'修复内容': '验收目标', '改动文件': '排查线索', '修后验证': '复验安排'}.get(key, key)
    return key


def card(item, keys=None, read_only=False):
    qa = keys is not None
    b = {k: esc(v) for k, v in item.items() if k != 'refs'}
    risk = b['QA优先级'] if qa else b['回归风险']
    badge = ('优先级 ' + risk) if qa else b['等级'] + ' · ' + b['状态']
    if not qa:
        keys = ['模块', '关联项', '回归风险', '风险依据', '直接影响', '间接影响', '现象与修前证据',
                '原因与依据', '修复内容', '改动文件', '修后验证', '未验证与限制', '新增回归', '负责人及下一步']
        if read_only:
            keys.extend(COMMON[2:])
        if '历史来源' in b:
            keys = ['历史来源', *RECHECK[1:], *keys]
    details = ''.join(f'<div><dt>{field_label(k, read_only and "历史来源" not in b)}</dt><dd>{b[k]}</dd></div>' for k in keys)
    anchor = ('qa-' if qa else '') + b['id']
    link = ''
    if '状态' in b and b['状态'] != WITHDRAWN:
        target, text = (b['id'], '查看修复') if qa else ('qa-' + b['id'], '查看回归')
        link = f'<a href="#{target}">{text} ↗</a>'
    state = b.get('状态', '')
    return f'''<details class="card" id="{anchor}" data-state="{state}" data-risk="{risk}" open>
<summary><span class="number">{b['id']}</span> {b['title']} <span class="badge">{badge}</span></summary>
<dl>{details}</dl>{link}</details>'''


def verify_zip(meta, bundle, sheet=None):
    expected = meta['ZIP SHA-256'].lower()
    if bundle is None:
        require(meta['首包结论'] != READY and expected == '未取得',
                '记录了 ZIP 摘要或申请交测，须用 --zip 指定实际游戏 ZIP。无包时填未取得并暂缓或待核验')
        if sheet:
            require(all(r[4] in (name_audit.PENDING, name_audit.NA)
                        for r in name_audit.read_table(sheet)[1:] if r[0] == name_audit.PACKED),
                    '未取得 ZIP，封包后名称只能标待核验或有据不适用')
        return '未提供候选 ZIP，未核对实际文件。'
    require(bundle.is_file() and bundle.suffix.lower() == '.zip', '请提供实际存在的游戏 ZIP')
    result = inspect_bundle(bundle, game_name=meta.get('游戏'))
    require(result['sha256'] and result['sha256'] == expected,
            '实际 ZIP 的 SHA-256 与记录不符，请重新核实构建和实测证据')
    require(not result['errors'] or meta['首包结论'] == HOLD,
            '实际 ZIP 校验失败，须暂缓交测。请查看 check_game_zip.py 输出')
    if sheet:
        records = name_audit.read_table(sheet)[1:]
        for slot, actual in [('上传 ZIP 文件名', bundle.name), *[('包内 HTML 标题', t) for t in result['titles']]]:
            entries = [r for r in records if r[1] == slot]
            index = 2 if slot == '上传 ZIP 文件名' else 4
            expected_text = actual if index == 2 else (f'「{actual}」' if actual.strip() else name_audit.BLANK)
            require(any(r[index] == expected_text or (r[4] == '待核验' and meta['首包结论'] != READY)
                        for r in entries),
                    f'名称专项 {slot} 请记录实际值「{actual}」')
    audio = result['audio']
    note = audio['summary'] + ''.join(item + '。' for item in audio['review'])
    if result['errors']:
        note += 'ZIP 未通过校验，音频清单可能不完整。'
    note += '静态结果不能替代 iOS 真机静音听测及广告、暂停、前后台交错验证。'
    return (f"已核对实际 ZIP　{bundle.name}　{result['bytes']} 字节　SHA-256 一致　{result['status']}"
            + '\n\n' + note)


def build(source, timer=None, bundle=None):
    parsed = parse(source)
    return render(parsed, timer, verify_zip(parsed[1], bundle, parsed[0][name_audit.SECTION]))


def render(parsed, timer, receipt):
    sections, meta, bugs, extras, checks = parsed
    confirmed = [b for b in bugs if b['状态'] != WITHDRAWN]
    groups = qa_groups(confirmed, extras)
    read_only = meta['模式'] in READ_ONLY
    timing, clock_html = timing_report(timer, meta, bugs)
    timing += '\n\n' + receipt
    clock_html += '<p class="note">' + esc(receipt) + '</p>'
    qa = qa_markdown(meta, groups) + '\n' + timing + '\n'
    names = sections[name_audit.SECTION]
    qa += '\n## ' + name_audit.SECTION + '\n\n' + names + '\n'
    engineering, _, scenarios = sections['工程检查与回归'].partition(MOBILE)
    qa += '\n## 移动端与跨页面回归\n\n' + scenarios.strip() + '\n'
    counts = Counter(b['状态'] for b in bugs)
    severity = '　'.join(f"{k} {sum(b['等级']==k for b in confirmed)}" for k in LEVELS)
    unclosed = '、'.join(b['id'] for b in bugs if b['状态'] not in CLOSED) or '无'
    new = sum(b['新增回归'] == '是' for b in bugs)
    risk = sum(b['回归风险'] == '高' for b in confirmed)
    overview = [('确认缺陷', len(confirmed)), (FIXED, counts[FIXED]), (CHANGED, counts[CHANGED]),
                (OPEN, counts[OPEN]), (BLOCKED, counts[BLOCKED]), ('独立补验', len(extras))]
    if counts[WITHDRAWN]:
        overview.append((WITHDRAWN, counts[WITHDRAWN]))
    stats = '　'.join(f'{k} {v}' for k, v in overview)
    distribution = '　'.join(f'{k} {v}' for k, v in Counter(checks.values()).items())
    note = f'{severity}　高风险 {risk}　新增回归 {new}　未关闭编号 {unclosed}'
    if read_only:
        note += '　依据现行规则核对可观察结果。历史标题、待核假设和排查线索不授权修改。'
    report = [TITLE, NOTICE, f"**{meta['首包结论']}**　{meta['首要原因']}", stats, note,
              '106 项本地判定　' + distribution, timing]
    for name, body in sections.items():
        report.append('## ' + name)
        if name == BUGS:
            body = '\n\n'.join(f"### {b['id']} {b['title']}\n\n" +
                    '\n'.join(f'- {field_label(k, read_only and "历史来源" not in b)}｜{b[k]}'
                              for k in (*FIELDS, *COMMON, *RECHECK) if k in b) for b in bugs) or EMPTY
        if name == EXTRA and not extras:
            body = '无独立补验项。'
        report.append(body)
    template = Template(Path(__file__).with_name('prebuild_report.html').read_text(encoding='utf-8'))
    gate = meta['首包结论']
    page = template.substitute(
        issue_title='问题、只读复验与影响范围' if read_only else BUGS,
        timing=clock_html, game=esc(meta['游戏']), build=esc(meta['构建']), date=esc(meta['日期']), mode=esc(meta['模式']),
        gate=gate, tone={HOLD: 'hold', WAIT: 'wait', READY: 'ready'}[gate],
        reason=esc(meta['首要原因']), notice=NOTICE, note=note, distribution=distribution,
        metrics=''.join(f'<div>{k}<strong>{v}</strong></div>' for k, v in overview),
        index=''.join(f'''<a href="#{b['id']}">{b['id']} · {esc(b['title'])}</a>''' for b in bugs),
        scenarios=table_html(scenarios), names=table_html(names), summary=table_html(sections[SUMMARY]), issues=''.join(card(b, read_only=read_only) for b in bugs) or f'<p>{EMPTY}</p>',
        qa=''.join(f'<h3>{name} · {len(group)}</h3>' + ''.join(card(b, keys) for b, keys in group)
                   for name, group in groups.items()),
        evidence=''.join(f'<details><summary>{name}</summary>{table_html(engineering if name == "工程检查与回归" else body)}</details>'
                         for name, body in sections.items() if name not in (SUMMARY, BUGS, EXTRA, name_audit.SECTION)))
    return {'PrebuildReport.md': '\n\n'.join(report)+'\n', 'QARegression.md': qa, 'PrebuildReport.html': page}


def filename_part(value):
    """Keep the human spelling in the report, and make the filename portable."""
    part = unicodedata.normalize('NFC', value)
    part = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]+', '-', part).strip(' .')
    if len(part.encode('utf-8')) > 88:
        suffix = hashlib.sha256(part.encode('utf-8')).hexdigest()[:8]
        part = part.encode('utf-8')[:78].decode('utf-8', 'ignore') + '-' + suffix
    return part or '未命名'


def submission_paths(record, meta, timer):
    """Reserve one number per run even if the submitted copies have been moved."""
    folder = record.parent.resolve()
    root = report_root(record) or folder
    export, index = root / '提交', root / '.rounds'
    for directory in (export, index):
        require(not directory.is_symlink(), f'报告目录不可为符号链接 {directory.name}')
        directory.mkdir(exist_ok=True)
    prefix = '_'.join(filename_part(meta[k]) for k in ('游戏', '构建', '日期'))
    started = timer['events'][0][1] if timer else None
    run = timer.get('run_id') if timer else None
    identity = [run or folder.relative_to(root).as_posix(), started, meta['游戏'], meta['构建'], meta['日期']]
    owner = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    # Exclusive creation also handles simultaneous runs completing in separate directories.
    number = 1
    while True:
        stem = f'{prefix}_第{number:02d}轮'
        marker = index / stem
        paths = {f'PrebuildReport.{ext}': export / f'{stem}.{ext}' for ext in ('html', 'md')}
        if marker.is_file() and not marker.is_symlink() and marker.read_bytes() == owner.encode():
            return paths
        try:
            with marker.open('x', encoding='ascii') as handle:
                # An unrelated pre-existing export also consumes its number permanently.
                if not any(p.exists() or p.is_symlink() for p in paths.values()):
                    handle.write(owner)
                    return paths
        except FileExistsError:
            pass
        number += 1


def generate(record, bundle=None):
    path = record.with_name(CLOCK)
    timer = json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
    source = record.read_text(encoding='utf-8-sig')
    parsed = parse(source)
    _, meta, bugs, _, checks = parsed
    receipt = verify_zip(meta, bundle, parsed[0][name_audit.SECTION])
    if timer is not None and timer['events'][-1][0] == END:
        require((timer['game'], timer['build']) == (meta['游戏'], meta['构建']), '其他游戏或构建请另起一轮')
        require(timer.get('zip_sha256', meta['ZIP SHA-256']) == meta['ZIP SHA-256'],
                '候选包已变化，请另起一轮重新核验')
    if timer is not None and timer['events'][-1][0] != END:
        require(timer['events'][-1][0] == '生成报告', '请在整理记录前执行 --phase 生成报告')
        # Time validation, rendering and the first full write. Only publish the stamped copies.
        with tempfile.TemporaryDirectory(dir=record.parent) as folder:
            for name, content in render(parsed, advance(timer, END), receipt).items():
                (Path(folder) / name).write_text(content, encoding='utf-8')
        timer = advance(timer, END)
        timer.update(game=meta['游戏'], build=meta['构建'], date=meta['日期'], version='V1.7',
                     zip_sha256=meta['ZIP SHA-256'], defects=len(bugs), checks=dict(Counter(checks.values())))
        save_clock(path, timer)
    outputs = render(parsed, timer, receipt)
    submissions = submission_paths(record, meta, timer)
    for name, content in outputs.items():
        target = record.with_name(name)
        require(not target.is_symlink(), f'输出不可为符号链接 {name}')
        target.write_text(content, encoding='utf-8')
        print(target)
    for name, target in submissions.items():
        require(not target.is_symlink(), f'提交文件不可为符号链接 {target.name}')
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=target.parent, delete=False) as tmp:
            tmp.write(outputs[name])
        Path(tmp.name).replace(target)
        print('每周提交', target)
    return submissions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path, help='本轮 PrebuildRecord.md')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--start', choices=MODES)
    action.add_argument('--phase', choices=(*PHASES, PAUSE))
    parser.add_argument('--bugs', nargs='+', default=[])
    parser.add_argument('--source', type=Path, help='指定原 Markdown 记录或报告。只修复必填，只自检默认自动关联')
    parser.add_argument('--game', help='只自检时按游戏正式名自动匹配历史记录')
    parser.add_argument('--demo', action='store_true', help='只自检时仅关联模拟示例')
    parser.add_argument('--zip', type=Path, help='生成报告时核对实际游戏 ZIP 和已记录的 SHA-256')
    args = parser.parse_args()
    try:
        path = args.record
        require(path.name == 'PrebuildRecord.md', '请使用本轮记录 PrebuildRecord.md')
        require(not args.bugs or args.start == '只修复', '--bugs 仅在启动指定修复时使用')
        require(not args.source or args.start in ('只自检', '只修复'), '--source 仅在启动只自检或只修复时使用')
        require(not (args.game or args.demo) or args.start == '只自检', '--game 和 --demo 仅在启动只自检时使用')
        require(not args.zip or not (args.start or args.phase), '--zip 用于生成报告时核验实际文件')
        clock = path.with_name(CLOCK)
        if args.start:
            start_clock(path, args.start, args.bugs, args.source, args.game, args.demo)
            print(args.start, '自检计时已开始', path)
        elif args.phase:
            timer = json.loads(clock.read_text(encoding='utf-8'))
            save_clock(clock, advance(timer, args.phase))
            print(args.phase, clock)
        else:
            generate(path, args.zip)
    except (ValueError, OSError, KeyError, TypeError, IndexError, OverflowError) as exc:
        print(f'操作未完成，勿使用旧输出。{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Render one V1.6 Markdown record into three local reports. No game execution."""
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
    from .check_game_zip import inspect_bundle
else:
    # Keep the portable pair usable even under python -I in a read-only checkout.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_game_zip import inspect_bundle

TITLE = '# 研发首包自检报告 · V1.6'
SUMMARY, BUGS, EXTRA = '摘要', '修复问题明细与影响范围', 'QA 独立补验'
MATRIX = {
    '高频专项必检': ('F', 7, (3, 4)),
    '内部与历史必检': ('TH', 5, (1, 2)),
    '工程检查与回归': ('D', 5, (2, 3)),
    '发布核验': ('L', 5, (3,)),
}
IDS = {f'{k}{i:02d}' for k, n in zip('FTHD', (18, 15, 13, 30)) for i in range(1, n + 1)}
IDS.update(f'L{i}.{j}' for i, n in enumerate((4, 6, 6, 3, 8, 3), 1) for j in range(1, n + 1))
FIXED, CHANGED, OPEN = '已修复并验证', '已改未验证', '待修复'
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


def repair_origin(path, ids):
    """Validate before creating any new records. Pin the selected titles to this source."""
    require(path is not None and path.is_file(), '只修复须用 --source 指定原 PrebuildRecord.md 或 PrebuildReport.md')
    raw = path.read_bytes()
    source = raw.decode('utf-8-sig').replace('\r\n', '\n')
    if '\n## 实际耗时\n' in source:
        require(source.startswith(TITLE + '\n') and '\n## 摘要\n' in source, '原报告格式不完整')
        source = TITLE + '\n\n## 摘要\n' + source.split('\n## 摘要\n', 1)[1]
        for key in ('修复内容', '改动文件', '修后验证'):
            source = source.replace('\n- ' + field_label(key, True) + '｜', '\n- ' + key + '｜')
        source = source.replace('\n无独立补验项。\n', '\n').replace('\n' + EMPTY + '\n', '\n')
    _, meta, bugs, _, _ = parse(source)
    eligible = {b['id']: b['title'] for b in bugs if b['状态'] != FIXED}
    missing = sorted(set(ids) - eligible.keys())
    require(not missing, '原记录中不存在或已验证修复的编号 ' + '、'.join(missing))
    return dict(game=meta['游戏'], build=meta['构建'], sha256=hashlib.sha256(raw).hexdigest(),
                titles={k: eligible[k] for k in ids})


def start_clock(record, mode, ids, origin=None):
    path = record.with_name(CLOCK)
    require(mode in MODES and bool(ids) == (mode == '只修复'), '只修复模式必须且仅此模式可传 --bugs')
    require(all(re.fullmatch(r'BUG-\d{3,}', ident) for ident in ids) and len(set(ids)) == len(ids),
            '请按原报告填写唯一 BUG 编号')
    require(origin is None or mode == '只修复', '--source 仅用于只修复')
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
    record.parent.mkdir(parents=True, exist_ok=True)
    with record.open('x', encoding='utf-8') as stream:
        stream.write(contents)
    save_clock(path, {'mode': mode, 'approved': ids, 'origin': baseline,
                      'run_id': uuid4().hex, 'events': [['自检', now_ms()]]})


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


def timing_report(timer, meta, bugs):
    """Produce the same accounting for all report formats, including untimed records."""
    mode = meta['模式']
    scope = '只读检查，未授权修改' if mode in READ_ONLY else '明确授权的低风险修复'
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
        if any(b['状态'] != OPEN for b in bugs):
            require(stages['修复'] is not None, '记录了改动但缺修复计时')
        if any(b['状态'] == FIXED for b in bugs):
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


def cells(line):
    return [x.strip().replace(r'\|', '|') for x in re.split(r'(?<!\\)\|', line[1:-1])]


def rows(body):
    return [cells(s) for s in body.splitlines()
            if s.startswith('|') and s.endswith('|') and not re.match(r'^\|\s*:?-', s)]


def filled(value):
    return value.strip() not in ('', '-', '未知', '待填写', '待核对', '未验证', '待补', '待核验')


def records(body, prefix):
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
        require(set(data) == keys, f'{ident} 缺失或多余字段 {sorted(keys ^ set(data))}')
        refs = set(re.split(r'[、,，\s]+', data['关联项']))
        require(refs <= IDS, f'{ident} 检查编号错误 {refs - IDS}')
        require(data['QA优先级'] in ('高', '中', '低'), f'{ident} QA 优先级错误')
        if prefix == 'BUG':
            require(data['状态'] in (FIXED, CHANGED, OPEN) and data['等级'] in LEVELS
                    and data['新增回归'] in ('是', '否') and data['回归风险'] in ('高', '中', '低'),
                    f'{ident} 等级、状态、新增回归或风险错误')
            if data['状态'] != OPEN:
                require(not data['改动文件'].startswith(('无', '未改', '未修')) and
                        not data['修复内容'].startswith(('无', '未改', '未修')), f'{ident} 缺补丁信息')
            if data['状态'] == FIXED:
                require(not data['修后验证'].startswith(('无', '未', '待', '失败')),
                        f'{ident} 缺修后验证')
        result.append(dict(data, id=ident, title=title, refs=refs))
    require(len({int(x['id'].split('-')[1]) for x in result}) == len(result), f'{prefix} 编号重复')
    return result


def parse(source):
    parts = re.split(r'^## (.+)$', source, flags=re.M)
    require(parts[0].strip() == TITLE, '请使用 V1.6 模板')
    sections = dict(zip(parts[1::2], (p.strip() for p in parts[2::2])))
    expected = [SUMMARY, BUGS, EXTRA, '高频专项必检', '项目与改动', '内部与历史必检',
                '工程检查与回归', '发布核验', '每周复盘记录']
    require(list(sections) == expected and len(parts) == 2 * len(expected) + 1, '保留模板全部二级标题及原顺序')
    pairs = rows(sections[SUMMARY])[1:]
    require(all(len(r) == 2 and filled(r[1]) for r in pairs), '请补齐摘要，有缺口时写明具体原因')
    meta = dict(pairs)
    require(len(meta) == len(pairs) == 14 and
            {'游戏', '构建', '日期', '模式', '首包结论', '首要原因', 'ZIP SHA-256'} <= meta.keys(),
            '摘要字段缺失或重复')
    meta['日期'] = report_day(meta['日期'])
    sections[SUMMARY] = re.sub(r'(?m)^\|\s*日期\s*\|[^\n]*$', f"| 日期 | {meta['日期']} |", sections[SUMMARY])
    require('### D02 名称记录' in sections['高频专项必检'], '缺 D02 名称记录')
    names = rows(sections['高频专项必检'].split('### D02 名称记录')[1])[1:]
    require(len(names) >= 9 and all(len(r) == 5 and filled(r[-1]) for r in names),
            '请保留 D02 各位置，并说明证据或缺口')
    features = rows(sections['项目与改动'])[1:]
    require(features and all(len(r) == 5 and filled(r[0]) for r in features), '缺项目与改动范围')
    gate = meta['首包结论']
    require(gate in (HOLD, WAIT, READY) and meta['模式'] in MODES, '模式或结论错误')
    bugs = records(sections[BUGS], 'BUG')
    extras = records(sections[EXTRA], 'QA')
    if meta['模式'] in READ_ONLY:
        require(all(b['状态'] == OPEN and b['新增回归'] == '否' for b in bugs),
                '只读检查只能记录待修复问题，不得登记本轮已改动或新增回归')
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
    must_fix = {key for key, state in checks.items() if state == OPEN}
    pending = [b for b in bugs if b['状态'] == OPEN]
    require(must_fix <= set().union(*(b['refs'] for b in pending)), '待修复检查项缺关联的待修复 BUG')
    require(all(b['refs'] & must_fix for b in pending), '请在相关表中标明待修复项')
    require(not pending or gate == HOLD, '存在待修复问题，须暂缓交测')
    if gate == READY:
        require(meta['模式'] != '只修复', '指定修复属于局部复验，不能放行整包。请记待研发核验或暂缓交测')
        require(all(filled(r[2]) and filled(r[3]) or '外部待验' in r[-1] for r in names),
                '名称记录须分列 F17 和 F18 的结果，无法本地核对的在证据列说明外部待验')
        require(meta['模式'] != '查 ZIP' and all(b['状态'] == FIXED for b in bugs)
                and '待核验' not in checks.values(), '仅查 ZIP、已改未验证或缺本地验证，不能交测')
        require(re.fullmatch(r'[a-fA-F0-9]{64}', meta['ZIP SHA-256']), '缺最终 ZIP SHA-256')
        require(not any(x in source.split('## 每周复盘记录')[0] for x in ('待填写', '待核对')), '仍有模板占位')
    bugs.sort(key=lambda b: (b['状态'] == FIXED, b['等级'], b['id']))
    return sections, meta, bugs, extras, checks


def qa_groups(bugs, extras):
    groups = {k: [] for k in TASKS}
    for b in bugs + extras:
        kind = TASKS[1] if '状态' not in b else TASKS[0] if b['状态'] == FIXED else TASKS[2]
        keys = ['关联项']
        if '状态' in b:
            keys += ['等级', '状态', '模块', '直接影响', '间接影响', '回归风险', '风险依据',
                     '修后验证', '未验证与限制', '负责人及下一步']
        else:
            keys.append('补验原因')
        keys += COMMON[2:]
        groups[kind].append((b, keys))
    for group in groups.values():
        group.sort(key=lambda x: ('高中低'.index(x[0]['QA优先级']), x[0].get('等级', ''), x[0]['id']))
    return groups


def qa_markdown(meta, groups):
    lines = ['# QA 重点回归清单 · V1.6', NOTICE,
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
        return {'修复内容': '修复建议', '改动文件': '拟检查或修改位置', '修后验证': '复验安排'}.get(key, key)
    return key


def card(item, keys=None, read_only=False):
    qa = keys is not None
    b = {k: esc(v) for k, v in item.items() if k != 'refs'}
    risk = b['QA优先级'] if qa else b['回归风险']
    badge = ('优先级 ' + risk) if qa else b['等级'] + ' · ' + b['状态']
    if not qa:
        keys = ['模块', '关联项', '回归风险', '风险依据', '直接影响', '间接影响', '现象与修前证据',
                '原因与依据', '修复内容', '改动文件', '修后验证', '未验证与限制', '新增回归', '负责人及下一步']
    details = ''.join(f'<div><dt>{field_label(k, read_only)}</dt><dd>{b[k]}</dd></div>' for k in keys)
    anchor = ('qa-' if qa else '') + b['id']
    link = ''
    if '状态' in b:
        target, text = (b['id'], '查看修复') if qa else ('qa-' + b['id'], '查看回归')
        link = f'<a href="#{target}">{text} ↗</a>'
    state = b.get('状态', '')
    return f'''<details class="card" id="{anchor}" data-state="{state}" data-risk="{risk}" open>
<summary><span class="number">{b['id']}</span> {b['title']} <span class="badge">{badge}</span></summary>
<dl>{details}</dl>{link}</details>'''


def verify_zip(meta, bundle):
    expected = meta['ZIP SHA-256'].lower()
    if bundle is None:
        require(meta['首包结论'] != READY and expected == '未取得',
                '记录了 ZIP 摘要或申请交测，须用 --zip 指定实际游戏 ZIP。无包时填未取得并暂缓或待核验')
        return '未提供候选 ZIP，未核对实际文件。'
    require(bundle.is_file() and bundle.suffix.lower() == '.zip', '请提供实际存在的游戏 ZIP')
    result = inspect_bundle(bundle)
    require(result['sha256'] and result['sha256'] == expected,
            '实际 ZIP 的 SHA-256 与记录不符，请重新核实构建和实测证据')
    require(not result['errors'] or meta['首包结论'] == HOLD,
            '实际 ZIP 校验失败，须暂缓交测。请查看 check_game_zip.py 输出')
    return f"已核对实际 ZIP　{bundle.name}　{result['bytes']} 字节　SHA-256 一致　{result['status']}"


def build(source, timer=None, bundle=None):
    parsed = parse(source)
    return render(parsed, timer, verify_zip(parsed[1], bundle))


def render(parsed, timer, receipt):
    sections, meta, bugs, extras, checks = parsed
    groups = qa_groups(bugs, extras)
    read_only = meta['模式'] in READ_ONLY
    timing, clock_html = timing_report(timer, meta, bugs)
    timing += '\n\n' + receipt
    clock_html += '<p class="note">' + esc(receipt) + '</p>'
    qa = qa_markdown(meta, groups) + '\n' + timing + '\n'
    counts = Counter(b['状态'] for b in bugs)
    severity = '　'.join(f"{k} {sum(b['等级']==k for b in bugs)}" for k in LEVELS)
    unclosed = '、'.join(b['id'] for b in bugs if b['状态'] != FIXED) or '无'
    new = sum(b['新增回归'] == '是' for b in bugs)
    risk = sum(b['回归风险'] == '高' for b in bugs)
    overview = [('确认缺陷', len(bugs)), (FIXED, counts[FIXED]), (CHANGED, counts[CHANGED]),
                (OPEN, counts[OPEN]), ('高风险', risk), ('独立补验', len(extras))]
    stats = '　'.join(f'{k} {v}' for k, v in overview)
    distribution = '　'.join(f'{k} {v}' for k, v in Counter(checks.values()).items())
    note = f'{severity}　新增回归 {new}　未关闭编号 {unclosed}'
    report = [TITLE, NOTICE, f"**{meta['首包结论']}**　{meta['首要原因']}", stats, note,
              '106 项本地判定　' + distribution, timing]
    for name, body in sections.items():
        report.append('## ' + name)
        if name == BUGS:
            body = '\n\n'.join(f"### {b['id']} {b['title']}\n\n" +
                    '\n'.join(f'- {field_label(k, read_only)}｜{b[k]}' for k in FIELDS + COMMON) for b in bugs) or EMPTY
        if name == EXTRA and not extras:
            body = '无独立补验项。'
        report.append(body)
    template = Template(Path(__file__).with_name('prebuild_report.html').read_text(encoding='utf-8'))
    gate = meta['首包结论']
    page = template.substitute(
        issue_title='问题、修复建议与影响范围' if read_only else BUGS,
        timing=clock_html, game=esc(meta['游戏']), build=esc(meta['构建']), date=esc(meta['日期']), mode=esc(meta['模式']),
        gate=gate, tone={HOLD: 'hold', WAIT: 'wait', READY: 'ready'}[gate],
        reason=esc(meta['首要原因']), notice=NOTICE, note=note, distribution=distribution,
        metrics=''.join(f'<div>{k}<strong>{v}</strong></div>' for k, v in overview),
        index=''.join(f'''<a href="#{b['id']}">{b['id']} · {esc(b['title'])}</a>''' for b in bugs),
        summary=table_html(sections[SUMMARY]), issues=''.join(card(b, read_only=read_only) for b in bugs) or f'<p>{EMPTY}</p>',
        qa=''.join(f'<h3>{name} · {len(group)}</h3>' + ''.join(card(b, keys) for b, keys in group)
                   for name, group in groups.items()),
        evidence=''.join(f'<details><summary>{name}</summary>{table_html(body)}</details>'
                         for name, body in sections.items() if name not in (SUMMARY, BUGS, EXTRA)))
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
    root = next((p for p in (folder, *folder.parents) if p.name == 'FB-Prebuild-Reports'), folder)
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
    receipt = verify_zip(meta, bundle)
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
        timer.update(game=meta['游戏'], build=meta['构建'], date=meta['日期'], version='V1.6',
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
    parser.add_argument('--source', type=Path, help='启动只修复时必填，指定原轮次的 Markdown 记录或报告')
    parser.add_argument('--zip', type=Path, help='生成报告时核对实际游戏 ZIP 和已记录的 SHA-256')
    args = parser.parse_args()
    try:
        path = args.record
        require(path.name == 'PrebuildRecord.md', '请使用本轮记录 PrebuildRecord.md')
        require(not args.bugs or args.start == '只修复', '--bugs 仅在启动指定修复时使用')
        require(not args.source or args.start == '只修复', '--source 仅在启动指定修复时使用')
        require(not args.zip or not (args.start or args.phase), '--zip 用于生成报告时核验实际文件')
        clock = path.with_name(CLOCK)
        if args.start:
            start_clock(path, args.start, args.bugs, args.source)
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

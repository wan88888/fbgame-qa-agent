#!/usr/bin/env python3
"""Aggregate locally supplied FB-Prebuild reports without opening games or executing HTML."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from html import escape, unescape
import json
from pathlib import Path
import re
from statistics import median
from string import Template
import sys
from zipfile import BadZipFile, ZipFile
import zlib

if __package__:
    from scripts.paths import REPORTS
    from scripts.prebuild_recheck import FIXED, CHANGED, OPEN, BLOCKED, WITHDRAWN, RECHECK, outcome
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    REPORTS = Path(__file__).resolve().parent
    from prebuild_recheck import FIXED, CHANGED, OPEN, BLOCKED, WITHDRAWN, RECHECK, outcome

CONFLICT = '待核对'
STATES = (FIXED, CHANGED, OPEN, BLOCKED, CONFLICT)
MODES = ('只自检', '自检并修复', '只修复', '查 ZIP')
STAGES = ('自检', '修复', '复验', '生成报告', '执行合计')
LIMIT = 8 * 1024**2
TOPICS = {
    'F01': ('iOS 系统静音', '保留 iOS 真机静音与恢复的有声对照，核查各音频入口。'),
    'F02': ('玩家界面版本号', '在发布流程检查版本标签和启动图，保留内部版本校验。'),
    'F03': ('分享预填文案', '核查共用分享接口默认参数，并检查单独实现的分享入口。'),
    'F04': ('震动开关', '核对开关持久化与能力判断，再用支持震动的真机复核。'),
    'F05': ('广告领取道具', '按现有限额测试最后一次领取、超限及同账号双向同步。'),
    'F06': ('Banner 遮挡', '把最小视口和横竖屏切换加入底栏可点击性回归。'),
    'F07': ('Toast 背景', '核查公共 Toast 样式和独立弹窗，排除系统提示。'),
    'F08': ('广告领取货币', '分别检查金币与钻石的末次领取、重置点及两端余次。'),
    'F09': ('广告复活', '核对项目既有限额和重置周期，测试换端与重复回调。'),
    'F10': ('广告获取转盘次数', '核查转盘最后一次领取和换端后的剩余次数。'),
    'F11': ('广告期间音乐', '把完播、取消、无填充与游戏暂停交错纳入音频回归。'),
    'F12': ('插页广告频率', '按项目实际策略验证两个完整周期和跨局重置。'),
    'F13': ('商品价格展示', '按端、页面和商品核对价格、加载失败与不可售提示。'),
    'F14': ('订阅价格一致性', '逐商品比对所有展示入口与购买弹窗，保留币种与周期。'),
    'F15': ('恢复购买入口', '核对实际恢复能力和既有权益，保留有效逻辑。'),
    'F16': ('暂停与继续音乐', '核查手动暂停、广告和切后台的恢复顺序。'),
    'F17': ('名称禁用感叹号', '将全角、半角感叹号检查加入产物命名核验。'),
    'F18': ('游戏名称一致性', '扩展 D02 名称对照，核对图片、各语言、ZIP 和后台。'),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def one(pattern, text):
    result = re.search(pattern, text, re.S | re.M)
    check(result, '报告字段缺失或格式不支持')
    return result[1].strip()


def milliseconds(value):
    if value in ('未计时', '未执行'):
        return None
    m = re.fullmatch(r'(\d+):([0-5]\d):([0-5]\d)\.(\d{3})', value)
    check(m, '时长格式错误')
    h, minute, second, ms = map(int, m.groups())
    return ((h * 60 + minute) * 60 + second) * 1000 + ms


def defect(code, title, level, status, refs, fields):
    check(re.fullmatch(r'BUG-\d{3,}', code) and title.strip(), '缺少问题编号或标题')
    check(level in ('P0', 'P1', 'P2', 'P3') and status in (*STATES[:-1], WITHDRAWN), '问题分级或状态错误')
    codes = re.split(r'[、，,\s]+', refs.strip())
    check(all(re.fullmatch(r'[FTHD]\d\d|L\d\.\d', k) for k in codes), '关联项格式错误')
    item = dict(id=code, title=title.strip(), level=level, state=status, refs=codes)
    if any(k in fields for k in RECHECK):
        check(outcome(fields) == status and f' · {code} · ' in fields['历史来源'],
              f'{code} 复验状态或来源不符')
        check(fields.get('新增回归') == '否', '只读复验不能登记新增回归')
        item['recheck'] = {k: fields[k] for k in RECHECK}
    return item


def markdown(text):
    summary = one(r'^## 摘要\s*(.*?)^## ', text)
    meta = {k.strip(): v.strip().replace(r'\|', '|') for k, v in
            re.findall(r'^\| ([^|]+) \| (.*) \|$', summary, re.M)}
    count = int(one(r'^确认缺陷 (\d+)', text))
    fields = one(r'^## 修复问题明细与影响范围\s*(.*?)^## QA 独立补验', text)
    bugs = []
    for part in re.split('^### ', fields, flags=re.M)[1:]:
        header, _, body = part.partition('\n')
        ident, _, title = header.partition(' ')
        values = dict(re.findall(r'^- ([^｜\n]+)｜(.*)$', body, re.M))
        bugs.append(defect(ident, title, values['等级'], values['状态'], values['关联项'], values))
    timed = one(r'^## 实际耗时(.*?)^## 摘要', text) if '## 实际耗时' in text else ''
    times = [c.strip() for c in one(r'^\| (.*?) \|$', timed.split('---|\n')[-1]).split('|')] if timed else []
    return meta, count, bugs, timed, times


def html_report(text):
    # Read only the fixed elements of the template. Never load scripts or links.
    summary = one(r'<details id="summary">(.*?)</details>', text)
    meta = {unescape(k): unescape(v) for k, v in re.findall(r'<td>([^<]*)</td><td>([^<]*)</td>', summary)}
    count = int(one(r'确认缺陷<strong>(\d+)</strong>', text))
    section = one(r'<section id="issues">(.*?)</section>', text)
    bugs = []
    for ident, state, body in re.findall(r'<details class="card" id="([^"]+)" data-state="([^"]+)"[^>]*>(.*?)</details>', section, re.S):
        title = unescape(one(r'class="number">[^<]*</span> (.*?) <span class="badge">', body))
        level = one(r'class="badge">(P\d) · ', body)
        fields = {k: unescape(v) for k, v in re.findall(r'<dt>([^<]+)</dt><dd>([^<]*)</dd>', body)}
        bugs.append(defect(ident, title, level, state, fields['关联项'], fields))
    timed = one(r'<div class="timing">(.*?)</small>', text) if 'class="timing"' in text else ''
    return meta, count, bugs, timed, re.findall(r'<b>([^<]*)</b>', timed)


def parse(text):
    is_html = '<title>' in text[:1200] and '研发首包自检报告' in text[:1200]
    check(is_html or text.startswith('# 研发首包自检报告 · V1.'), '未识别为研发自检报告')
    meta, count, bugs, timed, times = html_report(text) if is_html else markdown(text)
    withdrawn = sum(b['state'] == WITHDRAWN for b in bugs)
    check(len(bugs) == len({b['id'] for b in bugs}) == count + withdrawn, '缺陷总数与明细不一致或编号重复')
    if withdrawn:
        total = one(r'已撤销<strong>(\d+)</strong>' if is_html else r'^确认缺陷 .*?已撤销 (\d+)', text)
        check(int(total) == withdrawn, '撤销总数与明细不一致')
    game, build, mode = (meta[k] for k in ('游戏', '构建', '模式'))
    # Early V1.6 reports allowed a localized date in the summary.
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y年%m月%d日'):
        try:
            day = datetime.strptime(meta['日期'], fmt).date().isoformat()
            break
        except ValueError:
            pass
    else:
        raise ValueError('日期无效，请核对报告日期 YYYY-MM-DD')
    scope = one(r'id="proof">.*?本地判定　([^<]+)' if is_html else r'^106 项本地判定　([^\n]+)', text)
    coverage = {k: int(v) for k, v in re.findall(r'(通过|待核验|待修复|外部待验|不适用) (\d+)', scope)}
    check(sum(coverage.values()) == 106, '106 项本地判定记录不完整')
    check(game and build and mode in MODES, '游戏、构建或模式无效')
    check(not timed or len(times) == 5, '耗时表不完整')
    values = list(map(milliseconds, times)) if timed else [None] * 5
    start = end = None
    if values[-1] is not None:
        check('未计时' not in times and values[0] is not None and values[3] is not None
              and sum(v or 0 for v in values[:4]) == values[-1], '分段与合计用时不一致')
        stamps = re.findall(r'\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d', timed)
        check(len(stamps) == 2, '缺起止时刻')
        start, end = [round(datetime.fromisoformat(t).timestamp() * 1000) for t in stamps]
        check(end - start >= values[-1], '总历时小于执行合计')
    else:
        check(all(v is None for v in values), '计时不完整')
    if mode in ('只自检', '查 ZIP'):
        check(values[1:3] == [None, None], '只读报告出现修改')
    version17 = ('研发首包自检　V1.7</span>' in text if is_html else
                 text.startswith('# 研发首包自检报告 · V1.7\n'))
    for b in bugs:
        if 'recheck' in b:
            check(mode == '只自检' and version17, '复验来源版本或模式不符')
        else:
            check(b['state'] not in (BLOCKED, WITHDRAWN) and (mode not in ('只自检', '查 ZIP') or b['state'] == OPEN),
                  '缺少只读复验依据')
    simulated = bool(re.search('模拟示例|模拟案例|非真实验收|样例数据', game + meta.get('首要原因', '')))
    run = re.search(r'<!-- FB-Prebuild-Run ([0-9a-f]{32}) -->', text)
    return dict(game=game, build=build, mode=mode, day=day, start=start, end=end, times=values,
                run_id=run[1] if run else None,
                coverage=coverage, bugs=sorted(bugs, key=lambda b: b['id']), demo=simulated)


def inputs(paths, warnings):
    """Read report candidates in place, including bounded ZIP members, without extracting."""
    for root in paths:
        files = sorted(root.rglob('*')) if root.is_dir() else [root]
        for path in files:
            ext = path.suffix.lower()
            if ext not in ('.md', '.html', '.zip') or path.is_symlink() or path.is_dir():
                continue
            try:
                if ext == '.zip':
                    with ZipFile(path) as archive:
                        size = 0
                        for i in archive.infolist():
                            if not i.filename.lower().endswith(('.html', '.md')) or '__MACOSX/' in i.filename:
                                continue
                            size += i.file_size
                            check(i.file_size <= LIMIT and size <= 64 * 1024**2, 'ZIP 内报告超出读取上限')
                            yield path.name + ' / ' + Path(i.filename).name, archive.read(i)
                else:
                    check(path.stat().st_size <= LIMIT, '报告超过 8 MiB')
                    yield path.name, path.read_bytes()
            except (BadZipFile, OSError, RuntimeError, ValueError, zlib.error, EOFError) as exc:
                warnings.append(f'{path.name} 无法完整读取（{type(exc).__name__}）')


def collect(paths, monday, demo=False):
    warnings, pool, stats = [], defaultdict(list), Counter()
    for name, raw in inputs(paths, warnings):
        if Path(name).name in ('QARegression.md', 'PrebuildRecord.md', 'PrebuildReport.template.md'):
            continue
        try:
            text = raw.decode('utf-8-sig').replace('\r\n', '\n')
            if '研发首包自检报告' not in text[:1200] and 'prebuildreport' not in name.lower():
                continue
            item = parse(text)
            if item['demo'] != demo:
                stats['excluded'] += 1
                continue
            if not monday <= date.fromisoformat(item['day']) < monday + timedelta(days=7):
                stats['outside'] += 1
                continue
            # A rendered Markdown/HTML pair and a re-sent archive describe one run.
            identity = (item['game'], item['build'], item['mode'], item['day'], item['start'])
            if item['run_id']:
                identity = ('run', item['run_id'])
            elif item['start'] is None:
                identity += (json.dumps(item['bugs'], ensure_ascii=False, sort_keys=True),)
            pool[identity].append(item)
        except (ValueError, KeyError, OverflowError, IndexError) as exc:
            warnings.append(f'{name} 无法纳入（{str(exc)[:70]}）')
    runs = []
    for group in pool.values():
        if any(row != group[0] for row in group):
            warnings.append(group[0]['game'] + ' 同轮报告内容冲突，整轮暂不纳入')
            continue
        stats['duplicates'] += len(group)-1
        runs.append(group[0])
    return runs, stats, warnings


def digest(runs, warnings):
    by_game, issues, ids = defaultdict(list), defaultdict(list), defaultdict(set)
    for row in sorted(runs, key=lambda r: (r['day'], r['end'] or 0, r['game'], r['build'])):
        game = row['game']
        by_game[game].append(row)
        for b in row['bugs']:
            title = ' '.join(b['title'].split())
            ids[game, b['id']].add(title)
            issues[game, b['id'], title].append(dict(b, game=game, day=row['day'], build=row['build'], end=row['end']))
    for (game, ident), names in ids.items():
        if len(names) > 1:
            warnings.append(f'{game} {ident} 对应多个标题，暂分开统计，请核对是否改名或重新编号')
    latest = []
    for history in issues.values():
        current = dict(history[-1])
        same_day = [b for b in history if b['day'] == current['day']]
        candidates = [b for b in same_day if b['end'] in (None, current['end'])]
        if len({b['state'] for b in candidates}) > 1:
            current['state'] = CONFLICT
            current.pop('recheck', None)
            warnings.append(f"{current['game']} {current['id']} 同日状态冲突，缺少明确先后顺序")
        current['hits'] = len(history)
        latest.append(current)
    # Withdraw only after resolving the latest status, or an older open row resurfaces.
    withdrawn = [b for b in latest if b['state'] == WITHDRAWN]
    latest = [b for b in latest if b['state'] != WITHDRAWN]
    latest.sort(key=lambda b: (b['state'] == FIXED, b['level'], b['game'], b['id']))
    games = []
    for game, rows in by_game.items():
        bugs = [b for b in latest if b['game'] == game]
        counts = Counter(b['state'] for b in bugs)
        full = [r for r in rows if r['mode'] in MODES[:2]]
        measured = [r for r in full if r['times'][0] is not None]
        games.append(dict(name=game, runs=rows, count=len(bugs), states=dict(counts),
                          full=len(full), measured=len(measured),
                          check=sum(r['times'][0] for r in measured) if measured else None))
    games.sort(key=lambda g: (-(g['check'] or 0), g['name']))
    groups = defaultdict(list)
    for b in latest:
        # Pick one representative reference so a shared root cause does not inflate the ranking.
        code = min(b['refs'], key=lambda k: 'FTHDL'.index(k[0]))
        b['primary'] = code
        groups[code].append(b)
    repeats = []
    for code, items in groups.items():
        names = sorted({b['game'] for b in items})
        if len(names) < 2:
            continue
        title, tip = TOPICS.get(code, ('关联检查项', '核对各游戏的触发条件与根因，确认共性后再补充检查步骤。'))
        repeats.append(dict(code=code, title=title, games=names, count=len(items),
                            pending=sum(b['state'] != FIXED for b in items), tip=tip))
    repeats.sort(key=lambda t: (-len(t['games']), -t['pending'], -t['count'], t['code']))
    return games, latest, repeats, withdrawn


def span(ms):
    if ms is None:
        return '—'
    if 0 < ms < 1000:
        return '<1秒'
    h, rem = divmod(int(ms / 1000 + 0.5), 3600)
    m, s = divmod(rem, 60)
    return (f'{h}时' if h else '') + (f'{m}分' if m or h else '') + f'{s:02}秒'


def week_start(value):
    if re.fullmatch(r'\d{4}-W\d\d', value):
        return date.fromisocalendar(int(value[:4]), int(value[-2:]), 1)
    d = date.fromisoformat(value)
    return d - timedelta(days=d.weekday())


def overview(paths, monday, demo=False):
    runs, stats, warnings = collect(paths, monday, demo)
    check(runs, '指定周没有可用报告。' + ' '.join(warnings[:4]) +
          f" 区间外 {stats['outside']} 份，示例与正式数据隔离 {stats['excluded']} 份。")
    games, bugs, repeats, withdrawn = digest(runs, warnings)
    samples = [r['times'][0] for r in runs if r['mode'] == '只自检' and r['start'] is not None]
    return dict(week=monday.strftime('%G-W%V'), monday=str(monday), sunday=str(monday+timedelta(days=6)),
                demo=demo, runs=len(runs), counts=dict(Counter(b['state'] for b in bugs)),
                sample_count=len(samples), median=median(samples) if samples else None,
                untimed=sum(r['start'] is None for r in runs), files=dict(stats), warnings=warnings,
                games=games, issues=bugs, repeats=repeats, withdrawn=withdrawn)


def e(value):
    return escape(str(value))


def table(headings, body):
    return ('<div class="scroll"><table><thead><tr>' +
            ''.join(f'<th scope="col">{e(n)}</th>' for n in headings) +
            '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>')


def tr(items, attrs=''):
    return '<tr' + attrs + '>' + ''.join('<td>' + s + '</td>' for s in items) + '</tr>'


def bar(percent, kind=''):
    return f'<div class="track"><i class="{kind}" style="width:{percent:.2f}%"></i></div>'


def render(data):
    games, issues, repeats = data['games'], data['issues'], data['repeats']
    n, count = len(games), len(issues)
    fixed, changed, todo, blocked, conflict = [data['counts'].get(k, 0) for k in STATES]
    risky = sum(b['level'] in ('P0', 'P1') and b['state'] != FIXED for b in issues)
    rate = f'{fixed / count:.0%}' if count else '—'
    summary = [('游戏', str(n) + ' 款', f"{data['runs']} 轮有效报告"),
               ('只自检中位时长', span(data['median']), f"自检阶段 · {data['sample_count']} 轮有计时"),
               ('已记录问题', str(count) + ' 个', f'未关闭 {count-fixed} 个，其中 P0 / P1 有 {risky} 个'),
               ('已验证修复占比', rate, f'{fixed} / {count} 个问题' if count else '没有确认缺陷')]
    cards = ''.join(f'<div><span>{a}</span><strong>{e(b)}</strong><small>{c}</small></div>' for a, b, c in summary)
    max_time = max((g['check'] or 0 for g in games), default=0) or 1
    comparison, run_rows = [], []
    for g in games:
        label = e(g['name'])
        t = g['check']
        desc = f"{g['measured']}/{g['full']} 轮计时" if g['full'] else '无全量自检'
        chart = (bar(100*t/max_time) if t is not None else '') + '<small>' + desc + '</small>'
        comparison.append(tr([f'<button data-game="{label}">{label}</button>',
                              f'<div class="duration"><b>{e(span(t))}</b><div>{chart}</div></div>',
                              str(g['count'])] + [str(g['states'].get(k, 0)) for k in STATES]))
        for run in g['runs']:
            times = [e(span(v)) if v is not None else ('未计时' if run['start'] is None else '—')
                     for v in run['times']]
            remaining = str(run['coverage'].get('待核验', 0))
            run_rows.append(tr([label, e(run['build']), run['day'][5:], run['mode'],
                                *times, str(sum(b['state'] != WITHDRAWN for b in run['bugs'])), remaining]))
    topics = []
    for item in repeats:
        code, total = item['code'], len(item['games'])
        topics.append(f'''<article><div class="line"><button data-code="{code}">{code}　{e(item['title'])}</button>
<b>{total} / {n} 款</b></div>{bar(100*total/n,'frequency')}
<small>{e('、'.join(item['games']))}　·　{item['count']} 个问题，{item['pending']} 个未关闭</small>
<p>{e(item['tip'])}</p></article>''')
    if not topics:
        topics.append('<p>本周没有同一主关联项涉及两款及以上游戏。</p>')
    issue_rows = []
    for b in issues:
        state = b['state']
        title = e(b['title'])
        if 'recheck' in b:
            evidence = ''.join(f'<small><b>{key}</b>　{e(b["recheck"][key])}</small>' for key in RECHECK)
            title += f'<details><summary>只读复验依据</summary>{evidence}</details>'
        issue_rows.append(tr([e(b['game']) + '<small>' + e(b['build']) + '</small>',
                              e(b['id']), b['level'], title,
                              f'<span class="tag s{STATES.index(state)}">{state}</span>',
                              e('、'.join(b['refs'])), str(b['hits'])],
                             f''' data-game="{e(b['game'])}" data-code="{b['primary']}" data-state="{state}"'''))
    quality = [f"合并 {data['files'].get('duplicates',0)} 份重复报告",
               f"跳过 {data['files'].get('outside',0)} 份区间外报告",
               f"隔离 {data['files'].get('excluded',0)} 份其他类型数据",
               f"{data['untimed']} 轮未计时"]
    if data.get('withdrawn'):
        quality.append(f"已撤销 {len(data['withdrawn'])} 项，不计入缺陷和修复统计")
    warnings = ''.join(f'<li>{e(w)}</li>' for w in data['warnings'])
    template = Template((REPORTS / 'prebuild_weekly.html').read_text(encoding='utf-8'))
    return template.substitute(
        week=data['week'], period=data['monday'] + ' 至 ' + data['sunday'],
        demo='<strong class="demo">模拟示例 · 数据与耗时均为虚构</strong>' if data['demo'] else '',
        cards=cards, fixed=fixed, changed=changed, todo=todo, blocked=blocked, conflict=conflict,
        distribution=''.join(f'<i class="part{i}" style="width:{v*100/(count or 1):.4f}%"></i>'
                             for i, v in enumerate((fixed, changed, todo, blocked, conflict))),
        games=table(['游戏', '全量自检累计', '问题', '已验证', '已改未验', '待修复', '无法复验', '待核对'], comparison),
        topics=''.join(topics),
        details=table(['游戏 / 最近构建', '编号', '等级', '问题', '最近状态', '关联项', '出现轮次'], issue_rows),
        runs=table(['游戏', '构建', '日期', '模式', *STAGES, '当轮问题', '本地待核验项'], run_rows),
        quality='　·　'.join(quality), warnings=('<ul>' + warnings + '</ul>') if warnings else '',
        pending=f'有 {len(data["warnings"])} 条导入或归并提示，请核对。' if warnings else '')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('paths', nargs='+', type=Path, help='研发报告、目录或 ZIP，可多个')
    cli.add_argument('--week', default=str(date.today()), help='YYYY-Www 或周内任意日期 YYYY-MM-DD，默认本周')
    cli.add_argument('--out', type=Path, default=Path('validation/prebuild-weekly'))
    cli.add_argument('--demo', action='store_true', help='只纳入明确标记的模拟样例')
    args = cli.parse_args()
    try:
        data = overview(args.paths, week_start(args.week), args.demo)
        page = render(data)
        directory = args.out / (data['week'] + ('-demo' if args.demo else ''))
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in [('PrebuildWeekly.html', page),
                              ('PrebuildWeekly.json', json.dumps(data, ensure_ascii=False, indent=2))]:
            target = directory / name
            check(not target.is_symlink(), '输出路径不可为符号链接')
            target.write_text(content, encoding='utf-8')
            print(target)
        print(f"{len(data['games'])} 款游戏，{data['runs']} 轮，{len(data['issues'])} 个问题，"
              f"{len(data['repeats'])} 个重复检查项，{len(data['warnings'])} 条核对提示")
        for message in data['warnings']:
            print(message, file=sys.stderr)
    except (OSError, ValueError) as exc:
        print(f'未生成本次周报，请勿引用旧文件。{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

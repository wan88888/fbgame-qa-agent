"""Evidence rules shared by the portable reporter and the offline weekly tool."""
import re

FIXED, CHANGED, OPEN, BLOCKED = '已修复并验证', '已改未验证', '待修复', '无法复验'
WITHDRAWN = '已撤销'
CLOSED = (FIXED, WITHDRAWN)
RESULTS = ('原触发实测', '正常对照实测', '相邻路径实测')
RECHECK = ('历史来源', '变更核对', *RESULTS)


def concrete(value):
    """Only reject missing evidence, not unknown causes or failure scenarios."""
    text = value.strip().rstrip('。.!！')
    return text not in {'', '-', '—', '无', '未知', '待核', '未验证', '待填写', '待补', '待核对',
                        '待核验', '待确认', '未确认', '无证据', '缺证', '未复现', '无异常', '正常',
                        '不适用', '无依据', '未实测', '未执行', '证据不足', '实际异常', '证据位置',
                        '适用依据', '触发条件', '排除正常设计的依据', '待复核', '待查', '待验证',
                        '未取得', '缺失', '具体出处', '要求原意', '具体动作', '待补证据', '未排除'}


def check_observation(ident, actual, expected):
    if (not concrete(actual) or not concrete(expected) or actual.strip() == expected.strip()
            or re.match(r'^(?:仅猜测|猜测|疑似|推测|可能存在|尚无证据|未观察到异常|无法确认是否|仅静态命中)', actual.strip())):
        raise ValueError(f'{ident} 缺可确认的异常或预期，请补判错依据，未证实的线索留待核验')
    if (not expected.startswith('明文要求｜') and re.fullmatch(
            r'(?:未做|未实现|未见|未增加|未使用|缺少|没有|无)(?:双端互斥锁?|互斥锁|实时刷新|防抖|轮询)[。！]?', actual)):
        raise ValueError(f'{ident} 仅缺某种实现不能确认异常，请核对明文要求或实际影响')


def check_target(ident, field, value):
    """Check proposed outcomes and advice only. Never rewrite observations or completed work."""
    if value.startswith('明文要求｜'):
        parts = value.split('｜')
        if len(parts) == 3 and all(concrete(v) for v in parts[1:]):
            return
        raise ValueError(f'{ident} {field} 请给出明文要求｜具体条款或项目约定出处｜要求原意')
    # An imperative to change implementation is different from reporting a measured outcome.
    if re.search(r'(?:^|[，。；：、｜\s])(?:研发|所有按钮)?(?:建议|必须|务必|强制|应当|应该|需要|请|统一|需|应)?'
                 r'(?:给所有按钮|所有按钮|全部按钮|统一|立即)?'
                 r'(?:加锁|重构|重写|改用|替换组件|更换组件|(?:增加|添加|新增|引入|实现|采用|使用|启用|设置|改成|改为|做|必须|强制)'
                 r'(?:双端互斥|互斥锁|分布式锁|轮询|(?:\s*\d+\s*(?:ms|毫秒)\s*)?防抖)|'
                 r'(?:每次操作|每一步|每帧)(?:都)?(?:必须|强制)(?:实时|立即)?(?:上传|同步))', value, re.I):
        raise ValueError(f'{ident} {field} 请写可观察的验收结果或有依据的排查线索，不指定实现方案。'
                         '确有强制技术约定时注明明文要求及出处')


def outcome(fields):
    """Classify explicit observations only. Missing items never imply a fix."""
    def evidence(key, options):
        value = fields.get(key, '')
        label, _, note = value.partition('｜')
        note = note.strip()
        if (label not in options or not note
                or note in {'无', '未知', '未验证', '待填写', '待核验', '未执行', '-', '通过'}
                or (label in ('已确认', '通过') and
                    note.startswith(('未执行', '未验证', '未确认', '无法复验', '待填写', '待核验', '待补')))
                or (label == '已确认' and note.startswith(('未修改', '无改动', '未找到对应改动')))):
            raise ValueError(f'{key} 须填写 {"或".join(options)}｜具体依据')
        return label

    if not re.fullmatch(r'\d{4}-\d\d-\d\d · .+ · BUG-\d{3,} · .+ · [0-9a-f]{12}', fields.get('历史来源', '')):
        raise ValueError('缺少有效的历史来源')
    change = evidence('变更核对', ('已确认', '未确认', '撤销误报'))
    results = [evidence(k, ('通过', '失败', '受阻')) for k in RESULTS]
    if change == '撤销误报':
        # A changed acceptance criterion requires a traceable human decision.
        _, *parts = (v.strip() for v in fields['变更核对'].split('｜'))
        placeholders = {'', '无', '-', '未知', '待填写', '待核对', '不适用', '人工确认人或角色',
                        '可追溯的确认来源', '现行验收依据和撤销理由'}
        if (len(parts) != 3 or parts[0].lower() in {'ai', 'codex', '自检工具', '自动判定'}
                or any(v in placeholders or v.startswith(('未确认', '待确认', '待补', '未取得'))
                       for v in parts)):
            raise ValueError('撤销误报须注明人工确认人、确认来源及现行验收依据与撤销理由')
        if (any(result != '通过' for result in results)
                or any(fields[k].partition('｜')[2].strip() in {'未通过', '失败', '受阻', '未复现', '待核对'}
                       for k in RESULTS)):
            raise ValueError('撤销误报须三项实测均通过，失败或受阻时按实际变更重新判定')
        if any(fields.get(k) != '未修改' for k in ('修复内容', '改动文件')):
            raise ValueError('撤销误报仅用于无需修改的历史问题，修复内容和改动文件均填未修改')
        return WITHDRAWN
    if '失败' in results:
        return OPEN
    if change == '未确认':
        return BLOCKED
    return CHANGED if '受阻' in results else FIXED

"""Evidence rules shared by the portable reporter and the offline weekly tool."""
import re

FIXED, CHANGED, OPEN, BLOCKED = '已修复并验证', '已改未验证', '待修复', '无法复验'
WITHDRAWN = '已撤销'
CLOSED = (FIXED, WITHDRAWN)
RESULTS = ('原触发实测', '正常对照实测', '相邻路径实测')
RECHECK = ('历史来源', '变更核对', *RESULTS)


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

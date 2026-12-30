"""Evidence rules shared by the portable reporter and the offline weekly tool."""
import re

FIXED, CHANGED, OPEN, BLOCKED = '已修复并验证', '已改未验证', '待修复', '无法复验'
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
    change = evidence('变更核对', ('已确认', '未确认'))
    results = [evidence(k, ('通过', '失败', '受阻')) for k in RESULTS]
    if '失败' in results:
        return OPEN
    if change == '未确认':
        return BLOCKED
    return CHANGED if '受阻' in results else FIXED

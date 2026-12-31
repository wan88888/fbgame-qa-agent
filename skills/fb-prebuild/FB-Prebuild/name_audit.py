"""Compare transcribed titles. The reviewer, not this module, reads each image."""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys

SECTION = '游戏名称一致性专项'
PRE, PACKED, HOST = '打包前', '封包后', '平台端'
PROMO = ('icon_1024_1024.png', 'icon_16_16.png', '主页封面图_1600_300.png', '主页封面图_820_312.png',
         '方图_1080_1080.png', '横图_1920_1080.png', '横幅图_1200_627.png', '竖图_1080_1920.png')
SLOTS = {
    PRE: ('正式名依据', '发布包名', 'HTML 标题', '启动图', '加载图', '首页 Logo', '分享图',
          '设置', '关于', '商店', '结算', '弹窗', '其他界面和素材', *PROMO),
    PACKED: ('上传 ZIP 文件名', '包内 HTML 标题', '包内素材', '设置分享', '结算分享'),
    HOST: ('Facebook 主页', '管理后台', '真实分享预览'),
}
HEADER = ['阶段', '位置', '文件或入口', '语言', '实际原文', '证据或缺口', 'F17', 'F18']
PENDING, EXTERNAL, NA, BLANK = '待核验', '外部待验', '不适用', '无字标'
NO_BLANK = {'正式名依据', '发布包名', '分享图', '上传 ZIP 文件名', '设置分享', '结算分享', *SLOTS[HOST]}
REQUIRED = {'正式名依据', '上传 ZIP 文件名', 'Facebook 主页', '管理后台'}


def cells(line):
    return [x.strip().replace(r'\|', '|') for x in re.split(r'(?<!\\)\|', line[1:-1])]


def read_table(body):
    result = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith('|'):
            if result and line:
                raise ValueError('名称专项表内有未识别行，请逐图填表')
            continue
        if not line.endswith('|'):
            raise ValueError('名称专项行缺少末尾竖线')
        if not re.fullmatch(r'[|: -]+', line):
            result.append(cells(line))
    return result


def table_line(values):
    return '| ' + ' | '.join(x.replace('|', r'\|') for x in values) + ' |'


def table(data):
    return '\n'.join([table_line(HEADER), '|' + '---|' * len(HEADER), *map(table_line, data)])


def template(stages):
    return table([stage, slot, '', '', EXTERNAL if stage == HOST else PENDING, '', '自动', '自动']
                 for stage in stages for slot in SLOTS[stage])


def evidence(text):
    return text.strip() not in ('', '-', '无', '未知', '通过', '已检查', '待填写', '待核对',
                                '未验证', '待补', '待验', NA, PENDING, EXTERNAL)


def audit(rows, title, stages=(PRE, PACKED, HOST), require_share=False):
    if not evidence(title) or title.strip() != title or not title.isprintable():
        raise ValueError('请核对正式游戏名')
    if not rows or rows[0] != HEADER:
        raise ValueError('请保留名称专项表头')
    missing = {(stage, slot) for stage in stages for slot in SLOTS[stage]}
    seen, failures, results = set(), set(), []
    totals = {stage: Counter() for stage in stages}
    for row in rows[1:]:
        if len(row) != len(HEADER):
            raise ValueError('名称专项列数错误，名称中的竖线须转义')
        stage, slot, item, lang, raw, note, _, _ = row
        key = stage, slot, item, lang
        if stage not in stages or slot not in SLOTS[stage] or key in seen:
            raise ValueError(f'名称专项位置错误或重复 {key}')
        seen.add(key)
        missing.discard((stage, slot))
        if not evidence(note):
            raise ValueError(f'{slot} 缺证据或缺口说明')
        if raw in (PENDING, EXTERNAL, NA):
            if raw == EXTERNAL and stage != HOST:
                raise ValueError(f'{slot} 不是平台端项目，请标待核验')
            if raw == NA and (slot in REQUIRED or (require_share and slot in ('分享图', '设置分享', '结算分享'))):
                raise ValueError(f'{slot} 不可标不适用')
            symbol = match = raw
        else:
            if not evidence(item) or not evidence(lang):
                raise ValueError(f'{slot} 须逐图填写文件或入口、语言')
            if raw == BLANK:
                symbol = NA
                match = '缺名' if slot in NO_BLANK else BLANK
            else:
                if not (raw.startswith('「') and raw.endswith('」') and raw[1:-1].strip()):
                    raise ValueError(f'{slot} 请用「」包住原文，缺名填无字标，未读填待核验')
                actual = raw[1:-1]
                symbol = '禁用符号' if '!' in actual or '！' in actual else '通过'
                if slot == '上传 ZIP 文件名':
                    if not item.lower().endswith('.zip') or not item[:-4].startswith(actual):
                        raise ValueError('上传 ZIP 文件名须与实读名称对应')
                    suffix = item[:-4][len(actual):]
                    if suffix and f'构建后缀「{suffix}」' not in note:
                        raise ValueError('请保留完整文件名，仅有依据的构建后缀可单列')
                    if '!' in item or '！' in item:
                        symbol = '禁用符号'
                match = '一致' if actual == title else '不一致'
            if symbol == '禁用符号':
                failures.add('F17')
            if match in ('不一致', '缺名'):
                failures.add('F18')
        totals[stage]['不通过' if symbol == '禁用符号' or match in ('不一致', '缺名') else match] += 1
        results.append(row[:6] + [symbol, match])
    if missing:
        raise ValueError('名称专项缺项 ' + '、'.join(sorted(slot for _, slot in missing)))
    summary = []
    for stage, counts in totals.items():
        summary.append(stage + '　' + '，'.join(f'{k} {n}' for k, n in counts.items()))
    counts = sum(totals.values(), Counter())
    verdict = '不通过' if failures else PENDING if counts[PENDING] else EXTERNAL if counts[EXTERNAL] else '通过'
    output = f'专项结论　{verdict}　正式游戏名「{title}」\n\n' + '\n\n'.join(summary) + '\n\n' + table(results)
    return output, failures, counts


def images(rows):
    # Only disclose identifiers to independent reviewers, never prior verdicts.
    return sorted([slot, item, lang] for stage, slot, item, lang, raw, *_ in rows[1:]
                  if stage == PRE and slot in ('启动图', '加载图', '首页 Logo', '分享图', *PROMO)
                  and raw not in (NA, PENDING, EXTERNAL))


def main():
    parser = argparse.ArgumentParser(description='仅核对打包前的逐图读名记录，不运行游戏或生成 ZIP')
    parser.add_argument('record', nargs='?', type=Path, help='打包前的 name-review.md')
    parser.add_argument('--title', help='已确认的正式游戏名')
    parser.add_argument('--require-share', action='store_true', help='完整 FB 制作必须核对分享图')
    parser.add_argument('--template', action='store_true', help='输出打包前空表')
    args = parser.parse_args()
    if args.template:
        print(template([PRE]))
        return 0
    if not args.record or not args.title:
        parser.error('请指定记录文件和 --title')
    try:
        rows = read_table(args.record.read_text(encoding='utf-8-sig'))
        output, failures, counts = audit(rows, args.title, [PRE], args.require_share)
        print(output)
        return 1 if failures else 2 if counts[PENDING] else 0
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

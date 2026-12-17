"""检查团队必检和历史拒审条目。只读，按 UTF-8 读取并统一换行符。"""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 仅在用户明确要求变更内部标准且核实逐项差异后，更新对应基准。
BASELINES = (
    ("团队提审前必检清单", "基础检查", "4b315d82583901635ba91f4b8b48bdd05b7080cce7aec24321a90ea13b9162d8"),
    ("团队历史回归检查", "团队真实案例", "1190729b2e3c6d90a889d7e05094e3072febb6e78bd7af85ef3efcf02155f594"),
)


def verify(checklist, template):
    errors = []
    for title, end, expected in BASELINES:
        start_marker, end_marker = f"\n## {title}\n", f"\n## {end}\n"
        if checklist.count(start_marker) != 1 or checklist.count(end_marker) != 1:
            errors.append(f"核对章节边界「{title}」与「{end}」")
            continue
        section = checklist.partition(start_marker)[2].partition(end_marker)[0]
        digest = hashlib.sha256(section.encode("utf-8")).hexdigest()
        if digest != expected:
            errors.append(f"「{title}」原文有变动，请逐项核实。当前 SHA-256 为 {digest}")

    for prefix, count in (("T", 15), ("H", 13)):
        ids = re.findall(rf"^\|\s*({prefix}\d+)\b", checklist, re.M)
        if ids != [f"{prefix}{i:02}" for i in range(1, count + 1)]:
            errors.append(f"检查 {prefix} 项的缺号、重号及顺序")

    names = re.findall(r"^\| (T\d+) \| ([^|\n]+?) \|", checklist, re.M)
    rows = [line for line in template.splitlines() if re.match(r"^\|\s*T\d+\b", line)]
    if rows != [f"| {key} | {name} | NOT TESTED | | |" for key, name in names]:
        errors.append("核对 ReviewChecklist 的 T 编号、名称、顺序及初始状态")
    return errors


if __name__ == "__main__":
    errors = verify(
        (ROOT / "references/GameTestingChecklist.md").read_text(encoding="utf-8"),
        (ROOT / "templates/ReviewChecklist.md").read_text(encoding="utf-8"),
    )
    if errors:
        raise SystemExit("\n".join(errors))
    print("T01–T15、H01–H13 原文和编号、必检模板校验通过。")

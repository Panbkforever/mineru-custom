"""TI 引脚名称中共享前缀的斜杠缩写还原，不增删数据行。"""

import re


def expand_ti_shared_prefix_name(value: str) -> list[str]:
    """将 HPDA/B/C 一类尾字母列表还原成完整名称，其他结构不处理。"""
    # 显式换行可能是独立名称或分组边界，不能在这里折叠后重新解释。
    text = str(value or "").strip()
    if "\n" in text or "\r" in text:
        return []
    parts = [part.strip() for part in re.split(r"[/／]", text)]
    if len(parts) < 2 or not all(re.fullmatch(r"[A-Z]", part) for part in parts[1:]):
        return []
    first = re.fullmatch(r"(?P<prefix>[A-Z][A-Z0-9_]*)(?P<letter>[A-Z])", parts[0])
    if first is None:
        return []
    prefix = first.group("prefix")
    return [parts[0], *(prefix + part for part in parts[1:])]


def repair_ti_shared_prefix_names(headers: list[str], rows: list[list[str]]) -> list[list[str]]:
    """仅在所有已识别编号列与名称数量一致时，还原原行的名称单元格。"""
    # 延迟导入统一编号拆分器，避免复制列表、范围规则及模块初始化循环。
    from extract.pin_package_extractor import split_pin_numbers, strip_numeric_header_footnotes

    normalized = [re.sub(r"\s+", " ", strip_numeric_header_footnotes(str(h))).strip().lower()
                  for h in headers]
    names = [i for i, h in enumerate(normalized)
             if re.search(r"\b(?:pin|ball|signal|terminal)\s+name\b", h)]
    numbers = [i for i, h in enumerate(normalized)
               if not re.search(r"\b(?:name|type|count|description)\b", h)
               and (h in {"pin", "pins", "ball", "balls", "terminal", "terminals"}
                    or re.search(r"\b(?:pin|ball|terminal)\s*(?:number\b|no\b|#)", h))]
    if len(names) != 1 or not numbers:
        return rows
    name_index = names[0]
    changed = False
    result = []
    for row in rows:
        if name_index >= len(row):
            result.append(row)
            continue
        expanded = expand_ti_shared_prefix_name(row[name_index])
        if not expanded or any(index >= len(row) or len(split_pin_numbers(row[index])) != len(expanded)
                               for index in numbers):
            result.append(row)
            continue
        fixed = list(row)
        fixed[name_index] = "/".join(expanded)
        result.append(fixed)
        changed = True
    return result if changed else rows

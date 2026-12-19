"""只修正常見且不會改變每週時段意思的寫法，其他規則交回完整解析器。"""

import re
import unicodedata

DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
DAY = "(?:" + "|".join(DAYS) + ")"
SELECTOR = rf"{DAY}(?:-{DAY})?"
CLOCK = r"(?:[01]?\d|2[0-3]):[0-5]\d"
SPAN = rf"{CLOCK}-(?:{CLOCK}|24:00)"
SLOTS = rf"{SPAN}(?:,{SPAN})*"
RULE = re.compile(rf"(?:({SELECTOR}(?:,{SELECTOR})*)\s*)?(off|{SLOTS})", re.ASCII)
PUNCTUATION = str.maketrans("–—−~、", "----,")


def days_in(selector):
    if not selector:
        return set(range(7))
    result = set()
    for piece in selector.split(","):
        first, _, last = piece.partition("-")
        i = DAYS.index(first)
        end = DAYS.index(last or first)
        result.update((i + n) % 7 for n in range((end - i) % 7 + 1))
    return result


def normalize(raw):
    """原時段未能解析時才試用。無法辨明、跨規則重疊或假日例外均回傳空字串。"""
    value = unicodedata.normalize("NFKC", raw).translate(PUNCTUATION).strip()
    if value in {"24小時營業", "全天24小時營業", "營業24小時"}:
        return "24/7"
    value = re.sub(r"\s*([,:;-])\s*", r"\1", value)
    value = re.sub(r"(?<=\d)\s+(?=\d{1,2}:\d{2}-)", ",", value)
    # 只有一週七天和國定假日共用同一組完整時段才可合併。
    if m := re.fullmatch(rf"(?:PH,Mo-Su|Mo-Su,PH) ({SLOTS})", value, re.ASCII):
        value = "Mo-Su " + m[1]
    if m := re.fullmatch(rf"Mo-Su ({SLOTS});PH \1", value, re.ASCII):
        value = "Mo-Su " + m[1]
    value = re.sub(rf"(?<=\d)(?:,|\s+)(?={DAY})", ";", value)
    used, overnight, result = set(), False, []
    for clause in value.split(";"):
        match = RULE.fullmatch(clause)
        if not match:
            return ""
        selector, slots = match.groups()
        days = days_in(selector)
        if used & days:
            return ""
        used.update(days)
        if slots != "off":
            spans = []
            previous = ""
            for span in slots.split(","):
                start, end = (s.zfill(5) for s in span.split("-"))
                if start == end or start < previous or overnight:
                    return ""
                overnight = end < start
                previous = end
                spans.append(start + "-" + end)
            slots = ",".join(spans)
        result.append((selector + " " if selector else "") + slots)
    # 跨日規則若和其他星期規則一起出現，分號可能改寫翌日營業時間。
    if overnight and len(result) > 1:
        return ""
    return "; ".join(result)

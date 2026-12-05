"""按画面文字实时定位按钮，替代固定坐标。

思路：截图 -> OCR 出全部文字框 -> 用关键词在框里找 -> 取框中心点击。
好处是窗口挪位置、换分辨率都不怕；代价是无文字的按钮（+、✕）得另想办法。

所有坐标都是「传入图片的像素坐标」，调用方负责换算回客户区。
"""
import re

# OCR 常见形近字错读，统一映射
_FIX = {
    "輪": "轮", "廓": "廓", "巳": "已", "己": "已", "儈": "价",
    "確": "确", "認": "认", "購": "购", "準": "准", "備": "备",
    "結": "结", "算": "算", "下": "下", "歩": "步", "一": "一",
    "匹": "匹", "配": "配", "級": "级", "級": "级",
}

_PUNCT = re.compile(r"[\s\u3000·•.,，。:：;；!！?？'\"“”‘’()（）\[\]【】<>《》/\\|_\-—~`^*#@$%&+=]+")


def norm(s):
    s = s or ""
    for a, b in _FIX.items():
        s = s.replace(a, b)
    return _PUNCT.sub("", s)


def scan(img, ocr):
    """OCR 全图，返回 [{'text','box','cx','cy','score'}]。"""
    res, _ = ocr(img)
    out = []
    for item in res or []:
        box = item[0]
        text = item[1]
        score = float(item[2]) if len(item) > 2 else 0.0
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        out.append({
            "text": text,
            "norm": norm(text),
            "box": (int(x0), int(y0), int(x1), int(y1)),
            "cx": int((x0 + x1) / 2),
            "cy": int((y0 + y1) / 2),
            "score": score,
        })
    return out


def scan_region(img, ocr, region):
    """只 OCR 指定区域，坐标偏回原图。用来扫按钮条，比整帧快好几倍。"""
    x0, y0, x1, y1 = region
    crop = img.crop((x0, y0, x1, y1))
    boxes = scan(crop, ocr)
    for b in boxes:
        b["cx"] += x0
        b["cy"] += y0
        bx0, by0, bx1, by1 = b["box"]
        b["box"] = (bx0 + x0, by0 + y0, bx1 + x0, by1 + y0)
    return boxes


def _in_region(b, region):
    if not region:
        return True
    x0, y0, x1, y1 = region
    return x0 <= b["cx"] <= x1 and y0 <= b["cy"] <= y1


def find(boxes, want, region=None, min_score=0.5, exact_first=True):
    """在文字框里找 want（字符串或字符串列表）。

    优先整串相等，其次互相包含，最后按相同字符占比兜底。
    返回命中的框，没有就 None。
    """
    wants = [want] if isinstance(want, str) else list(want)
    wants = [norm(w) for w in wants if w]
    if not wants:
        return None
    pool = [b for b in boxes if _in_region(b, region) and b["score"] >= min_score
            and b["norm"]]
    if not pool:
        return None

    if exact_first:
        for w in wants:
            for b in pool:
                if b["norm"] == w:
                    return b

    for w in wants:
        for b in pool:
            if w in b["norm"] or b["norm"] in w:
                return b

    best, best_r = None, 0.0
    for w in wants:
        ws = set(w)
        for b in pool:
            bs = set(b["norm"])
            r = len(ws & bs) / float(len(ws | bs) or 1)
            if r > best_r:
                best, best_r = b, r
    if best is not None and best_r >= 0.6:
        return best
    return None


def find_all(boxes, want, region=None, min_score=0.5, exact=False):
    """找全部命中。exact=True 时要求整串相等（按钮文字必须用它，
    否则「线索购买」这种标题会把「购买」也匹配进来）。"""
    wants = [want] if isinstance(want, str) else list(want)
    wants = [norm(w) for w in wants if w]
    out = []
    for b in boxes:
        if not _in_region(b, region) or b["score"] < min_score or not b["norm"]:
            continue
        for w in wants:
            if not w:
                continue
            if (b["norm"] == w) if exact else (w in b["norm"] or b["norm"] in w):
                out.append(b)
                break
    return out


def dump(boxes, path):
    lines = []
    for b in sorted(boxes, key=lambda x: (x["cy"], x["cx"])):
        lines.append("%-28s %s  score=%.2f" % (b["text"][:28], b["box"], b["score"]))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path

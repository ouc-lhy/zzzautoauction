"""环境自检：不碰游戏、不点击，只确认这套代码在本机能跑起来。

    python tools/doctor.py            全部检查
    python tools/doctor.py --no-ocr   跳过 OCR 启动（省十几秒）

拉下来先跑这个。任何一步 FAIL 都会给出对应的修法。
"""
import argparse
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

MODULES = [
    ("numpy", "numpy"),
    ("PIL", "pillow"),
    ("mss", "mss"),
    ("yaml", "pyyaml"),
    ("shapely", "shapely"),
    ("pyclipper", "pyclipper"),
    ("cv2", "opencv-python"),
    ("onnxruntime", "onnxruntime"),
    ("rapidocr_onnxruntime", "rapidocr-onnxruntime"),
]

REF = ["build_config", "packed_assets", "tier_rules", "vision", "strategy", "advisor"]

results = []


def rec(ok, name, msg=""):
    results.append((ok, name, msg))
    print("  [%s] %-22s %s" % ("PASS" if ok else "FAIL", name, msg))


def check_python():
    print("\n== Python ==")
    v = sys.version_info
    ok = (v.major, v.minor) == (3, 12)
    rec(ok, "version", "%d.%d.%d  %s" % (v.major, v.minor, v.micro, sys.executable))
    if not ok:
        print("        _ref/*.code 是 Python 3.12 的字节码，marshal 在别的版本上"
              "会直接拒绝加载。换 3.12 解释器重跑。")


def check_deps():
    print("\n== 依赖 ==")
    for mod, pkg in MODULES:
        try:
            m = __import__(mod)
            ver = getattr(m, "__version__", "")
            rec(True, mod, ver)
        except Exception as exc:
            rec(False, mod, "%r   -> pip install %s" % (exc, pkg))


def check_ref():
    print("\n== 参考字节码 _ref/ ==")
    from zzz import refmods
    for name in REF:
        path = os.path.join(refmods.REF_DIR, name + ".code")
        if not os.path.exists(path):
            rec(False, name, "缺文件 %s" % path)
            continue
        try:
            import marshal
            code = marshal.loads(open(path, "rb").read())
            rec(True, name, "%d bytes" % os.path.getsize(path))
        except Exception as exc:
            rec(False, name, "%r" % (exc,))

    print("\n== 加载模块 ==")
    try:
        mods = refmods.load_all()
        for name in refmods.LOAD_ORDER:
            rec(True, name, "attrs=%d" % len(dir(mods[name])))
    except Exception as exc:
        rec(False, "load_all", "%r" % (exc,))
        traceback.print_exc()
        return None
    return mods


def check_ocr(mods):
    print("\n== OCR ==")
    try:
        from PIL import Image, ImageDraw
        from rapidocr_onnxruntime import RapidOCR

        ocr = RapidOCR(det_limit_side_len=960, det_limit_type="max", use_cls=False)
        # 造一张带明确文字的小图，不依赖任何截图资源
        img = Image.new("RGB", (640, 160), (18, 20, 24))
        ImageDraw.Draw(img).text((30, 60), "MATCH 12345", fill=(255, 255, 255))
        res, _ = ocr(img)
        texts = [r[1] for r in (res or [])]
        rec(bool(texts), "inference", "识别到 %r" % (texts,))
    except Exception as exc:
        rec(False, "inference", "%r" % (exc,))
        traceback.print_exc()

    if not mods:
        return
    print("\n== vision / strategy ==")
    try:
        eng = mods["strategy"].ValuationEngine()
        rec(True, "ValuationEngine", type(eng).__name__)
    except Exception as exc:
        rec(False, "ValuationEngine", "%r" % (exc,))
    try:
        cfg = mods["build_config"]
        rec(True, "build_config",
            "MID_MIYABI_ONLY=%r" % getattr(cfg, "MID_MIYABI_ONLY", "?"))
    except Exception as exc:
        rec(False, "build_config", "%r" % (exc,))


def check_window():
    print("\n== 游戏窗口 ==")
    try:
        from zzz import geom, win
        w = win.find_window()
        if not w:
            rec(False, "find_window", "没找到。启动游戏并保持窗口化（不是全屏）")
            return
        rec(True, w["title"], "客户区 %dx%d" % (w["w"], w["h"]))
        print("        " + geom.describe(w["w"], w["h"]))
        if not geom.aspect_ok(w["w"], w["h"]):
            print("        宽高比 %.3f 偏离 16:9，画面会被居中裁掉一部分，"
                  "靠边的按钮可能点偏" % (w["w"] / float(w["h"])))
    except Exception as exc:
        rec(False, "find_window", "%r" % (exc,))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ocr", action="store_true", help="跳过 OCR 推理")
    ap.add_argument("--no-window", action="store_true", help="跳过游戏窗口检查")
    a = ap.parse_args()

    print("工程根目录 %s" % ROOT)
    check_python()
    check_deps()
    mods = check_ref()
    if not a.no_ocr:
        check_ocr(mods)
    if not a.no_window:
        check_window()

    bad = [n for ok, n, _ in results if not ok]
    print("\n" + "-" * 56)
    if bad:
        print("有 %d 项没通过: %s" % (len(bad), ", ".join(bad)))
        return 1
    print("全部通过。可以直接 run.bat")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

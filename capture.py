"""采集界面：自动往下点，每出现一个新阶段就把画面存下来。

用法：
    python capture.py            自动点文字按钮，跑 240 秒
    python capture.py --dry      只看不点
    python capture.py --seconds 600 --outdir screens

出来的图在 screens/ 下，每个阶段一张 <stage>.png，附同名 .ocr.txt 是识别到的全部文字框。
"""
import argparse
import ctypes
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

from zzz import config, runner  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=240)
    ap.add_argument("--outdir", default=os.path.join(ROOT, "screens"))
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--allow-money", action="store_true",
                    help="允许买线索/出价（默认只采集，不花钱）")
    ap.add_argument("--no-overlay", dest="overlay", action="store_false",
                    help="不显示运行时信息窗（默认显示）")
    args = ap.parse_args()

    r = runner.Runner(capture_dir=args.outdir, dry_run=args.dry,
                      no_money=not args.allow_money, overlay_ui=args.overlay)
    print("界面存到 %s" % args.outdir)
    print("日志 %s" % config.LOG_DIR)
    r.run(seconds=args.seconds)


if __name__ == "__main__":
    main()

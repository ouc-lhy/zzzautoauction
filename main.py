import argparse
import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 必须在任何窗口/截屏调用之前设为 per-monitor DPI aware。
# 系统缩放不是 100% 时，DPI unaware 进程拿到的客户区是缩放后的逻辑尺寸
# （2124x1188 会变成 1416x792），而 mss 抓的是物理像素，两边对不上。
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

from zzz import runner  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="绝区零拍卖小游戏全自动执行器")
    ap.add_argument("--live", action="store_true",
                    help="真正发送点击。不加这个参数只演练，日志里能看到每一步计划")
    ap.add_argument("--matches", type=int, default=None,
                    help="跑满多少局自动退出（默认不限，一直跑）")
    ap.add_argument("--no-overlay", dest="overlay", action="store_false",
                    help="不显示运行时信息窗（默认显示）")
    a = ap.parse_args()
    r = runner.Runner(dry_run=not a.live, overlay_ui=a.overlay)
    print("模式: %s" % ("实弹" if a.live else "演练（不点击）"))
    r.run(a.matches)


if __name__ == "__main__":
    main()

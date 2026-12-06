"""几何换算自检：确认各客户区尺寸都能正确映射到 1920x1080 识别空间。

    python tools/geom_check.py            检查默认尺寸组
    python tools/geom_check.py 1920 1080  只检查指定尺寸

退出码 0 表示全部通过。改截图 / 点击 / 标定相关代码后跑一次。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from zzz import geom

TARGETS = [(1920, 1080), (2124, 1188)]
EXTRA = [(1600, 900), (2560, 1440), (3840, 2160), (1920, 1200)]

POINTS = [(0, 0), (1919, 1079), (960, 540), (1560, 930),
          (300, 700), (1200, 620), (1700, 1000), (960, 1010)]

# 1920 空间的像素误差上限。缩放 1.1 时取整会带来不到 1 px 的偏差
MAX_ERR = 1.5

FAIL = []


def check(w, h):
    crop = geom.fit_crop(w, h)
    x0, y0, cw, ch = crop
    print("%dx%d  宽高比 %.5f  裁剪 %dx%d@(%d,%d)  缩放 %.4f"
          % (w, h, w / float(h), cw, ch, x0, y0, cw / float(geom.BASE_W)))

    worst_rt = 0.0
    worst_click = 0.0
    for p in POINTS:
        c = geom.to_client(p, crop)
        ci = (int(c[0]), int(c[1]))
        b = geom.to_base(ci, crop)
        worst_rt = max(worst_rt, abs(b[0] - p[0]), abs(b[1] - p[1]))

        # 标定写入后再被运行时点击，应落回原来的客户区像素
        stored = [int(round(v)) for v in geom.to_base(ci, crop)]
        back = geom.to_client(stored, crop)
        worst_click = max(worst_click, abs(back[0] - c[0]), abs(back[1] - c[1]))

    print("  回推误差 %.3f px  标定->点击偏差 %.3f px" % (worst_rt, worst_click))
    if worst_rt > MAX_ERR:
        FAIL.append("%dx%d 回推误差 %.3f 超过 %.1f" % (w, h, worst_rt, MAX_ERR))
    if worst_click > MAX_ERR:
        FAIL.append("%dx%d 标定->点击偏差 %.3f 超过 %.1f"
                    % (w, h, worst_click, MAX_ERR))
    if not geom.aspect_ok(w, h):
        print("  提示：宽高比偏离 16:9，画面会被裁掉一部分")
    print()


def main():
    args = sys.argv[1:]
    if len(args) == 2 and all(a.isdigit() for a in args):
        sizes = [(int(args[0]), int(args[1]))]
    else:
        sizes = TARGETS + EXTRA

    for w, h in sizes:
        check(w, h)

    # 同一份标定跨尺寸复用
    print("跨尺寸复用同一份标定：")
    crop_a = geom.fit_crop(1920, 1080)
    crop_b = geom.fit_crop(2124, 1188)
    for p in POINTS[:4]:
        ca = geom.to_client(p, crop_a)
        stored = [int(round(v)) for v in geom.to_base(
            (int(round(ca[0])), int(round(ca[1]))), crop_a)]
        cb = geom.to_client(stored, crop_b)
        back = geom.to_base((int(round(cb[0])), int(round(cb[1]))), crop_b)
        err = max(abs(back[0] - p[0]), abs(back[1] - p[1]))
        print("  %s -> 存 %s -> 2124 客户区 (%d,%d) -> 回推 (%.2f,%.2f) 误差 %.2f"
              % (p, stored, int(round(cb[0])), int(round(cb[1])),
                 back[0], back[1], err))
        if err > MAX_ERR:
            FAIL.append("跨尺寸 %s 误差 %.2f" % (p, err))

    print()
    if FAIL:
        print("FAIL")
        for f in FAIL:
            print("  " + f)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""坐标标定：把鼠标移到按钮上按 F8 记录，按 Esc 跳过当前项，Ctrl+C 保存退出。

记录的是 1920x1080 空间坐标，跟客户区实际尺寸无关：在 1920x1080 和
2124x1188 上标出来的值可以直接互换，换分辨率不用重标。

这些按钮分散在 9 个不同界面上，一局里挨个出现，所以标定要分次做：
开着本脚本，游戏走到哪个界面就记哪个。已经记过的项默认自动跳过。

    python calibrate.py --list              查看哪些还没标
    python calibrate.py                     标全部未标项
    python calibrate.py --group 竞拍线索    只标这一组
    python calibrate.py --only btn_match    只标一项
    python calibrate.py --redo              全部重标（覆盖已有）
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zzz import act, config, geom, win

VK_F8 = 0x77
VK_ESC = 0x1B

# 界面 -> 该界面上要标的坐标。顺序就是游戏里出现的先后顺序。
GROUPS = [
    ("大厅", ["btn_match"]),
    ("匹配成功", ["btn_ready"]),
    ("环节弹窗", ["popup_blank"]),
    ("公共线索", ["btn_sync_clue"]),
    ("线索记录", ["btn_close_log"]),
    ("买线索", ["btn_buy"]),
    ("竞拍线索", ["bid_plus", "bid_minus", "btn_clue_bid"]),
    ("最终出价", ["btn_final_bid"]),
    ("结算", ["btn_next"]),
]

# 标了也暂时用不上的项（按 Esc 跳过即可）
OPTIONAL = {
    "bid_minus": "当前只用「+」上台阶进，留作备用",
    "bid_value": "出价数字由 vision 直接读，不需要标",
}


def wait_key(vk):
    while not act.is_key_down(vk):
        time.sleep(0.02)
    while act.is_key_down(vk):
        time.sleep(0.02)


def pick_groups(args):
    if args.only:
        want = [k.strip() for k in args.only.split(",") if k.strip()]
        return [("指定项", want)]
    if args.group:
        for name, keys in GROUPS:
            if name == args.group:
                return [(name, keys)]
        raise SystemExit("没有这个分组：%s\n可用：%s"
                         % (args.group, "、".join(n for n, _ in GROUPS)))
    return GROUPS


def cmd_list(coords):
    print("1920x1080 空间坐标已存 %s\n" % config.COORD_PATH)
    for name, keys in GROUPS:
        print("[%s]" % name)
        for k in keys:
            v = coords.get(k)
            mark = "✓ %s" % (v,) if v else "✗ 未标"
            opt = "  (%s)" % OPTIONAL[k] if k in OPTIONAL else ""
            print("   %-14s %-18s %s%s" % (k, config.COORD_KEYS.get(k, ""), mark, opt))
        print()


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--list", action="store_true", help="只列出标定状态")
    ap.add_argument("--group", help="只标某一组（按界面名）")
    ap.add_argument("--only", help="只标指定键，逗号分隔")
    ap.add_argument("--redo", action="store_true", help="已标过的也重新标")
    args = ap.parse_args()

    coords = config.load_coords()
    if args.list:
        cmd_list(coords)
        return

    w = win.find_window()
    if not w:
        print("没找到游戏窗口。先启动游戏，切到无边框窗口模式")
        return
    ox, oy = win.client_origin(w["hwnd"])
    crop = geom.fit_crop(w["w"], w["h"])
    print("窗口 %s  客户区 %dx%d  原点(%d,%d)" % (w["title"], w["w"], w["h"], ox, oy))
    print("  " + geom.describe(w["w"], w["h"]))
    if not geom.aspect_ok(w["w"], w["h"]):
        print("⚠ 客户区宽高比 %.3f 偏离 16:9，画面会被居中裁掉一部分，"
              "靠边的按钮可能标不到" % (w["w"] / float(w["h"])))
    print("把鼠标移到目标按钮上按 F8；按 Esc 跳过当前项；Ctrl+C 保存退出\n")

    todo = []
    for name, keys in pick_groups(args):
        for k in keys:
            if not args.redo and coords.get(k):
                continue
            todo.append((name, k))

    if not todo:
        print("要标的都标完了。要重标加 --redo")
        return

    print("本次待标 %d 项：%s\n" % (len(todo), ", ".join(k for _, k in todo)))

    try:
        last = None
        for name, key in todo:
            if name != last:
                print("== %s ==" % name)
                last = name
            old = coords.get(key)
            desc = config.COORD_KEYS.get(key, "")
            opt = "   [可选: %s]" % OPTIONAL[key] if key in OPTIONAL else ""
            print("[%s] %s%s%s" % (key, desc, "  当前 %s" % (old,) if old else "", opt))
            print("   移到按钮上按 F8")
            done = False
            while not done:
                if act.is_key_down(VK_F8):
                    sx, sy = act.cursor_pos()
                    # 光标是屏幕坐标，先减客户区原点得到客户区像素，
                    # 再换算到 1920 空间，跟运行时 _to_client 走同一套参数
                    bx, by = geom.to_base((sx - ox, sy - oy), crop)
                    coords[key] = [int(round(bx)), int(round(by))]
                    print("   记录 %s = %s" % (key, coords[key]))
                    wait_key(VK_F8)
                    config.save_coords(coords)   # 每记一项就落盘，中途崩了不丢
                    done = True
                elif act.is_key_down(VK_ESC):
                    print("   跳过")
                    wait_key(VK_ESC)
                    done = True
                time.sleep(0.02)
            print()
    except KeyboardInterrupt:
        print("\n中断")

    config.save_coords(coords)
    print("已保存 %s" % config.COORD_PATH)
    cmd_list(coords)


if __name__ == "__main__":
    main()

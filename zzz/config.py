import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COORD_PATH = os.path.join(ROOT, "coords.json")
LOG_DIR = os.path.join(ROOT, "logs")

DEFAULT_TIMING = {
    # 主循环每帧间隔（秒）。vision 本身要跑 OCR，一帧 300~600ms 很正常
    "tick": 0.30,
    # 单阶段停留超过这个时间判定卡死
    "stage_timeout": 50.0,
    # 点完一次等画面刷新
    "click_settle": 0.18,
    # 同一个动作最多连做几次
    "max_retry": 3,
    # 出价每次步进之间的间隔
    "bid_step_pause": 0.07,
    # 单局亏损超过这个数就停机（丁尼）
    "loss_limit": 1_500_000,
    # 连续多少局无收益后停机
    "idle_matches_limit": 6,
    # True 时只打印计划动作，不真正点击
    "dry_run": True,
}

# 键名 -> 说明。坐标是 1920x1080 识别空间的像素，由 calibrate.py 生成。
# 客户区实际是 1920x1080 还是 2124x1188 都不影响这里，运行时按比例反算。
COORD_KEYS = {
    "btn_match": "大厅「匹配」按钮",
    "btn_ready": "匹配成功弹窗「准备」",
    "popup_blank": "环节弹窗的空白安全点（点一下关闭）",
    "btn_sync_clue": "公共线索「已有线索」",
    "btn_close_log": "线索记录面板「✕」",
    "btn_buy": "买线索的「购买」",
    "btn_clue_bid": "竞拍线索的出价确认",
    "btn_final_bid": "最终出价的确认",
    "btn_next": "结算「下一步」",
    "bid_plus": "出价「+」步进按钮",
    "bid_minus": "出价「−」步进按钮",
    "bid_value": "当前出价数字显示区（只用于校验，不点击）",
}


def load_coords():
    if not os.path.exists(COORD_PATH):
        return {}
    with open(COORD_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_coords(coords):
    with open(COORD_PATH, "w", encoding="utf-8") as f:
        json.dump(coords, f, ensure_ascii=False, indent=2)


def load_timing():
    t = dict(DEFAULT_TIMING)
    p = os.path.join(ROOT, "timing.json")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            t.update(json.load(f))
    return t


def require(coords, *keys):
    miss = [k for k in keys if k not in coords]
    if miss:
        raise RuntimeError(
            "coords.json 缺少坐标 %s，先跑 calibrate.py 标定" % ",".join(miss)
        )
    return [tuple(coords[k]) for k in keys]

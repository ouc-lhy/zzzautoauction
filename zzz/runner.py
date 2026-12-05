"""主循环：截屏 -> 识别 -> 定位 -> 复核 -> 点击。

识别和估值复用原程序（vision / strategy）。按钮位置全部实时从画面文字求：
- 文字按钮（匹配/准备/竞价/确认出价…）按字找
- 并排的三个按钮（购买 x3、竞价 x3）按 y 排序取第 N 个
- 每次点击前用新抓的一帧在目标周围小范围复核，画面已经翻页就不点

复核这一步是必须的：整帧 OCR 要 3 秒左右，坐标是旧帧算出来的，
中间界面可能已经翻页，盲点就会落到别的东西上（比如藏品格子）。
"""
import os
import re
import time

from . import act, config, guard, locate, overlay, refmods, win

IDLE_STAGES = {"matching"}

_MONEY = re.compile(r"([\d,]+(?:\.\d+)?)\s*(万)?")
_STEP = re.compile(r"^([+\-])\s*([\d,]+(?:\.\d+)?)\s*(万)?$")
_OPTION = re.compile(r"选项\s*(\d)")
_CAP = re.compile(r"上限\s*([\d,]+(?:\.\d+)?)\s*(万)?")
_FOLLOW = re.compile(r"可跟到\s*([\d,]+(?:\.\d+)?)\s*(万)?")


def _num(s):
    try:
        return float((s or "").replace(",", ""))
    except ValueError:
        return 0.0


def parse_wan(text):
    for m in _MONEY.finditer(text or ""):
        v = _num(m.group(1))
        if v <= 0:
            continue
        if m.group(2):
            v *= 10000
        if v >= 1000:
            return int(v)
    return None


def parse_buy_slot(adv):
    blob = "%s %s" % (adv.get("headline") or "", adv.get("detail") or "")
    slot = None
    m = re.search(r"第\s*(\d+)\s*条", blob)
    if m:
        slot = int(m.group(1))
    price = None
    m = re.search(r"[(（]\s*([\d,]+)\s*[)）]", blob)
    if m:
        price = int(m.group(1).replace(",", ""))
    return slot, price


def parse_option(adv):
    """线索拍卖：「🔨 选 选项2 -> 上限9800」-> (2, 9800)"""
    blob = "%s %s" % (adv.get("headline") or "", adv.get("detail") or "")
    m = _OPTION.search(blob)
    slot = int(m.group(1)) if m else None
    cap = None
    m = _CAP.search(blob)
    if m:
        cap = int(_num(m.group(1)) * (10000 if m.group(2) else 1))
    return slot, cap


def parse_final_target(adv):
    """最终拍卖：「✅ 可跟到 25万 (上限 100万)」-> 250000"""
    blob = "%s %s" % (adv.get("headline") or "", adv.get("detail") or "")
    m = _FOLLOW.search(blob)
    if m:
        return int(_num(m.group(1)) * (10000 if m.group(2) else 1))
    m = _CAP.search(blob)
    if m:
        return int(_num(m.group(1)) * (10000 if m.group(2) else 1))
    return None


def _clue_texts(state):
    out = []
    for c in state.get("clues") or []:
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, dict) and c.get("text"):
            out.append(str(c["text"]))
    return out


class _CachedOCR:
    """同一帧只真正跑一次 OCR。

    vision.parse_screen 与 locate.scan 用的是同一张图，前者的结果埋在
    内部不外传，所以这里按图像内容缓存，两次调用只算一遍。
    """

    def __init__(self, engine):
        self._eng = engine
        self._key = None
        self._res = None

    def __call__(self, img):
        k = hash(img.tobytes())
        if k != self._key:
            self._res = self._eng(img)
            self._key = k
        return self._res


class Runner:
    CONFIRM_WORDS = ["确认出价", "确认", "确定"]
    CLOSE_WORDS = ["×", "✕", "X", "关闭"]

    # 这三个界面只有一个目标按钮，位置不随对局变化，实测坐标写死。
    # 走快路径时不再额外跑一次整帧 OCR，能省三秒左右。
    FAST_XY = {
        "btn_match": (1736, 1029),
        "btn_ready": (1132, 792),
        "btn_next": (962, 885),
    }
    FAST_STAGES = {"match_found", "settle"}
    # 各阶段的卡死阈值。出价回合要等其他玩家轮流加价，50 秒不够；
    # 大厅和结算不该停太久，超过就该重排。
    STAGE_TIMEOUT = {
        "final_bid": 240.0,
        "clue_bid": 120.0,
        "buy": 90.0,
        "matching": 120.0,
        "match_found": 25.0,
        "lobby": 90.0,
        "settle": 60.0,
    }
    # 大厅右下角那条按钮带。只扫这一条就能看出按钮是「匹配」还是「取消匹配」。
    CORNER = (1560, 930, 1920, 1080)
    # 信息窗没拿到建议时显示的中文阶段名
    STAGE_CN = {
        "lobby": "大厅", "matching": "排队中", "match_found": "准备",
        "stage_popup": "回合提示", "public": "公共线索", "clue_log": "线索记录",
        "buy": "买线索", "clue_bid": "线索拍卖", "rush": "抢拍",
        "final_bid": "最终拍卖", "settle": "结算", "other": "未知界面",
    }

    def __init__(self, timing=None, coords=None, dry_run=None, capture_dir=None,
                 no_money=False, overlay_ui=False):
        self.t = config.load_timing()
        if timing:
            self.t.update(timing)
        self.dry_run = self.t["dry_run"] if dry_run is None else dry_run
        self.capture_dir = capture_dir
        self.no_money = no_money
        self.ui = overlay.Overlay() if overlay_ui else None
        self.g = guard.Guard(self.t, config.LOG_DIR)
        self.mods = refmods.load_all()
        self.vision = self.mods["vision"]
        self.eng = self.mods["strategy"].ValuationEngine()
        self._ocr = None
        self.win = None
        self.origin = (0, 0)
        self._crop = (0, 0, 1920, 1080)
        self._boxes = None
        self._boxes_key = None
        self._fast_miss = 0
        # 场次只在大厅那一帧能被识别出来，进局后 vision 会给 None。
        # 这里记下来，之后每帧补回去，否则估值引擎会按线索单价乱猜。
        self._tier = None
        self._last_stage = None
        self._seen = set()
        self.matches = 0
        self._settled = False
        self._paused_shown = False
        self._last_find = 0.0
        if capture_dir:
            os.makedirs(capture_dir, exist_ok=True)

    # ---------- 基础 ----------

    def _ocr_engine(self):
        if self._ocr is None:
            from rapidocr_onnxruntime import RapidOCR

            # 检测模型默认按短边放大到 736，宽横条会被撑到六千像素，
            # 单次推理从 2.5s 涨到 7s。改成按长边限制、关掉方向分类，
            # 阶段判定结果与默认参数逐帧一致，耗时降到三分之一。
            self._ocr = _CachedOCR(RapidOCR(
                det_limit_side_len=960, det_limit_type="max", use_cls=False))
        return self._ocr

    def _attach(self):
        w = win.find_window()
        if not w:
            raise RuntimeError("没找到绝区零窗口，先启动游戏并切到窗口化")
        self.win = w
        self.origin = win.client_origin(w["hwnd"])
        if self.ui:
            self.ui.place_clear(self.origin, w["w"], w["h"])
        self.g.log(ev="attach", title=w["title"], size=(w["w"], w["h"]),
                   on_top=w.get("on_top"))
        return w

    def _reattach(self, force=False):
        """重新找窗口。长跑中窗口被关掉/最小化时不抛异常，交给下一帧重试。

        信息窗位置只在第一次 attach 时摆一次，之后卡死恢复不重置，
        否则你把窗拖到顺手的位置，一卡死就被搬回去。
        两秒内只查一次：丢焦点是每帧都会发生的事，不节流会把日志刷满。
        """
        now = time.time()
        if not force and now - self._last_find < 2.0:
            return self.win is not None
        self._last_find = now
        w = win.find_window()
        if not w:
            self.g.log(ev="no_window")
            return False
        first = self.win is None
        self.win = w
        self.origin = win.client_origin(w["hwnd"])
        if first:
            self.g.log(ev="attach", title=w["title"], size=(w["w"], w["h"]),
                       on_top=w.get("on_top"))
            if self.ui:
                self.ui.place_clear(self.origin, w["w"], w["h"])
        return True

    def _frame(self):
        """抓一帧并归一到 1920x1080，同时记下裁切参数供反算。"""
        raw = win.grab(self.win)
        W, H = raw.size
        tw = int(round(H * 16 / 9.0))
        if tw <= W:
            x0, y0, cw, ch = (W - tw) // 2, 0, tw, H
        else:
            th = int(round(W * 9 / 16.0))
            x0, y0, cw, ch = 0, (H - th) // 2, W, th
        self._crop = (x0, y0, cw, ch)
        img = raw.crop((x0, y0, x0 + cw, y0 + ch)).resize((1920, 1080), 1)
        # 信息窗是置顶的，会被一起截进来；先涂掉再去识别
        if self.ui:
            self.ui.mask(img, self.origin, self._crop)
        return raw, img

    def _to_client(self, p1920):
        x0, y0, cw, ch = self._crop
        return (x0 + p1920[0] * cw / 1920.0, y0 + p1920[1] * ch / 1080.0)

    def _scan(self, img, stage):
        """按图像内容缓存扫描结果。OCR 已被 _CachedOCR 算过，这里几乎是空转，
        所以可以直接用当前帧的框，不必担心拿到旧帧的坐标。"""
        k = hash(img.tobytes())
        if self._boxes is None or self._boxes_key != k:
            self._boxes = locate.scan(img, self._ocr_engine())
            self._boxes_key = k
            self.g.log(ev="scan", stage=stage, n=len(self._boxes))
        return self._boxes

    def _scan_corner(self, img):
        """只扫右下角按钮带，够判断「匹配」还是「取消匹配」。"""
        return locate.scan_region(img, self._ocr_engine(), self.CORNER)

    def _one(self, boxes, words, region=None):
        b = locate.find(boxes, words, region=region, min_score=0.45)
        return (b["cx"], b["cy"]) if b else None

    def _many(self, boxes, word, region=None):
        """同一按钮文字的多个命中，按 y 从上到下。按钮必须精确匹配。"""
        return sorted(locate.find_all(boxes, word, region=region,
                                      min_score=0.45, exact=True),
                      key=lambda b: b["cy"])

    def _step_buttons(self, boxes):
        """解析界面上所有 `+250,000` / `-250,000` 这类档位按钮。

        步长随场次变：大众场 25 万，新贵场 50 万，大步长 100 万。
        按钮文字自带金额，读它就不用把档位写进代码。
        """
        out = []
        for b in boxes:
            t = (b["text"] or "").replace(" ", "").replace("，", ",")
            m = _STEP.match(t)
            if not m:
                continue
            v = _num(m.group(2))
            if m.group(3):
                v *= 10000
            if v <= 0:
                continue
            out.append((m.group(1), int(v), b))
        return out

    # ---------- 复核 + 点击 ----------

    def _still_there(self, p1920, words, tol=100):
        """用刚抓的一帧，在目标附近小范围 OCR，确认按钮还在。"""
        raw = win.grab(self.win)
        x0, y0, cw, ch = self._crop
        sx, sy = cw / 1920.0, ch / 1080.0
        bx0 = int(x0 + (p1920[0] - tol) * sx)
        bx1 = int(x0 + (p1920[0] + tol) * sx)
        by0 = int(y0 + (p1920[1] - tol * 0.55) * sy)
        by1 = int(y0 + (p1920[1] + tol * 0.55) * sy)
        bx0, by0 = max(0, bx0), max(0, by0)
        bx1, by1 = min(raw.width, bx1), min(raw.height, by1)
        if bx1 - bx0 < 20 or by1 - by0 < 12:
            return False
        crop = raw.crop((bx0, by0, bx1, by1))
        crop = crop.resize((crop.width * 2, crop.height * 2), 1)
        res, _ = self._ocr_engine()(crop)
        blob = "".join(locate.norm(r[1]) for r in (res or []))
        for w in words:
            if locate.norm(w) and locate.norm(w) in blob:
                return True
        return False

    def _click(self, p1920, tag, verify=None):
        """verify 给定时，点击前必须复核通过，否则放弃这次点击。"""
        if p1920 is None:
            return False
        n = self.g.note_action(tag)
        if n > 8:
            self.g.log(ev="give_up", act=tag, n=n)
            return False
        if self.dry_run:
            self.g.log(ev="plan", act=tag, at=[int(v) for v in self._to_client(p1920)])
            return True
        if verify and not self._still_there(p1920, verify):
            self.g.log(ev="stale", act=tag, at=[int(v) for v in p1920])
            return False
        client = self._to_client(p1920)
        act.click_client(self.origin, client)
        self.g.log(ev="click", act=tag, at=[int(v) for v in client])
        time.sleep(self.t["click_settle"])
        return True

    def _press(self, box, times, tag, verify):
        if not times or box is None:
            return 0
        p = (box["cx"], box["cy"])
        if self.dry_run:
            self.g.log(ev="plan", act=tag, times=times,
                       at=[int(v) for v in self._to_client(p)])
            return times
        if not self._still_there(p, verify):
            self.g.log(ev="stale", act=tag, times=times)
            return 0
        client = self._to_client(p)
        for _ in range(times):
            act.click_client(self.origin, client)
            time.sleep(self.t["bid_step_pause"])
        self.g.log(ev="click", act=tag, times=times, at=[int(v) for v in client])
        return times

    def _capture(self, stage, img, raw, boxes):
        if not self.capture_dir or stage in self._seen:
            return
        self._seen.add(stage)
        img.save(os.path.join(self.capture_dir, "%s.png" % stage))
        raw.save(os.path.join(self.capture_dir, "%s_raw.png" % stage))
        locate.dump(boxes, os.path.join(self.capture_dir, "%s.ocr.txt" % stage))

    def _hud(self, stage, adv=None):
        """刷新信息窗。没有建议的界面只显示阶段名。"""
        if not self.ui:
            return
        head = (adv or {}).get("headline") or ""
        detail = (adv or {}).get("detail") or ""
        color = (adv or {}).get("color")
        if not head:
            head = self.STAGE_CN.get(stage, stage)
            detail = ""
        foot = "场次 %s  「%s」 · F9 暂停" % (self._tier or "未识别", stage)
        self.ui.set(head, detail, color, foot)

    def _hud_pause(self):
        """暂停时只改一次信息窗，之后靠 F9 唤醒，不再每帧刷。"""
        if not self.ui:
            return
        stage = self._last_stage or "other"
        self.ui.set("⏸ 已暂停 · 按 F9 继续",
                    "停在这里：「%s」" % self.STAGE_CN.get(stage, stage),
                    "#9aa0aa",
                    "F12 急停 · 已打 %d 局" % self.matches)

    # ---------- 各阶段动作 ----------

    def _do_lobby(self, boxes):
        # 已经在队列里时按钮会变成「取消匹配」，再点等于取消排队
        if any("取消" in (b["text"] or "") for b in boxes):
            self.g.log(ev="matching")
            return
        p = self._one(boxes, ["匹配"]) or self.FAST_XY["btn_match"]
        # 大厅整个界面只有这一个按钮，点错无代价，不走复核（省 1~2 秒）
        self._click(p, "btn_match")

    def _do_popup(self, boxes):
        """环节弹窗：只点中间的回合标签，并且复核它还在。标签不在就等它自己消失。"""
        cand = [b for b in boxes if "回合" in (b["text"] or "") and b["cy"] > 380]
        if not cand:
            self.g.log(ev="popup_wait")
            return
        b = cand[0]
        self._click((b["cx"], b["cy"]), "popup_round", verify=["回合"])

    def _do_buy(self, adv, boxes):
        head = adv.get("headline") or ""
        slot, price = parse_buy_slot(adv)
        buys = self._many(boxes, "购买")
        full = any("已购" in (b["text"] or "") and "1/1" in (b["text"] or "")
                   for b in boxes)
        self.g.log(ev="adv_buy", head=head, slot=slot, price=price,
                   n_btn=len(buys), full=full)
        # 只有「🛒 建议买第 N 条」才是真要花钱，其余文案一律视为不买
        if not self.no_money and head.startswith("🛒") and not full \
                and slot and 1 <= slot <= len(buys):
            b = buys[slot - 1]
            if self._click((b["cx"], b["cy"]), "buy_slot%d" % slot, verify=["购买"]):
                return
        p = self._one(boxes, ["继续"])
        if p and self._click(p, "btn_continue", verify=["继续"]):
            return
        p = self._one(boxes, ["已有线索"])
        if p:
            self._click(p, "btn_sync", verify=["已有线索"])

    def _do_clue_bid(self, adv, boxes):
        """线索拍卖：三个「竞价」按钮，按建议选第 N 个。没有明确建议就不出手。"""
        head = adv.get("headline") or ""
        slot, cap = parse_option(adv)
        bids = self._many(boxes, "竞价")
        self.g.log(ev="adv_clue_bid", head=head, slot=slot, cap=cap, n_btn=len(bids))
        if self.no_money or not head.startswith("🔨"):
            self.g.log(ev="adv_skip", stage="clue_bid", why=head[:12])
            return
        if not slot or not (1 <= slot <= len(bids)):
            self.g.log(ev="adv_skip", stage="clue_bid", why="没有明确的选项建议")
            return
        b = bids[slot - 1]
        self._click((b["cx"], b["cy"]), "clue_option%d" % slot, verify=["竞价"])

    def _do_final_bid(self, adv, boxes, state):
        """最终拍卖：按界面档位把「我的出价」推到建议价，再确认出价。

        档位不写死。大众场是 -250,000 / +250,000 / +1,000,000，
        新贵场是 ±500,000。写死成 +100,000 / +20,000 的话一个都对不上，
        加价分支永远进不去，结果只会确认预填的最低出价。
        """
        head = adv.get("headline") or ""
        target = parse_final_target(adv)
        cur = int(state.get("my_bid") or 0)
        if cur <= 0:
            b = locate.find(boxes, "我的出价")
            if b:
                cur = parse_wan(b["text"]) or 0
        steps = self._step_buttons(boxes)
        plus = sorted([(v, b) for s, v, b in steps if s == "+"], reverse=True)
        minus = sorted([(v, b) for s, v, b in steps if s == "-"], reverse=True)
        confirm = self._one(boxes, self.CONFIRM_WORDS)
        left = None
        b = locate.find(boxes, "可出价次数")
        if b:
            m = re.search(r"(\d+)", b["text"])
            if m:
                left = int(m.group(1))

        self.g.log(ev="adv_final_bid", head=head, target=target, cur=cur,
                   left=left, plus=[v for v, _ in plus],
                   minus=[v for v, _ in minus], has_confirm=bool(confirm))

        if confirm is None:
            self.g.log(ev="miss", stage="final_bid", want="确认出价")
            return
        # 只有「✅ 可跟到 X」才允许花钱，🔒/⏸/⏭/🚫 一律不动
        if self.no_money or target is None or not head.startswith("✅ 可跟到"):
            self.g.log(ev="adv_skip", stage="final_bid", why=head[:12])
            return

        diff = target - cur
        # 「我的出价」数字在加价动画的中间帧会读到过渡值（1167268、2250000 这种），
        # 不是档位整数倍就说明没读准。这时候既不能加也不能减，直接确认界面预填价。
        step = int(state.get("bid_step") or 0)
        if cur <= 0 or (step and cur % step):
            self.g.log(ev="bid_cur_bad", cur=cur, step=step, target=target)
            self._click(confirm, "confirm_bid", verify=self.CONFIRM_WORDS)
            return
        if diff > 0 and plus:
            self._bid_adjust(plus, diff, "bid_up")
        elif diff < 0 and minus:
            # 已经高于建议价却降不下来，就别确认了——确认等于自己抬价
            if not self._bid_adjust(minus, -diff, "bid_down"):
                return

        self._click(confirm, "confirm_bid", verify=self.CONFIRM_WORDS)

    def _bid_adjust(self, steps, diff, tag):
        """用给定档位凑出 diff，大步长优先，只少不多。

        步长不整除 diff 时余数凑不出来就停手，绝不越过去：
        越过 target 相当于自己往上抬价，跟「跟到建议价」背道而驰。
        """
        plan = []
        rest = diff
        for v, box in steps:
            n = rest // v
            if n:
                plan.append((box, v, n))
                rest -= n * v
        if not plan:
            self.g.log(ev="adv_skip", stage="final_bid",
                       why="档位 %s 凑不出 %d" % ([v for v, _ in steps], diff))
            return False
        total = sum(n for _, _, n in plan)
        # 正常最多十来档；超过说明档位读错了或者是别的界面
        if total > 12:
            self.g.log(ev="adv_skip", stage="final_bid", why="步数过多 %d" % total)
            return False
        self.g.log(ev="bid_plan", act=tag, diff=diff,
                   plan=[(v, n) for _, v, n in plan], total=total)
        for box, v, n in plan:
            self._press(box, n, "%s%d" % (tag, v), verify=[format(v, ",")])
        if not self.dry_run:
            time.sleep(self.t["click_settle"])
        return True

    # ---------- 主循环 ----------

    def step_once(self):
        if self.g.check():
            # 暂停期间不抓图、不识别、不抢焦点，只把状态摆到信息窗上
            if not self._paused_shown:
                self._paused_shown = True
                self._hud_pause()
                print("[暂停] 正在等你按 F9")
            time.sleep(0.2)
            return
        if self._paused_shown:
            self._paused_shown = False
            self.g.reset_action()
            self.g.log(ev="resume_step", stage=self._last_stage)
        if not win.is_foreground(self.win):
            # 左键按着多半是人在拖信息窗或点别处，这时候抢焦点会把手上的拖动打断
            if act.is_key_down(0x01):
                self.g.log(ev="hold_focus")
                return
            if not win.focus(self.win):
                self.g.log(ev="lose_focus")
                # 游戏关掉重开后 hwnd 会变，旧句柄永远抢不到焦点。
                # 重新找一个，找到就下一帧接着跑；找不到就算了。
                self._reattach()
                return
        raw, img = self._frame()
        state = self.vision.parse_screen(img, self._ocr_engine())
        stage = state.get("stage") or "other"
        # 场次只在大厅采信。别的界面 vision 给的是「按线索单价猜」的结果，
        # 一条线索读成 9 万多就会猜成富豪场，一旦采信就会永久污染整局。
        lt = state.get("lobby_tier")
        if stage == "lobby" and lt in ("mid", "vip"):
            if lt != self._tier:
                self.g.log(ev="tier", tier=lt)
            self._tier = lt
        if self._tier:
            state["lobby_tier"] = self._tier
        dwell = self.g.observe(stage)
        # 卡死不再停机。长跑时更常见的是窗口被最小化、掉回登录界面、
        # 或者客户端弹了个模态框，重新定位一次就能接上；真接不上下一轮继续试。
        if self.g.stage_stuck(self.STAGE_TIMEOUT.get(stage)):
            self.g.stuck_notice(stage, dwell)
            self._reattach()
            self.g.reset_action()
            self._fast_miss = 0
            return
        if stage != self._last_stage:
            self.g.log(ev="stage", stage=stage)
            self._last_stage = stage
            self.g.reset_action()
            self._fast_miss = 0
        # 一局只在结算界面计一次，回到大厅才允许计下一局（结算→other→结算 不重复）
        if stage == "settle" and not self._settled:
            self._settled = True
            self.matches += 1
            self.g.log(ev="match_done", n=self.matches)
        elif stage == "lobby":
            self._settled = False

        # 固定坐标的阶段直接给空框，省掉整帧 OCR；同一阶段连续三次都没推进
        # 就说明坐标可能失配，退回 OCR 找位置。
        fast = stage in self.FAST_STAGES and self._fast_miss < 3
        if stage == "lobby":
            boxes = self._scan_corner(img)
        elif fast:
            self._fast_miss += 1
            boxes = []
        else:
            boxes = self._scan(img, stage)
        self._capture(stage, img, raw, boxes)
        self._hud(stage)

        if stage in IDLE_STAGES:
            return
        if stage == "lobby":
            self._do_lobby(boxes)
            return
        if stage == "match_found":
            p = self._one(boxes, ["准备"]) or self.FAST_XY["btn_ready"]
            # 倒计时只有十秒左右，复核会把它耽误掉；这里点错无代价
            self._click(p, "btn_ready")
            return
        if stage == "stage_popup":
            self._do_popup(boxes)
            return
        if stage == "other":
            # 「房间出现问题，双端不一致」这类系统弹窗只有「确定」
            p = self._one(boxes, ["确定", "我知道了"])
            if p and self._click(p, "btn_ack"):
                return
            p = self._one(boxes, self.CLOSE_WORDS)
            if p and self._click(p, "btn_close"):
                return
            p = self._one(boxes, ["继续"])
            if p:
                self._click(p, "btn_continue")
            else:
                self.g.log(ev="miss", stage=stage, want="确定/×")
            return
        if stage == "clue_log":
            p = self._one(boxes, self.CLOSE_WORDS)
            if p and self._click(p, "btn_close", verify=self.CLOSE_WORDS):
                return
            p = self._one(boxes, ["继续"])
            if p:
                self._click(p, "btn_continue", verify=["继续"])
            else:
                self.g.log(ev="miss", stage=stage, want="×")
            return
        if stage == "settle":
            p = (self._one(boxes, ["下一步"])
                 or self._one(boxes, ["继续", "确认"])
                 or self.FAST_XY["btn_next"])
            self._click(p, "btn_next")
            return

        adv = self.eng.advise(state, _clue_texts(state),
                              state.get("agent_mode") or "general",
                              state.get("round_num") or 0,
                              state.get("tier") or "mid")
        self._hud(stage, adv)
        if stage == "buy":
            self._do_buy(adv, boxes)
        elif stage == "clue_bid":
            self._do_clue_bid(adv, boxes)
        elif stage == "final_bid":
            self._do_final_bid(adv, boxes, state)
        elif stage == "public":
            p = self._one(boxes, ["已有线索"])
            if p:
                self._click(p, "btn_sync", verify=["已有线索"])
        elif stage == "rush":
            self.g.log(ev="rush_skip", why="抢拍要花 3 万，暂不动")
        else:
            self.g.log(ev="unknown_stage", stage=stage)

    def run(self, max_matches=None, seconds=None):
        t0 = time.time()
        if max_matches:
            tip = "跑满 %d 局退出" % max_matches
        elif seconds:
            tip = "跑 %.0f 秒退出" % seconds
        else:
            tip = "不限局数"
        print("运行中：%s（F9 暂停 / F12 停止）" % tip)
        try:
            # 游戏还没开就先等着，F12 随时能中断这段等待
            while not self._reattach(force=True):
                self.g.check()
                print("[等待] 没找到游戏窗口，3 秒后重试（F12 退出）")
                time.sleep(3.0)
            self.g.log(ev="start", dry_run=self.dry_run, no_money=self.no_money,
                       max_matches=max_matches)
            while True:
                if max_matches is not None and self.matches >= max_matches:
                    break
                if seconds is not None and time.time() - t0 > seconds:
                    break
                try:
                    self.step_once()
                except guard.Stop:
                    raise
                except Exception as e:
                    # 长跑时一帧的瞬时错误不该让整个程序退出：
                    # 窗口最小化、切全屏、OCR 内部抖动都会走到这里。
                    msg = ("%s: %s" % (type(e).__name__, e))[:300]
                    self.g.log(ev="error", err=msg)
                    print("[异常] %s" % msg)
                    time.sleep(1.0)
                    try:
                        self._reattach()
                    except Exception:
                        time.sleep(2.0)
                time.sleep(self.t["tick"])
        except guard.Stop as s:
            self.g.log(ev="stop", reason=str(s))
            print("[停机] %s" % s)
        except KeyboardInterrupt:
            self.g.log(ev="stop", reason="Ctrl+C")
            print("[停机] Ctrl+C")
        finally:
            if self.ui:
                self.ui.close()
            print("日志: %s" % self.g.log_path)

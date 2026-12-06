"""运行时信息窗：把当前阶段和策略建议摆在桌面上。

观感沿用原程序的悬浮窗（无边框、置顶、半透明、可拖动），但不启动它那套
自己的截屏 / OCR 线程——内容全部由 Runner 每帧灌进来。

窗口会盖在游戏画面上，抓图时必然被截进去，所以它把自身矩形交给 Runner，
在喂给 vision 之前先涂掉，避免窗口文字混进 OCR 结果。
"""
import tkinter as tk

from PIL import ImageDraw

from . import geom

BG = "#181a1f"
FG = "#d7dae0"
DIM = "#8a919c"
ACCENT = "#ffd966"
WIDTH = 420


class Overlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ZZZ Auction Advisor")
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.9)
        self.root.overrideredirect(True)
        self.root.configure(bg=BG)
        # 宽度固定、高度随内容长，避免每帧换文案时窗口横向跳
        self.root.minsize(WIDTH, 60)
        # 默认贴屏幕右上角，避开最终拍卖那排按钮所在的右下区域
        sw = self.root.winfo_screenwidth()
        self.root.geometry("+%d+%d" % (max(0, sw - WIDTH - 24), 24))

        self.lbl_head = tk.Label(
            self.root, text="等待启动…", fg=ACCENT, bg=BG,
            font=("Microsoft YaHei UI", 11, "bold"),
            anchor="w", justify="left", wraplength=WIDTH - 20)
        self.lbl_head.pack(fill="x", padx=10, pady=(8, 2))

        self.lbl_detail = tk.Label(
            self.root, text="", fg=FG, bg=BG,
            font=("Microsoft YaHei UI", 10),
            anchor="w", justify="left", wraplength=WIDTH - 20)
        self.lbl_detail.pack(fill="x", padx=10)

        self.lbl_foot = tk.Label(
            self.root, text="", fg=DIM, bg=BG,
            font=("Microsoft YaHei UI", 9),
            anchor="w", justify="left", wraplength=WIDTH - 20)
        self.lbl_foot.pack(fill="x", padx=10, pady=(2, 8))

        # 拖动：三个标签都要绑，否则按在文字上拖不动
        for w in (self.root, self.lbl_head, self.lbl_detail, self.lbl_foot):
            w.bind("<Button-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)

        self._drag = None
        self.root.update_idletasks()
        self.root.update()

    # ---------- 位置 ----------

    def place_clear(self, origin, w, h):
        """尽量摆到游戏窗口右侧的空白处，摆不下才退回右上角。"""
        sw = self.root.winfo_screenwidth()
        x = origin[0] + w + 8
        if x + WIDTH > sw:
            x = max(0, sw - WIDTH - 8)
        y = max(0, min(origin[1] + 8, self.root.winfo_screenheight() - 200))
        self.root.geometry("+%d+%d" % (x, y))
        self.root.update_idletasks()

    # ---------- 拖动 ----------

    def _drag_start(self, ev):
        self._drag = (ev.x_root - self.root.winfo_rootx(),
                      ev.y_root - self.root.winfo_rooty())

    def _drag_move(self, ev):
        if not self._drag:
            return
        self.root.geometry("+%d+%d" % (ev.x_root - self._drag[0],
                                       ev.y_root - self._drag[1]))

    # ---------- 内容 ----------

    def set(self, head, detail="", color=None, foot=""):
        self.lbl_head.config(text=head or "", fg=color or ACCENT)
        self.lbl_detail.config(text=detail or "")
        self.lbl_foot.config(text=foot or "")
        self.root.update()

    # ---------- 遮罩 ----------

    def rect(self):
        """窗口在屏幕上的矩形 (l, t, r, b)。"""
        r = self.root
        l, t = r.winfo_rootx(), r.winfo_rooty()
        return l, t, l + r.winfo_width(), t + r.winfo_height()

    def mask(self, img, origin, crop):
        """把窗口占的区域在图上涂成背景色，OCR 就看不到窗口文字。

        img 是已归一到 1920x1080 的帧；origin 是客户区左上角的屏幕坐标，
        crop 是客户区内的裁切参数 (x0, y0, cw, ch)。
        """
        l, t, r, b = self.rect()
        ox, oy = origin
        x0, y0, cw, ch = crop
        sx, sy = geom.BASE_W / float(cw), geom.BASE_H / float(ch)
        bl = (l - ox - x0) * sx
        bt = (t - oy - y0) * sy
        br = (r - ox - x0) * sx
        bb = (b - oy - y0) * sy
        bl, bt = max(0.0, bl), max(0.0, bt)
        br = min(float(geom.BASE_W), br)
        bb = min(float(geom.BASE_H), bb)
        if br - bl < 8 or bb - bt < 8:
            return False
        ImageDraw.Draw(img).rectangle([bl, bt, br, bb], fill=BG)
        return True

    def close(self):
        try:
            self.root.destroy()
        except Exception:
            pass

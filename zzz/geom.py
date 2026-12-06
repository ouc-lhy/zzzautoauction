"""1920 空间的几何换算，抓图归一、点击反算、标定写入都走这里。

识别和按钮坐标全部固定在 1920x1080 空间里，跟客户区实际尺寸无关。
客户区不等于 16:9 时居中裁掉多余部分，再等比缩放到 1920x1080；
点击时按同一套裁剪参数反算回客户区像素。

这套换算对 1920x1080（1:1）和 2124x1188（裁 12px、缩放 1.1）都成立，
验证数据见 tools/_geom_check.py 的输出。
"""

BASE_W = 1920
BASE_H = 1080
ASPECT = BASE_W / float(BASE_H)


def fit_crop(w, h):
    """客户区 w x h -> 居中裁成 16:9，返回 (x0, y0, cw, ch)。"""
    tw = int(round(h * BASE_W / float(BASE_H)))
    if tw <= w:
        return (w - tw) // 2, 0, tw, h
    th = int(round(w * BASE_H / float(BASE_W)))
    return 0, (h - th) // 2, w, th


def to_client(p, crop):
    """1920 空间坐标 -> 客户区像素坐标。"""
    x0, y0, cw, ch = crop
    return (x0 + p[0] * cw / float(BASE_W), y0 + p[1] * ch / float(BASE_H))


def to_base(p, crop):
    """客户区像素坐标 -> 1920 空间坐标。"""
    x0, y0, cw, ch = crop
    return ((p[0] - x0) * BASE_W / float(cw), (p[1] - y0) * BASE_H / float(ch))


def describe(w, h):
    """一行说明当前客户区怎么映射到 1920 空间，写日志用。"""
    x0, y0, cw, ch = fit_crop(w, h)
    return "客户区 %dx%d -> 裁 %dx%d@(%d,%d) -> %dx%d，缩放 %.4f" % (
        w, h, cw, ch, x0, y0, BASE_W, BASE_H, cw / float(BASE_W))


def aspect_ok(w, h, tol=0.02):
    """宽高比是否接近 16:9。偏离太多说明画面会被裁掉显著区域。"""
    return abs(w / float(h) - ASPECT) <= tol

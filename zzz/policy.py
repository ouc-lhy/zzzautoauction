"""策略改写：把原程序算出的「上限」换成按估值取整的值。

原程序的 evaluate_board 会按场次规则和风险折价算出 max_bid，
结果常是 137.6 万这种不落在档位上的数，信息窗里的「上限」和
最终拍卖的判断都跟着它走。这里统一改成估值向下取整到 25 万
的整数倍，让上限始终是档位的整数倍。

只改 max_bid 一个字段，估值、揭示度、暗格概率这些全部保持原样。
"""

# 上限的取整单位（丁尼）。大众场加价档位是 ±25 万，新贵场是 ±50 万。
CAP_UNIT = 250_000


def cap_from_ev(ev_total, unit=CAP_UNIT):
    """估值向下取整到 unit 的整数倍。

    估值不足一格时返回 0，最终拍卖会判成「下口高于上限」而不跟。
    """
    try:
        v = float(ev_total or 0)
    except (TypeError, ValueError):
        return 0
    if v <= 0:
        return 0
    return int(v // unit) * unit


def apply(engine_cls, unit=CAP_UNIT):
    """包装引擎的 evaluate_board，返回前把 max_bid 换成取整值。

    advise 内部每帧都会调 self.evaluate_board，换掉类上的这个方法
    之后，上限提示、可跟到判定、放弃判定拿到的是同一个值。
    """
    if getattr(engine_cls, "_cap_rounded", False):
        return

    orig = engine_cls.evaluate_board

    def evaluate_board(self, *args, **kwargs):
        ev = orig(self, *args, **kwargs)
        if isinstance(ev, dict) and "max_bid" in ev:
            ev["max_bid"] = cap_from_ev(ev.get("ev_total"), unit)
        return ev

    evaluate_board.__wrapped__ = orig
    engine_cls.evaluate_board = evaluate_board
    engine_cls._cap_rounded = True

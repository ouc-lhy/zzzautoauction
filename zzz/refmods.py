"""加载原程序（PyInstaller 单文件）里抽出的 code object，还原成可 import 的模块。

原程序用 Python 3.12 编译，所以本包必须在 3.12 解释器下运行。
这里不做反编译：直接把 marshal 出来的 code object 塞进一个空模块并 exec，
等价于原样运行作者写的代码，行为与官方 exe 完全一致。
"""
import marshal
import os
import sys
import types

REF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_ref")

# 依赖顺序：后者依赖前者
LOAD_ORDER = ["build_config", "packed_assets", "tier_rules", "vision", "strategy"]

_loaded = {}


def load(name):
    if name in _loaded:
        return _loaded[name]
    if not name.isidentifier():
        raise ValueError(name)  # 只允许直接 exec 顶层模块，不做点号递归
    path = os.path.join(REF_DIR, name + ".code")
    if not os.path.exists(path):
        raise FileNotFoundError(
            "缺少 %s，先运行 _extract_ref.py 从官方 exe 抽取模块" % path
        )
    code = marshal.loads(open(path, "rb").read())
    mod = types.ModuleType(name)
    mod.__file__ = path
    mod.__loader__ = None
    mod.__spec__ = None
    sys.modules[name] = mod
    exec(code, mod.__dict__)
    _loaded[name] = mod
    return mod


def load_all():
    mods = {}
    for name in LOAD_ORDER:
        try:
            mods[name] = load(name)
        except Exception as exc:
            raise RuntimeError("加载 %s 失败: %r" % (name, exc)) from exc
    return mods


if __name__ == "__main__":
    mods = load_all()
    for n, m in mods.items():
        print("%-14s ok  attrs=%d" % (n, len(dir(m))))

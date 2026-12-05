"""从原程序 exe 里抽出需要复用的模块字节码，写到 _ref/。

原程序是 PyInstaller 单文件（onefile），文件尾部挂着一个 CArchive。
本脚本只做拆包和 marshal 反序列化，不反编译：抽出来的 .code 是作者
编译好的 code object，运行时直接 exec，行为和原版完全一致。

    python tools/extract_ref.py                    # 用 vendor/ 里的 exe
    python tools/extract_ref.py --exe D:\\new.exe   # 用指定 exe
    python tools/extract_ref.py --list             # 只列出包里有什么

原程序升级后重跑本脚本即可，_ref/ 会被覆盖。
"""
import argparse
import hashlib
import marshal
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_EXE = os.path.join(ROOT, "vendor", "ZZZAuctionAdvisor_MidOnly.exe")
DEFAULT_OUT = os.path.join(ROOT, "_ref")

# 需要复用的模块。advisor 是原程序主入口（内含 tkinter 界面），
# 这里只作为参考保留，运行时不加载。
WANT = {"advisor", "vision", "strategy", "tier_rules", "packed_assets", "build_config"}

# CArchive 尾标。前面可能被追加过签名块，所以用 rfind 取最后一次出现。
MAGIC = b"MEI\014\013\012\013\016"


def read_carchive(data):
    """返回 (entries, start)。start 是 archive 在文件里的起始偏移。"""
    pos = data.rfind(MAGIC)
    if pos < 0:
        raise SystemExit("这个 exe 不像 PyInstaller onefile：找不到 CArchive 尾标")
    pkg_len, toc_off, toc_len, pyver = struct.unpack("!IIII", data[pos + 8:pos + 24])
    start = len(data) - pkg_len
    toc = data[start + toc_off:start + toc_off + toc_len]

    entries = []
    i = 0
    while i < len(toc):
        (elen,) = struct.unpack("!I", toc[i:i + 4])
        if elen == 0 or i + elen > len(toc):
            break
        e = toc[i:i + elen]
        hdr = struct.unpack("!IIIIBc", e[:18])
        name = e[18:].split(b"\x00")[0].decode("latin1", "replace")
        entries.append(dict(off=hdr[1], clen=hdr[2], flag=hdr[4],
                            tc=hdr[5].decode("latin1", "replace"), name=name))
        i += elen
    return entries, start, pyver


def main():
    ap = argparse.ArgumentParser(description="从原程序 exe 抽取可复用模块字节码")
    ap.add_argument("--exe", default=DEFAULT_EXE, help="原程序 exe 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help="输出目录")
    ap.add_argument("--list", action="store_true", help="只列出包内容，不写文件")
    a = ap.parse_args()

    if not os.path.exists(a.exe):
        raise SystemExit(
            "找不到 exe：%s\n"
            "把它放到 vendor/ 下，或用 --exe 指定路径。\n"
            "（仓库里的 _ref/ 已经是抽好的，正常使用不需要跑本脚本）" % a.exe)

    data = open(a.exe, "rb").read()
    print("exe   %s" % a.exe)
    print("大小  %.1f MB" % (len(data) / 1048576.0))
    print("sha256 %s" % hashlib.sha256(data).hexdigest())

    entries, start, pyver = read_carchive(data)
    print("归档  起始偏移 %d，%d 个条目，编译用 Python %d.%d\n"
          % (start, len(entries), pyver // 100, pyver % 100))

    if a.list:
        for en in entries:
            hit = "  <-- 要用" if en["name"].replace(".py", "") in WANT else ""
            print("  %-40s %-3s %8d%s" % (en["name"], en["tc"], en["clen"], hit))
        return

    os.makedirs(a.out, exist_ok=True)
    written = {}

    def save(name, blob, src):
        path = os.path.join(a.out, name + ".code")
        open(path, "wb").write(blob)
        written[name] = (src, len(blob))

    # 1) 独立 script（PyInstaller 把入口脚本和部分依赖放在这里）
    pyz = None
    for en in entries:
        if en["tc"] != "s":
            continue
        raw = data[start + en["off"]:start + en["off"] + en["clen"]]
        if en["flag"]:
            raw = zlib.decompress(raw)
        if en["name"] in WANT:
            save(en["name"], raw, "script")
        if en["name"] == "PYZ.pyz":
            pyz = raw

    # 2) PYZ 里的模块（标准库和站点包大多在这）
    if pyz:
        toc_off2 = struct.unpack("!i", pyz[8:12])[0]
        for name, (ispkg, p, ln) in marshal.loads(pyz[toc_off2:]):
            if name in WANT:
                save(name, zlib.decompress(pyz[p:p + ln]), "pyz")

    print("写出 %d 个文件 -> %s\n" % (len(written), a.out))
    bad = 0
    for name in sorted(written):
        src, size = written[name]
        path = os.path.join(a.out, name + ".code")
        try:
            code = marshal.loads(open(path, "rb").read())
            print("  %-16s %-7s %8d  code=%s" % (name, src, size, code.co_name))
        except Exception as exc:
            # 版本不匹配时 marshal 会直接报错，这时候改什么都没用，必须换解释器
            print("  %-16s %-7s %8d  !! 无法反序列化: %r" % (name, src, size, exc))
            bad += 1

    missing = sorted(WANT - set(written))
    if missing:
        print("\n缺少: %s" % ", ".join(missing))

    if bad:
        print("\n有 %d 个文件读不回来。本工程必须用 Python 3.12 运行，"
              "当前是 %d.%d。" % (bad, sys.version_info[0], sys.version_info[1]))
        return 1
    print("\n完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ZZZ Auction Auto

《绝区零》拍卖小游戏的全自动执行器：自动匹配、自动买线索、自动出价、自动结算，可以挂着跑一整晚。

识别和估值来自 **ZZZAuctionAdvisor_MidOnly** 作者写的原始逻辑，本仓库没有重新实现它们，而是把原程序编译好的字节码抽出来直接运行（见「工作原理」）。本仓库自己写的是原程序没有的那一层：窗口绑定、截屏、点击、状态机、风控、信息窗。

---

## 快速开始

需要 Windows 10/11 和 **Python 3.12**（必须是 3.12，原因见下）。

```
git clone https://github.com/ouc-lhy/zzzautoauction.git
cd zzzautoauction
run.bat
```

`run.bat` 会自己做这些事，第一次跑要多等几分钟装依赖：

1. 找一个 Python 3.12
2. 建 `.venv`
3. 按 `requirements.txt` 装依赖
4. 启动

想先确认环境对不对，跑自检：

```
.venv\Scripts\python.exe tools\doctor.py
```

它会逐项报 `PASS` / `FAIL`，失败项直接给修法。

### 游戏端要求

- 窗口化运行，**不要全屏**。程序按客户区截图，全屏独占时抓不到。
- 启动后程序会自己把游戏窗口抢到前台。想切出来看日志，先按 `F9`。
- 大厅、拍卖界面都在正常情况下能自动识别，不需要手动标坐标。

---

## 用法

```
run.bat                  实弹，不限局数，跑到你按 F12
run.bat --matches 2      跑两局就退
run.bat --no-overlay     不要右上角信息窗
run.bat --help           全部参数
```

命令行等价写法：

```
.venv\Scripts\python.exe main.py --live
```

不加 `--live` 是演练模式：照常截屏识别算策略，但不发点击，日志里能看到每一步打算干什么。

| 热键 | 作用 |
|---|---|
| `F9` | 暂停 / 继续 |
| `F12` | 停止并退出 |

### 运行时信息窗

右上角那个小窗显示当前判断，颜色跟着策略走：

```
✅ 可跟到 25万 (上限 175万)      ← 策略原文，绿/黄/红
线索拍卖 选项2 上限 9800…        ← 详细说明
场次 新贵场  「最终拍卖」         ← 场次 + 当前阶段
```

这个窗是置顶的，会被截进画面，程序在识别前会先把自己那块涂掉，不会读到自己的字。可以拖着换位置。

---

## 工作原理

原程序是 PyInstaller 单文件 exe，里面打包了 Python 3.12 运行时和全部模块。它没有命令行参数、没有本地端口、不导出 DLL，所以不存在「调用它」的接口。

本仓库的做法是拆包取字节码：

```
原 exe  ──tools/extract_ref.py──>  _ref/*.code  ──marshal+exec──>  sys.modules
                （一次性）              （进仓库，1.9MB）           （运行时）
```

`_ref/*.code` 是作者写的那段代码编译后的 code object，`exec` 它等价于 `import`，行为与官方 exe 完全一致，没有反编译。

| 模块 | 来自原程序 | 作用 |
|---|---|---|
| `vision` | ✅ | 截图 → 游戏状态（阶段、藏品、线索、出价） |
| `strategy` | ✅ | 估值与出价建议 |
| `tier_rules` | ✅ | 场次规则（大众/新贵/富豪） |
| `packed_assets` | ✅ | 内嵌资源（OCR 用到的数据） |
| `build_config` | ✅ | 编译期开关 |
| `zzz/win.py` `act.py` | ❌ 自写 | 窗口绑定、截图、原子点击 |
| `zzz/locate.py` | ❌ 自写 | 按文字实时定位按钮 |
| `zzz/runner.py` | ❌ 自写 | 主状态机、风控、白名单 |
| `zzz/overlay.py` | ❌ 自写 | 右上角信息窗 |

唯一刻意没复用的是原程序的悬浮窗 `OverlayUI`：它带着统计面板、档位按钮和自己的线程，会和执行层抢控制权，所以只仿了外观。

### 为什么必须是 Python 3.12

`_ref/*.code` 是 3.12 的字节码。`marshal.loads` 遇到别的版本会直接拒绝，跨版本没有兼容层。`run.bat` 会检查这一条。

---

## 目录

```
run.bat                 一键启动（自举 venv）
main.py                 入口
requirements.txt        依赖，版本已固定
_ref/                   从原 exe 抽出的字节码（必须进仓库，否则跑不起来）
zzz/                    自写的执行层
tools/extract_ref.py    从 exe 重新抽取 _ref
tools/doctor.py         环境自检
vendor/                 原程序 exe（走 Git LFS，仅用于溯源和重新抽取）
capture.py              采集模式：每出现一个新界面就存一张图，用于调试识别
calibrate.py            手动标坐标的备用工具（正常不需要）
logs/                   运行日志 jsonl，每次运行一个文件
```

`logs/` 每帧一行，失败了先看这个。

---

## 关于 vendor 里的 exe

原程序 107.9 MB，超过 GitHub 单文件 100 MB 的硬限制，所以走 Git LFS。

**不装 LFS 也能正常使用**：`_ref/` 已经抽好了，`run.bat` 不碰 exe。只有想换原程序版本时才需要它：

```
git lfs install
git lfs pull
.venv\Scripts\python.exe tools\extract_ref.py
```

或者把新版 exe 放到 `vendor/` 再跑 `extract_ref.py`，`_ref/` 会被覆盖。

`extract_ref.py --list` 可以看 exe 里都打包了什么。

---

## 风控

程序不会无脑花钱，几道闸门：

- 只有策略给出 `✅ 可跟到` / `🔨 竞价` / `🛒 购买` 时才动手，`🚫` `🔒` `⏸` `⏭` `🛑` 一律不碰
- 出价上限取估值分位数再打折，对手超过就主动放弃这一口
- 每次点击前用新抓的一帧在目标周围复核，画面已翻页就不点，避免点到藏品
- 阶段停留过久判定卡死 → 重新绑定窗口继续，不退出
- `F12` 随时停

即便如此，这是自动化脚本，不是外挂也不是代练。**跑之前确认你接受它花掉游戏内货币，并且自己承担账号风险。**

---

## 致谢与声明

识别与估值逻辑来自 **ZZZAuctionAdvisor_MidOnly** 的作者。`vendor/` 里的 exe 和 `_ref/` 里的字节码都是原作者的产物，版权归原作者；本仓库只做打包和搬运，未修改其逻辑。

如果原作者提出异议，删掉 `vendor/`、`_ref/` 以及依赖它们的代码即可，本仓库自写的那一层可以独立存在。

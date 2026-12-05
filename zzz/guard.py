"""安全闸门：急停键、前台守卫、卡死计时、运行日志。

无人值守时这三件事比点击逻辑重要得多：宁可停机，也不要瞎点。
"""
import json
import os
import time

from . import act

VK_F9 = 0x78
VK_F12 = 0x7B


class Stop(Exception):
    pass


class Guard:
    def __init__(self, timing, log_dir):
        self.t = timing
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)
        self.started = time.time()
        self.log_path = os.path.join(log_dir, time.strftime("%Y%m%d_%H%M%S") + ".jsonl")
        self._stage = None
        self._stage_since = time.time()
        self._last_action = None
        self._same_action = 0
        self.stop_requested = False
        self.paused = False
        self._f9_down = False

    def check(self):
        """每帧调用。F12 停机，F9 切换暂停。返回当前是否暂停。

        F9 用边沿检测：按住不放也只切一次，不会来回跳。
        从暂停恢复时要把阶段计时归零，否则暂停那几分钟会被算成
        「阶段停留超时」，一恢复就判卡死。
        """
        if act.is_key_down(VK_F12):
            self.stop_requested = True
            raise Stop("F12 急停")
        down = act.is_key_down(VK_F9)
        if down and not self._f9_down:
            self.paused = not self.paused
            if not self.paused:
                self._stage_since = time.time()
            self.log(ev="pause" if self.paused else "resume")
            print("[%s] F9：%s" % ("暂停" if self.paused else "继续",
                                  "不再发送点击" if self.paused else "接着跑"))
        self._f9_down = down
        return self.paused

    def stuck_notice(self, stage, dwell):
        """卡死一次只记一条，避免每帧刷屏。"""
        key = (stage, int(dwell // 30))
        if key != getattr(self, "_stuck_key", None):
            self._stuck_key = key
            self.log(ev="stuck", stage=stage, dwell=round(dwell, 1))
        self._stage_since = time.time()

    def observe(self, stage):
        """每帧调用。阶段变化时重置停留计时，返回本阶段已停留秒数。"""
        if stage != self._stage:
            self._stage = stage
            self._stage_since = time.time()
        return time.time() - self._stage_since

    def stage_stuck(self, limit=None):
        limit = self.t["stage_timeout"] if limit is None else limit
        return (time.time() - self._stage_since) > limit

    def note_action(self, name):
        """返回这个动作连续执行的次数，超过上限由调用方停机。"""
        if name == self._last_action:
            self._same_action += 1
        else:
            self._last_action = name
            self._same_action = 1
        return self._same_action

    def reset_action(self):
        self._last_action = None
        self._same_action = 0

    def log(self, **kw):
        kw["ts"] = round(time.time() - self.started, 2)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(kw, ensure_ascii=False) + "\n")

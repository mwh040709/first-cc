"""
Pomodoro Timer - 桌面番茄钟
"""
import tkinter as tk
from tkinter import ttk, messagebox
import time
import math
import json
import os
from datetime import datetime, date
import winsound
import threading

# ── 配置 ──────────────────────────────────────────────
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pomodoro_config.json")

DEFAULT_CONFIG = {
    "work": 25,
    "short_break": 5,
    "long_break": 15,
    "long_break_interval": 4,    # 每几个 pomo 一次长休息
    "daily_goal": 8,
    "always_on_top": True,
}

COLORS = {
    "bg": "#1a1a2e",
    "card": "#16213e",
    "accent": "#e94560",
    "accent2": "#0f3460",
    "text": "#eaeaea",
    "text_dim": "#8899aa",
    "green": "#2ecc71",
    "yellow": "#f1c40f",
    "ring_bg": "#2a2a4a",
}

# ── 应用 ──────────────────────────────────────────────
class PomodoroApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("🍅 番茄钟")
        self.root.configure(bg=COLORS["bg"])
        self.root.resizable(False, False)

        self.config_data = self._load_config()
        self._apply_always_on_top()

        # 状态
        self.mode = "work"           # work | short_break | long_break
        self.remaining = self.config_data["work"] * 60
        self.running = False
        self.paused = False
        self.completed_pomos = 0
        self.today_count = 0
        self.start_time = None       # 本轮开始的时间戳
        self.timer_id = None
        self._load_today_count()

        self._build_ui()
        self._update_display()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<space>", lambda e: self._toggle())
        self.root.bind("<r>", lambda e: self._reset())
        self.root.bind("<Escape>", lambda e: self.root.quit())

    # ── 配置持久化 ─────────────────────────────────────
    def _load_config(self):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return {**DEFAULT_CONFIG, **json.load(f)}
        except (FileNotFoundError, json.JSONDecodeError):
            return dict(DEFAULT_CONFIG)

    def _save_config(self):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(self.config_data, f, indent=2, ensure_ascii=False)

    def _load_today_count(self):
        """从缓存加载今日已完成番茄数"""
        cache = {}
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            pass
        saved_date = cache.get("date", "")
        self.today_count = cache.get("today_count", 0) if saved_date == str(date.today()) else 0

    def _save_today_count(self):
        cfg = self._load_config()
        cfg["date"] = str(date.today())
        cfg["today_count"] = self.today_count
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)

    def _apply_always_on_top(self):
        self.root.attributes("-topmost", self.config_data["always_on_top"])

    # ── 构建 UI ────────────────────────────────────────
    def _build_ui(self):
        W, H = 400, 580
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - W) // 2
        y = (sh - H) // 2
        self.root.geometry(f"{W}x{H}+{x}+{y}")

        # ── 标题行 ──
        title_frame = tk.Frame(self.root, bg=COLORS["bg"])
        title_frame.pack(fill="x", pady=(15, 0))

        tk.Label(title_frame, text="🍅 番茄钟", font=("Segoe UI", 16, "bold"),
                 bg=COLORS["bg"], fg=COLORS["text"]).pack()

        # ── 画布：圆形计时器 ──
        self.canvas = tk.Canvas(self.root, width=320, height=320,
                                 bg=COLORS["bg"], highlightthickness=0)
        self.canvas.pack(pady=(10, 0))

        cx, cy, r = 160, 160, 130
        self.ring_bg_id = self.canvas.create_oval(cx-r, cy-r, cx+r, cy+r,
                                                   outline=COLORS["ring_bg"],
                                                   width=10)
        self.ring_id = self.canvas.create_arc(cx-r, cy-r, cx+r, cy+r,
                                               start=90, extent=360,
                                               outline=COLORS["accent"],
                                               width=10, style="arc")

        self.time_text = self.canvas.create_text(cx, cy - 15,
                                                  text="25:00",
                                                  font=("Segoe UI", 48, "bold"),
                                                  fill=COLORS["text"])
        self.mode_text = self.canvas.create_text(cx, cy + 35,
                                                  text="专注时间",
                                                  font=("Segoe UI", 14),
                                                  fill=COLORS["text_dim"])

        # ── 按钮 ──
        btn_frame = tk.Frame(self.root, bg=COLORS["bg"])
        btn_frame.pack(pady=(5, 0))

        self.btn_start = self._make_btn(btn_frame, "▶ 开始", COLORS["green"], self._toggle)
        self.btn_start.pack(side="left", padx=5)

        self.btn_reset = self._make_btn(btn_frame, "⟳ 重置", COLORS["yellow"], self._reset)
        self.btn_reset.pack(side="left", padx=5)

        self.btn_skip = self._make_btn(btn_frame, "⏭ 跳过", COLORS["accent"], self._skip_phase)
        self.btn_skip.pack(side="left", padx=5)

        # ── 底部统计区 ──
        stat_frame = tk.Frame(self.root, bg=COLORS["bg"])
        stat_frame.pack(fill="x", pady=(10, 5))

        # 今日完成
        self.stat_pomo = tk.Label(stat_frame, text="", font=("Segoe UI", 12),
                                   bg=COLORS["bg"], fg=COLORS["text_dim"])
        self.stat_pomo.pack()
        self._update_stat_label()

        # ── 设置区域 ──
        self.settings_visible = False
        self.settings_frame = tk.Frame(self.root, bg=COLORS["card"],
                                        highlightbackground=COLORS["ring_bg"],
                                        highlightthickness=1)
        self._build_settings()

        set_btn = tk.Label(self.root, text="⚙ 设置", font=("Segoe UI", 10),
                            bg=COLORS["bg"], fg=COLORS["text_dim"],
                            cursor="hand2")
        set_btn.pack(pady=(5, 10))
        set_btn.bind("<Button-1>", lambda e: self._toggle_settings())

        # ── 快捷键提示 ──
        tk.Label(self.root, text="Space: 开始/暂停  R: 重置  ESC: 退出",
                 font=("Segoe UI", 8), bg=COLORS["bg"],
                 fg=COLORS["text_dim"]).pack(pady=(0, 8))

    def _make_btn(self, parent, text, color, cmd):
        btn = tk.Button(parent, text=text, font=("Segoe UI", 11, "bold"),
                        bg=color, fg="#fff", bd=0, padx=16, pady=6,
                        cursor="hand2", activebackground=color,
                        activeforeground="#fff", command=cmd)
        btn.bind("<Enter>", lambda e: btn.configure(bg=COLORS["text"]))
        btn.bind("<Leave>", lambda e: btn.configure(bg=color))
        return btn

    def _build_settings(self):
        sf = self.settings_frame
        tk.Label(sf, text="设置", font=("Segoe UI", 12, "bold"),
                 bg=COLORS["card"], fg=COLORS["text"]).pack(pady=(8, 2))

        fields = [
            ("work", "工作时长 (分钟)", 1, 120),
            ("short_break", "短休息 (分钟)", 1, 60),
            ("long_break", "长休息 (分钟)", 1, 120),
            ("long_break_interval", "长休息间隔 (番茄数)", 1, 10),
            ("daily_goal", "每日目标 (番茄数)", 1, 50),
        ]

        self.setting_vars = {}
        for key, label, mn, mx in fields:
            row = tk.Frame(sf, bg=COLORS["card"])
            row.pack(fill="x", padx=20, pady=2)
            tk.Label(row, text=label, font=("Segoe UI", 10),
                     bg=COLORS["card"], fg=COLORS["text_dim"]).pack(side="left")
            var = tk.StringVar(value=str(self.config_data[key]))
            self.setting_vars[key] = var
            spin = tk.Spinbox(row, from_=mn, to=mx, textvariable=var,
                              width=5, font=("Segoe UI", 10),
                              bg=COLORS["bg"], fg=COLORS["text"],
                              buttonbackground=COLORS["bg"],
                              bd=0, highlightthickness=0)
            spin.pack(side="right")

        # 置顶选项
        top_row = tk.Frame(sf, bg=COLORS["card"])
        top_row.pack(fill="x", padx=20, pady=4)
        top_var = tk.BooleanVar(value=self.config_data["always_on_top"])
        self.setting_vars["always_on_top"] = top_var
        tk.Label(top_row, text="窗口置顶", font=("Segoe UI", 10),
                 bg=COLORS["card"], fg=COLORS["text_dim"]).pack(side="left")
        cb = tk.Checkbutton(top_row, variable=top_var, bg=COLORS["card"],
                             activebackground=COLORS["card"], fg=COLORS["text"],
                             selectcolor=COLORS["card"])
        cb.pack(side="right")

        save_btn = tk.Button(sf, text="保存设置", font=("Segoe UI", 10),
                              bg=COLORS["accent"], fg="#fff", bd=0,
                              padx=16, pady=3, cursor="hand2",
                              command=self._save_settings_ui)
        save_btn.pack(pady=(6, 10))

    # ── 设置逻辑 ──
    def _toggle_settings(self):
        if self.settings_visible:
            self.settings_frame.pack_forget()
        else:
            self.settings_frame.pack(fill="x", padx=20, pady=(0, 5))
        self.settings_visible = not self.settings_visible

    def _save_settings_ui(self):
        for key, var in self.setting_vars.items():
            if key == "always_on_top":
                self.config_data[key] = var.get()
            else:
                try:
                    val = int(var.get())
                    if val < 1:
                        val = DEFAULT_CONFIG.get(key, 1)
                    self.config_data[key] = val
                except ValueError:
                    self.config_data[key] = DEFAULT_CONFIG.get(key, 1)
        self._save_config()
        self._apply_always_on_top()
        # 如果没有在运行，重置计时器
        if not self.running:
            self._reset()
        messagebox.showinfo("提示", "设置已保存")

    # ── 核心逻辑 ──
    def _toggle(self):
        if not self.running:
            self._start()
        else:
            self._pause() if not self.paused else self._resume()

    def _start(self):
        self.running = True
        self.paused = False
        self.start_time = time.time() - (self._get_total_seconds() - self.remaining) if self.remaining > 0 else time.time()
        self.btn_start.configure(text="⏸ 暂停")
        self._tick()

    def _pause(self):
        self.paused = True
        if self.timer_id:
            self.root.after_cancel(self.timer_id)
            self.timer_id = None
        self.btn_start.configure(text="▶ 继续")

    def _resume(self):
        self.paused = False
        self.start_time = time.time() - (self._get_total_seconds() - self.remaining)
        self.btn_start.configure(text="⏸ 暂停")
        self._tick()

    def _reset(self):
        if self.timer_id:
            self.root.after_cancel(self.timer_id)
            self.timer_id = None
        self.running = False
        self.paused = False
        self.remaining = self._get_total_seconds()
        self.btn_start.configure(text="▶ 开始")
        self._update_display()

    def _skip_phase(self):
        """跳过当前阶段"""
        if self.timer_id:
            self.root.after_cancel(self.timer_id)
            self.timer_id = None
        self.remaining = 0
        self._on_timer_complete()

    def _tick(self):
        if not self.running or self.paused:
            return
        now = time.time()
        elapsed = now - self.start_time
        total = self._get_total_seconds()
        self.remaining = max(0, total - elapsed)

        self._update_display()

        if self.remaining <= 0:
            self._on_timer_complete()
            return

        self.timer_id = self.root.after(100, self._tick)

    def _on_timer_complete(self):
        """计时器结束时调用"""
        self.running = False
        self.paused = False
        self.btn_start.configure(text="▶ 开始")

        # 播放声音
        self._beep()

        if self.mode == "work":
            self.completed_pomos += 1
            self.today_count += 1
            self._save_today_count()
            self._update_stat_label()

            # 决定是短休息还是长休息
            interval = self.config_data["long_break_interval"]
            if self.completed_pomos % interval == 0:
                self.mode = "long_break"
                break_min = self.config_data["long_break"]
                msg = f"🎉 完成 {self.completed_pomos} 个番茄！\n休息 {break_min} 分钟吧 ☕"
            else:
                self.mode = "short_break"
                break_min = self.config_data["short_break"]
                msg = f"✅ 番茄完成！\n休息 {break_min} 分钟 🌿"
        else:
            self.mode = "work"
            break_min = self.config_data["work"]
            msg = "☕ 休息结束，继续工作！💪"

        self.remaining = self._get_total_seconds()
        self._update_display()

        # 弹窗 + 自动关闭
        self._show_notification(msg)

        if self.mode != "work":
            # 休息结束后自动开始
            auto_start = self.mode
            total = self._get_total_seconds()
            self.root.after(total * 1000, self._auto_switch_to_work)

    def _auto_switch_to_work(self):
        if not self.running and self.mode in ("short_break", "long_break"):
            self.mode = "work"
            self.remaining = self._get_total_seconds()
            self._update_display()
            self._beep()
            self._show_notification("⏰ 休息结束，开始工作！")

    def _beep(self):
        def _play():
            try:
                for _ in range(3):
                    winsound.Beep(880, 300)
                    time.sleep(0.15)
            except Exception:
                pass
        threading.Thread(target=_play, daemon=True).start()

    def _show_notification(self, msg):
        win = tk.Toplevel(self.root)
        W2, H2 = 300, 130
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        win.geometry(f"{W2}x{H2}+{(sw-W2)//2}+{(sh-H2)//2}")
        win.configure(bg=COLORS["card"])
        win.overrideredirect(True)
        win.attributes("-topmost", True)

        tk.Label(win, text=msg, font=("Segoe UI", 12),
                 bg=COLORS["card"], fg=COLORS["text"],
                 wraplength=270, justify="center").pack(expand=True)

        tk.Button(win, text="知道了", font=("Segoe UI", 10),
                  bg=COLORS["accent"], fg="#fff", bd=0,
                  padx=20, pady=4, cursor="hand2",
                  command=win.destroy).pack(pady=(0, 12))

        # 5秒后自动关闭
        win.after(5000, win.destroy)

    # ── 显示 ──
    def _update_display(self):
        mins = int(self.remaining) // 60
        secs = int(self.remaining) % 60
        self.canvas.itemconfigure(self.time_text, text=f"{mins:02d}:{secs:02d}")

        # 模式标签 + 颜色
        if self.mode == "work":
            label = "专注时间"
            color = COLORS["accent"]
        elif self.mode == "short_break":
            label = "短休息"
            color = COLORS["green"]
        else:
            label = "长休息 ☕"
            color = COLORS["yellow"]

        self.canvas.itemconfigure(self.mode_text, text=label)
        self.canvas.itemconfigure(self.ring_id, outline=color)

        # 更新环形进度
        total = self._get_total_seconds()
        progress = self.remaining / total if total > 0 else 0
        extent = 360 * (1 - progress)
        self.canvas.itemconfigure(self.ring_id, extent=extent)

    def _update_stat_label(self):
        goal = self.config_data["daily_goal"]
        self.stat_pomo.configure(
            text=f"今日完成: {self.today_count} / {goal} 个番茄  |  累计: {self.completed_pomos}"
        )

    def _get_total_seconds(self):
        return self.config_data.get(self.mode, 25) * 60

    def _on_close(self):
        if self.running:
            if not messagebox.askyesno("确认", "计时器正在运行，确定退出吗？"):
                return
        if self.timer_id:
            self.root.after_cancel(self.timer_id)
        self._save_config()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    PomodoroApp().run()

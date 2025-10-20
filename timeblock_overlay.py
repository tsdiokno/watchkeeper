
"""
TimeBlock Overlay — Minimal Weekly Time Block Reminder
------------------------------------------------------

This script displays a small on-screen overlay showing the current
time block from a weekly schedule text file.

Features
--------
• Reads a human-readable weekly config (.txt) with 12-hour AM/PM times.
• Frameless, draggable Mini Mode with countdown progress bar and overlay text.
• Full Mode with Start / Stop / Load Config, menus, and labels.
• Persistent settings (always-on-top, autoload last config, mini/full, mini position).
• Transparent-looking overlay text (matches window background) with automatic white/black contrast.

Where things live
-----------------
• Config file: anywhere you choose (load via File → Load Config...)
• Settings file (JSON): ~/.timeblock_overlay/settings.json

Extend / hack ideas
-------------------
• Add color-per-Mode via config's optional “Color: #RRGGBB”.
• Hook global hotkeys using a lib like keyboard/pynput (not included here).
• Add a tiny tray icon (pystray) to toggle modes or exit.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
import os
import sys
import json
import platform
import subprocess
from typing import Tuple, Optional, List

DAY_NAMES = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"]

# ==========================
# Data model for schedule
# ==========================

@dataclass
class Block:
    """A single time block entry parsed from the config."""
    day: str               # e.g., 'Mon'
    start_str: str         # '7:00AM'
    end_str: str           # '8:00AM'
    mode: str = 'Work'
    label: str = ''
    code: str = ''         # optional short code (e.g., DW, BRK)
    color: str = ''        # optional hex color for future use

    def start_dt(self, ref_date: datetime) -> datetime:
        return parse_time_on_date(self.start_str, ref_date)

    def end_dt(self, ref_date: datetime) -> datetime:
        end = parse_time_on_date(self.end_str, ref_date)
        # If end wraps past midnight (e.g., 11PM..1AM), roll to next day.
        if end <= parse_time_on_date(self.start_str, ref_date):
            end += timedelta(days=1)
        return end


def parse_time_12h(t: str) -> datetime:
    """Parse '7:00AM' or '8PM' into a datetime (date part is arbitrary)."""
    t = t.strip().upper().replace(' ', '')
    try:
        return datetime.strptime(t, '%I:%M%p')
    except ValueError:
        return datetime.strptime(t, '%I%p')  # allow '8PM'


def parse_time_on_date(t: str, date: datetime) -> datetime:
    base = parse_time_12h(t)
    return date.replace(hour=base.hour, minute=base.minute, second=0, microsecond=0)


class Schedule:
    """Holds blocks for all days and optional day-level modes."""
    def __init__(self):
        self.blocks = {d: [] for d in DAY_NAMES}   # day -> List[Block]
        self.day_modes = {}                        # day -> 'No Work' etc.

    def add_block(self, day: str, block: Block):
        self.blocks[day].append(block)

    def finalize(self):
        for d in DAY_NAMES:
            self.blocks[d].sort(key=lambda b: parse_time_12h(b.start_str))

    def get_today_blocks(self, now: datetime):
        # Python weekday: Mon=0..Sun=6; map to our label
        py_wd = now.weekday()
        our_day = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][py_wd]
        return self.blocks.get(our_day, []), self.day_modes.get(our_day)


# ==========================
# Config Parser
# ==========================

DAY_HEADER_RE = re.compile(r'^(?P<days>(?:Sun|Mon|Tue|Wed|Thu|Fri|Sat)(?:\s*,\s*(?:Sun|Mon|Tue|Wed|Thu|Fri|Sat))*)\s*:\s*$', re.I)

# Example block line:
# 7:00AM - 8:00AM | Mode: Deep Work | Label: Design | Code: DW | Color: #3366FF
BLOCK_RE = re.compile(
    r'^\s*(?P<start>\d{1,2}(?::\d{2})?\s*[APMapm]{2})\s*-\s*(?P<end>\d{1,2}(?::\d{2})?\s*[APMapm]{2})'
    r'(?:\s*\|\s*Mode:\s*(?P<mode>[^|]+))?'
    r'(?:\s*\|\s*Label:\s*(?P<label>[^|]+))?'
    r'(?:\s*\|\s*Code:\s*(?P<code>[^|]+))?'
    r'(?:\s*\|\s*Color:\s*(?P<color>#[0-9A-Fa-f]{6}))?\s*$'
)

DAY_MODE_RE = re.compile(r'^\s*Mode\s*:\s*(?P<mode>.+?)\s*$', re.I)


def parse_config_file(path: str) -> Schedule:
    """Parse a weekly text config into a Schedule object."""
    sch = Schedule()
    current_days: List[str] = []

    with open(path, 'r', encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#'):
                continue

            # Day header line?
            m = DAY_HEADER_RE.match(line)
            if m:
                day_list = [d.strip().title() for d in m.group('days').split(',')]
                for d in day_list:
                    if d not in DAY_NAMES:
                        raise ValueError(f'Unknown day name {d!r}')
                current_days = day_list
                continue

            if current_days:
                # Day-level directive like "Mode: No Work"
                dm = DAY_MODE_RE.match(line)
                if dm:
                    mode = dm.group('mode').strip()
                    for d in current_days:
                        sch.day_modes[d] = mode
                    continue

                # Time block line
                bm = BLOCK_RE.match(line)
                if bm:
                    gd = bm.groupdict()
                    start = gd['start'].replace(' ', '')
                    end = gd['end'].replace(' ', '')
                    # Validate times right away for good error reporting
                    parse_time_12h(start)
                    parse_time_12h(end)
                    for d in current_days:
                        sch.add_block(d, Block(
                            day=d,
                            start_str=start,
                            end_str=end,
                            mode=(gd.get('mode') or 'Work').strip(),
                            label=(gd.get('label') or '').strip(),
                            code=(gd.get('code') or '').strip(),
                            color=(gd.get('color') or '').strip(),
                        ))
                    continue

                raise ValueError(f'Could not parse line: {line!r}')
            else:
                raise ValueError(f'Line outside a day section: {line!r}')

    sch.finalize()
    return sch


# ==========================
# Settings (JSON) helpers
# ==========================

def settings_dir() -> str:
    home = os.path.expanduser('~')
    path = os.path.join(home, '.timeblock_overlay')
    os.makedirs(path, exist_ok=True)
    return path

def settings_path() -> str:
    return os.path.join(settings_dir(), 'settings.json')

DEFAULT_SETTINGS = {
    'always_on_top': True,
    'start_with_startup': False,
    'autoload_last_config': True,
    'last_config_path': '',
    'mini_mode': False,
    'mini_pos': [100, 100],  # default position when entering frameless mini
}

def load_settings() -> dict:
    try:
        with open(settings_path(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {**DEFAULT_SETTINGS, **data}
    except Exception:
        return DEFAULT_SETTINGS.copy()

def save_settings(s: dict) -> None:
    try:
        with open(settings_path(), 'w', encoding='utf-8') as f:
            json.dump(s, f, indent=2)
    except Exception as e:
        print('Failed to save settings:', e)

def script_abs_path() -> str:
    return os.path.abspath(sys.argv[0])


# ==========================
# OS startup integration
# ==========================

def enable_startup(app_name='TimeBlockOverlay'):
    """Register the script to start with OS login (best-effort)."""
    system = platform.system()
    exe = sys.executable
    script = script_abs_path()

    try:
        if system == 'Windows':
            startup_dir = os.path.join(os.getenv('APPDATA'), r'Microsoft\Windows\Start Menu\Programs\Startup')
            os.makedirs(startup_dir, exist_ok=True)
            vbs_path = os.path.join(startup_dir, f'{app_name}.vbs')
            pythonw = exe.replace('python.exe', 'pythonw.exe') if exe.lower().endswith('python.exe') else exe
            cmd = f'"{pythonw}" "{script}"'
            vbs = 'Set WshShell = CreateObject("WScript.Shell")\nWshShell.Run "' + cmd + '", 0\n'
            with open(vbs_path, 'w', encoding='utf-8') as f:
                f.write(vbs)
            return True, f'Startup enabled via {vbs_path}'
        elif system == 'Darwin':
            plist_dir = os.path.expanduser('~/Library/LaunchAgents')
            os.makedirs(plist_dir, exist_ok=True)
            label = f'com.user.{app_name.lower()}'
            plist_path = os.path.join(plist_dir, f'{label}.plist')
            python_bin = exe
            plist = '<?xml version="1.0" encoding="UTF-8"?>\n' +                     '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n' +                     '<plist version="1.0">\n  <dict>\n' +                     '    <key>Label</key><string>' + label + '</string>\n' +                     '    <key>ProgramArguments</key>\n    <array>\n' +                     '      <string>' + python_bin + '</string>\n' +                     '      <string>' + script + '</string>\n' +                     '    </array>\n' +                     '    <key>RunAtLoad</key><true/>\n' +                     '    <key>KeepAlive</key><false/>\n' +                     '    <key>WorkingDirectory</key><string>' + os.path.dirname(script) + '</string>\n' +                     '  </dict>\n</plist>'
            with open(plist_path, 'w', encoding='utf-8') as f:
                f.write(plist)
            try:
                subprocess.run(['launchctl', 'load', plist_path], check=False)
            except Exception:
                pass
            return True, f'Startup enabled via {plist_path}'
        else:
            autostart_dir = os.path.expanduser('~/.config/autostart')
            os.makedirs(autostart_dir, exist_ok=True)
            desktop_path = os.path.join(autostart_dir, f'{app_name}.desktop')
            desktop = '#!/usr/bin/env xdg-open\n[Desktop Entry]\nType=Application\nName=' + app_name + '\nExec="' + exe + '" "' + script + '"\nX-GNOME-Autostart-enabled=true\n'
            with open(desktop_path, 'w', encoding='utf-8') as f:
                f.write(desktop)
            return True, f'Startup enabled via {desktop_path}'
    except Exception as e:
        return False, f'Failed to enable startup: {e}'

def disable_startup(app_name='TimeBlockOverlay'):
    """Remove OS login start entries (best-effort)."""
    system = platform.system()
    try:
        if system == 'Windows':
            startup_dir = os.path.join(os.getenv('APPDATA'), r'Microsoft\Windows\Start Menu\Programs\Startup')
            vbs_path = os.path.join(startup_dir, f'{app_name}.vbs')
            if os.path.exists(vbs_path):
                os.remove(vbs_path)
            return True, 'Startup disabled.'
        elif system == 'Darwin':
            plist_dir = os.path.expanduser('~/Library/LaunchAgents')
            label = f'com.user.{app_name.lower()}'
            plist_path = os.path.join(plist_dir, f'{label}.plist')
            if os.path.exists(plist_path):
                try:
                    subprocess.run(['launchctl', 'unload', plist_path], check=False)
                except Exception:
                    pass
                os.remove(plist_path)
            return True, 'Startup disabled.'
        else:
            desktop_path = os.path.expanduser(f'~/.config/autostart/{app_name}.desktop')
            if os.path.exists(desktop_path):
                os.remove(desktop_path)
            return True, 'Startup disabled.'
    except Exception as e:
        return False, f'Failed to disable startup: {e}'


# ==========================
# Tk helpers (colors, geometry)
# ==========================

def tkcolor_to_hex(widget: tk.Widget, color: str) -> str:
    """Convert any Tk color name to #RRGGBB."""
    try:
        r, g, b = widget.winfo_rgb(color)  # 0..65535
        return f"#{r//256:02x}{g//256:02x}{b//256:02x}"
    except Exception:
        # Fallback if Tk can't parse (already hex?)
        if isinstance(color, str) and color.startswith('#') and len(color) == 7:
            return color
        return '#808080'  # neutral gray fallback

def contrast_color(hex_color: str) -> str:
    """Return '#000000' (black) or '#FFFFFF' (white) for best contrast."""
    hex_color = hex_color.lstrip('#')
    try:
        r = int(hex_color[0:2], 16) / 255.0
        g = int(hex_color[2:4], 16) / 255.0
        b = int(hex_color[4:6], 16) / 255.0
    except Exception:
        r = g = b = 0.5
    luminance = 0.299 * r + 0.587 * g + 0.114 * b
    return '#000000' if luminance > 0.5 else '#FFFFFF'


# ==========================
# Main App
# ==========================

class TimeBlockApp:
    """Main application managing UI, schedule engine, and settings."""
    TICK_MS = 250
    MINI_W = 320
    MINI_H = 40

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title('Time Block Overlay')
        self.root.geometry('400x260')
        self.root.resizable(False, False)

        # --- Settings
        self.settings = load_settings()

        # Respect global always-on-top from settings
        self.root.attributes('-topmost', bool(self.settings.get('always_on_top', True)))

        self.schedule: Optional[Schedule] = None
        self.current_file: Optional[str] = None
        self.running: bool = False

        # --- Menus (only shown in Full Mode)
        self.menubar = tk.Menu(root)

        file_menu = tk.Menu(self.menubar, tearoff=0)
        file_menu.add_command(label='Load Config...', command=self.on_load)
        file_menu.add_separator()
        file_menu.add_command(label='Exit', command=self.on_exit)
        self.menubar.add_cascade(label='File', menu=file_menu)

        self.always_on_top_var = tk.BooleanVar(value=self.settings.get('always_on_top', True))
        self.autoload_var = tk.BooleanVar(value=self.settings.get('autoload_last_config', True))
        self.startup_var = tk.BooleanVar(value=self.settings.get('start_with_startup', False))

        settings_menu = tk.Menu(self.menubar, tearoff=0)
        settings_menu.add_checkbutton(label='Always on top', variable=self.always_on_top_var, command=self.toggle_always_on_top)
        settings_menu.add_checkbutton(label='Autoload last config', variable=self.autoload_var, command=self.toggle_autoload)
        settings_menu.add_checkbutton(label='Start with system startup', variable=self.startup_var, command=self.toggle_startup)
        self.menubar.add_cascade(label='Settings', menu=settings_menu)

        help_menu = tk.Menu(self.menubar, tearoff=0)
        help_menu.add_command(label='Open settings file', command=lambda: self.open_path(settings_path()))
        self.menubar.add_cascade(label='Help', menu=help_menu)

        root.config(menu=self.menubar)

        # --- Main controls & labels (Full Mode)
        self.btn_frame = tk.Frame(root)
        self.btn_frame.pack(pady=8)

        self.btn_load = tk.Button(self.btn_frame, text='Load Config', command=self.on_load)
        self.btn_load.grid(row=0, column=0, padx=4)

        self.btn_start = tk.Button(self.btn_frame, text='Start', command=self.on_start, state='disabled')
        self.btn_start.grid(row=0, column=1, padx=4)

        self.btn_stop = tk.Button(self.btn_frame, text='Stop', command=self.on_stop, state='disabled')
        self.btn_stop.grid(row=0, column=2, padx=4)

        self.title_label = tk.Label(root, text='No config loaded', font=('Segoe UI', 12, 'bold'))
        self.title_label.pack(pady=(8,2))

        self.block_label = tk.Label(root, text='—', font=('Segoe UI', 11))
        self.block_label.pack(pady=2)

        self.time_label = tk.Label(root, text='', font=('Consolas', 11))
        self.time_label.pack(pady=2)

        self.progress = ttk.Progressbar(root, length=340, mode='determinate')
        self.progress.pack(pady=8)

        self.next_label = tk.Label(root, text='', font=('Segoe UI', 10))
        self.next_label.pack(pady=2)

        # --- Mini/Full toggle button (always visible)
        self.is_mini = bool(self.settings.get('mini_mode', False))
        self.toggle_btn = tk.Button(root, text='🗕' if not self.is_mini else '🗖', command=self.toggle_mode, bd=0, font=('Segoe UI', 10))
        self.toggle_btn.place(relx=1.0, x=-6, y=4, anchor='ne')

        # --- Mini overlay label created on-demand (transparent look by matching bg)
        self.progress_overlay_label: Optional[tk.Label] = None

        # --- Drag state for frameless mini window
        self._drag_origin: Optional[Tuple[int,int]] = None

        # --- Autoload last config if configured
        if self.settings.get('autoload_last_config') and self.settings.get('last_config_path'):
            last = self.settings['last_config_path']
            if os.path.exists(last):
                self.load_config(last)

        # --- Restore last UI mode
        if self.is_mini:
            self.enter_mini_mode()
        else:
            self.exit_mini_mode(initial=True)

    # ==========================
    # Settings actions
    # ==========================

    def toggle_always_on_top(self):
        val = bool(self.always_on_top_var.get())
        self.root.attributes('-topmost', val)
        self.settings['always_on_top'] = val
        save_settings(self.settings)

    def toggle_autoload(self):
        val = bool(self.autoload_var.get())
        self.settings['autoload_last_config'] = val
        save_settings(self.settings)

    def toggle_startup(self):
        val = bool(self.startup_var.get())
        if val:
            ok, msg = enable_startup()
            if not ok:
                messagebox.showwarning('Startup', msg)
                self.startup_var.set(False)
                val = False
        else:
            ok, msg = disable_startup()
            if not ok:
                messagebox.showwarning('Startup', msg)
                self.startup_var.set(True)
                val = True
        self.settings['start_with_startup'] = val
        save_settings(self.settings)

    def open_path(self, path: str):
        try:
            if platform.system() == 'Windows':
                os.startfile(path)
            elif platform.system() == 'Darwin':
                subprocess.run(['open', path], check=False)
            else:
                subprocess.run(['xdg-open', path], check=False)
        except Exception as e:
            messagebox.showwarning('Open', f'Could not open: {e}')

    # ==========================
    # File / Load
    # ==========================

    def on_load(self):
        fp = filedialog.askopenfilename(
            title='Select schedule config',
            filetypes=[('Text files','*.txt'), ('All files','*.*')]
        )
        if not fp:
            return
        self.load_config(fp)

    def load_config(self, fp: str):
        try:
            sch = parse_config_file(fp)
        except Exception as e:
            messagebox.showerror('Config error', str(e))
            return

        self.schedule = sch
        self.current_file = fp
        self.title_label.config(text=f'Loaded: {os.path.basename(fp)} ✅')
        self.btn_start.config(state='normal')
        self.block_label.config(text='Ready')
        self.time_label.config(text='')
        self.progress['value'] = 0
        self.next_label.config(text='')

        # Persist last config path
        self.settings['last_config_path'] = fp
        save_settings(self.settings)

    # ==========================
    # Engine controls
    # ==========================

    def on_start(self):
        if not self.schedule:
            return
        self.running = True
        self.btn_start.config(state='disabled')
        self.btn_stop.config(state='normal')
        self.tick()

    def on_stop(self):
        self.running = False
        self.btn_start.config(state='normal')
        self.btn_stop.config(state='disabled')

    def on_exit(self):
        self.root.destroy()

    # ==========================
    # Engine loop
    # ==========================

    def tick(self):
        now = datetime.now()
        if not self.running:
            return

        blocks_today, day_mode = self.schedule.get_today_blocks(now) if self.schedule else ([], None)

        # Day-level No Work guard
        if day_mode and day_mode.lower() in ('no work','off','rest','sabbath'):
            self.set_idle(f'{day_mode} — no blocks today.')
            self.root.after(self.TICK_MS, self.tick)
            return

        # Determine active or next
        active = None
        next_block = None

        for b in blocks_today:
            start = b.start_dt(now)
            end = b.end_dt(now)
            if start <= now < end:
                active = (b, start, end)
                break
            if now < start:
                next_block = next_block or (b, start, end)

        if active:
            b, start, end = active
            self.show_active(b, start, end, now, next_block)
        else:
            if next_block:
                b, start, end = next_block
                until = start - now
                self.show_waiting(b, until)
            else:
                self.set_idle('Done for today.')

        self.root.after(self.TICK_MS, self.tick)

    # ==========================
    # UI rendering states
    # ==========================

    def show_active(self, b: Block, start: datetime, end: datetime, now: datetime, next_block):
        total = (end - start).total_seconds()
        elapsed = (now - start).total_seconds()
        remaining = total - elapsed

        title = b.label if b.label else b.mode
        self.block_label.config(text=f'{title}  [{b.mode}]')
        self.time_label.config(text=f'Ends {end.strftime("%I:%M%p").lstrip("0")}  ·  {format_hms(remaining)} left')
        self.progress['maximum'] = max(total, 1)
        self.progress['value'] = max(elapsed, 0)

        if next_block:
            nb, ns, ne = next_block
            nxt_title = nb.label if nb.label else nb.mode
            self.next_label.config(text=f'Next: {nxt_title} @ {ns.strftime("%I:%M%p").lstrip("0")}')
        else:
            self.next_label.config(text='')

        # Mini overlay text + adaptive contrast
        if self.is_mini and self.progress_overlay_label is not None:
            if next_block:
                nb, ns, ne = next_block
                nxt_title = nb.label if nb.label else nb.mode
                nxt_time = ns.strftime('%I:%M%p').lstrip('0')
                overlay = f'{title} · {format_hms(remaining)} left — Next: {nxt_title} {nxt_time}'
            else:
                overlay = f'{title} · {format_hms(remaining)} left'
            self.progress_overlay_label.config(text=overlay)
            self._apply_overlay_contrast()

    def show_waiting(self, b: Block, until: timedelta):
        title = b.label if b.label else b.mode
        self.block_label.config(text=f'Next: {title}')
        self.time_label.config(text=f'Starts in {format_hms(until.total_seconds())}')
        window = max(60.0, min(900.0, until.total_seconds()))  # cap 15m preview
        self.progress['maximum'] = window
        self.progress['value'] = max(0.0, min(window, window - until.total_seconds()))
        self.next_label.config(text='')

        if self.is_mini and self.progress_overlay_label is not None:
            self.progress_overlay_label.config(text=f'Next: {title} · starts in {format_hms(until.total_seconds())}')
            self._apply_overlay_contrast()

    def set_idle(self, msg: str):
        self.block_label.config(text=msg)
        self.time_label.config(text='')
        self.progress['maximum'] = 1
        self.progress['value'] = 0
        self.next_label.config(text='')

        if self.is_mini and self.progress_overlay_label is not None:
            self.progress_overlay_label.config(text=msg)
            self._apply_overlay_contrast()

    # ==========================
    # Mini / Full Mode
    # ==========================

    def toggle_mode(self):
        """Switch between Full Mode and frameless Mini Mode."""
        if self.is_mini:
            self.exit_mini_mode()
        else:
            self.enter_mini_mode()
        self.settings['mini_mode'] = self.is_mini
        save_settings(self.settings)

    def enter_mini_mode(self):
        """Switch to frameless, draggable, compact overlay."""
        # Hide menubar and full controls
        self.root.config(menu='')
        try:
            self.btn_frame.pack_forget()
            self.title_label.pack_forget()
            self.block_label.pack_forget()
            self.time_label.pack_forget()
            self.next_label.pack_forget()
            self.progress.pack_forget()
        except Exception:
            pass

        # Apply frameless window
        self.root.overrideredirect(True)

        # Set size + restore last position
        x, y = self._safe_mini_pos()
        self.root.geometry(f'{self.MINI_W}x{self.MINI_H}+{x}+{y}')

        # Re-pack progress to fill the tiny window
        self.progress.pack(fill='both', expand=True, padx=6, pady=6)

        # Create overlay label if missing (transparent look by matching bg)
        if self.progress_overlay_label is None:
            # Match label background to window to appear transparent over the bar
            bg = self.root.cget('bg')
            self.progress_overlay_label = tk.Label(self.root, text='', font=('Segoe UI', 9), bg=bg)
            self.progress_overlay_label.place(relx=0.5, rely=0.5, anchor='center')

            # Bind drag-to-move on both the bar and the label
            self.progress.bind('<ButtonPress-1>', self._start_move)
            self.progress.bind('<B1-Motion>', self._do_move)
            self.progress.bind('<ButtonRelease-1>', self._end_move)
            self.progress_overlay_label.bind('<ButtonPress-1>', self._start_move)
            self.progress_overlay_label.bind('<B1-Motion>', self._do_move)
            self.progress_overlay_label.bind('<ButtonRelease-1>', self._end_move)

        # Ensure toggle button visible and pinned
        self.toggle_btn.config(text='🗖')
        self.toggle_btn.lift()

        self.is_mini = True
        self._apply_overlay_contrast()

    def exit_mini_mode(self, initial: bool = False):
        """Restore full, decorated window and standard layout."""
        # Stop frameless
        self.root.overrideredirect(False)

        # Restore menu bar
        self.root.config(menu=self.menubar)

        # Remove overlay label for a clean full layout
        if self.progress_overlay_label is not None:
            try:
                self.progress_overlay_label.destroy()
            except Exception:
                pass
            self.progress_overlay_label = None

        # Restore normal geometry and widget layout
        self.root.geometry('400x260')
        if not initial:
            self.btn_frame.pack(pady=8)
            self.title_label.pack(pady=(8,2))
            self.block_label.pack(pady=2)
            self.time_label.pack(pady=2)
            self.progress.pack(pady=8)
            self.next_label.pack(pady=2)

        self.toggle_btn.config(text='🗕')
        self.toggle_btn.lift()
        self.is_mini = False

    # ==========================
    # Drag-to-move for frameless mini
    # ==========================

    def _start_move(self, event):
        """Remember click origin relative to window for dragging."""
        self._drag_origin = (event.x_root, event.y_root)

    def _do_move(self, event):
        """Move window by delta from original mouse-down position."""
        if not self._drag_origin:
            return
        ox, oy = self._drag_origin
        dx = event.x_root - ox
        dy = event.y_root - oy
        cur_x = self.root.winfo_x()
        cur_y = self.root.winfo_y()
        new_x = cur_x + dx
        new_y = cur_y + dy
        self.root.geometry(f'+{new_x}+{new_y}')
        # Update origin for smooth continuous drag
        self._drag_origin = (event.x_root, event.y_root)

    def _end_move(self, event):
        """Persist final mini window position at drag end."""
        self._drag_origin = None
        # Save current top-left corner
        pos = [self.root.winfo_x(), self.root.winfo_y()]
        self.settings['mini_pos'] = pos
        save_settings(self.settings)

    def _safe_mini_pos(self) -> Tuple[int, int]:
        """Return a sane on-screen mini position from settings, with a fallback."""
        try:
            x, y = self.settings.get('mini_pos', [100, 100])
            # Basic sanity clamp: avoid huge negatives
            if not isinstance(x, int) or not isinstance(y, int):
                return (100, 100)
            # We can't query screen geometry reliably across platforms here,
            # but clamp to non-negative as a minimal safeguard.
            return (max(0, x), max(0, y))
        except Exception:
            return (100, 100)

    # ==========================
    # Overlay contrast handling
    # ==========================

    def _apply_overlay_contrast(self):
        """Choose white/black overlay text based on background luminance."""
        if not self.progress_overlay_label:
            return
        # Try to detect a reasonable background color for contrast.
        # We use the window background (closest to 'transparent') as our base.
        bg_color_name = self.root.cget('bg')
        bg_hex = tkcolor_to_hex(self.root, bg_color_name)
        fg = contrast_color(bg_hex)
        self.progress_overlay_label.config(fg=fg)

    # ==========================
    # Helpers
    # ==========================

def format_hms(seconds: float) -> str:
    seconds = int(round(max(0, seconds)))
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    if h > 0:
        return f'{h}h {m}m {s}s'
    if m > 0:
        return f'{m}m {s}s'
    return f'{s}s'


# ==========================
# Main entry
# ==========================

def main():
    root = tk.Tk()
    app = TimeBlockApp(root)
    root.mainloop()

if __name__ == '__main__':
    main()

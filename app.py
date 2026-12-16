"""
Kerbal Engine Mapper - desktop app (the Python counterpart of GillermooKerbalEngineMapper.mlapp).

    python app.py

Pages (left navigation rail):
  * Engine Plotter     - delta-v vs payload maps of the best rocket for single stage, sausage or
                         asparagus staging, and asparagus-vs-sausage comparison maps.  Hover over a
                         plot to read the rocket at that point.
  * Engines            - choose which engines the optimizers may use (KSP 1 or KSP 2 data).
  * Rocket Planner     - stack a payload and stages, then optimize the whole rocket for lowest
                         mass or lowest cost.  Click a point on the cost/mass chart to inspect it.

Only needs numpy, pandas and matplotlib (tkinter ships with Python).
"""
import os
import sys
import queue
import threading
import traceback
import textwrap

# Data files are read with relative paths, so run from the repository folder
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

import numpy as np
import pandas as pd
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox, filedialog

import matplotlib
matplotlib.use('TkAgg')
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle, Polygon, FancyBboxPatch
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

import plotting as P
from utils import get_allow_engines, get_allow_engines_KSP2
from Rocket import StageSpec, plan_rocket, make_stage_classes

P.use_theme('dark')

# ---------------------------------------------------------------------------------------------- look
BG = '#0d111a'        # window
NAV = '#111622'       # navigation rail
CARD = '#161b26'      # cards (same as the chart surface)
FIELD = '#1e2533'     # inputs
LINE = '#262e3e'      # hairlines
HOVER = '#232b3b'
TEXT = '#e8ecf2'
MUTED = '#8f98a8'
ACCENT = '#f47230'    # KSP orange
ACCENT_HI = '#ff8a4c'

PLOT_TYPES = ('Best rocket map', 'Lightest architecture', 'Asparagus vs sausage · Δv × payload',
              'Asparagus vs sausage · Δv × TWR')
ARCHITECTURES = ('Single stage', 'Sausage', 'Asparagus')
CONDITIONS = {'Sea level': 'asl', 'Vacuum': 'vac'}
STAGE_KINDS = {'Payload': 'Payload', 'Single': 'Linear', 'Sausage': 'Sausage', 'Asparagus': 'Asparagus'}
KIND_COLOR = {'Linear': 0, 'Sausage': 1, 'Asparagus': 2}


def pick_font(*names):
    have = set(tkfont.families())
    return next((n for n in names if n in have), 'TkDefaultFont')


def setup_style(root):
    family = pick_font('Inter', 'Segoe UI', 'SF Pro Text', 'Helvetica Neue', 'Ubuntu', 'Cantarell', 'DejaVu Sans')
    root.configure(bg=BG)
    for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont', 'TkHeadingFont'):
        tkfont.nametofont(name).configure(family=family, size=10)
    fonts = dict(
        title=tkfont.Font(family=family, size=16, weight='bold'),
        h2=tkfont.Font(family=family, size=13, weight='bold'),
        section=tkfont.Font(family=family, size=8, weight='bold'),
        stat=tkfont.Font(family=family, size=18, weight='bold'),
        small=tkfont.Font(family=family, size=9),
        nav=tkfont.Font(family=family, size=11),
        button=tkfont.Font(family=family, size=10, weight='bold'),
    )
    st = ttk.Style(root)
    st.theme_use('clam')
    st.configure('.', background=CARD, foreground=TEXT, fieldbackground=FIELD, bordercolor=LINE,
                 lightcolor=LINE, darkcolor=LINE, troughcolor=FIELD, focuscolor=ACCENT, insertcolor=TEXT,
                 selectbackground=ACCENT, selectforeground='white')
    st.configure('Bg.TFrame', background=BG)
    st.configure('Nav.TFrame', background=NAV)
    st.configure('Card.TFrame', background=CARD)
    st.configure('TLabel', background=CARD, foreground=TEXT)
    st.configure('Muted.TLabel', background=CARD, foreground=MUTED)
    st.configure('Small.TLabel', background=CARD, foreground=MUTED, font=fonts['small'])
    st.configure('Section.TLabel', background=CARD, foreground=MUTED, font=fonts['section'])
    st.configure('H2.TLabel', background=CARD, foreground=TEXT, font=fonts['h2'])
    st.configure('Title.TLabel', background=BG, foreground=TEXT, font=fonts['title'])
    st.configure('Sub.TLabel', background=BG, foreground=MUTED)
    st.configure('Stat.TLabel', background=CARD, foreground=TEXT, font=fonts['stat'])
    st.configure('NavMuted.TLabel', background=NAV, foreground=MUTED, font=fonts['small'])

    st.configure('TEntry', fieldbackground=FIELD, foreground=TEXT, padding=(8, 5), bordercolor=LINE,
                 lightcolor=FIELD, darkcolor=FIELD)
    st.map('TEntry', bordercolor=[('focus', ACCENT)], lightcolor=[('focus', ACCENT)])
    st.configure('TCombobox', fieldbackground=FIELD, background=FIELD, foreground=TEXT, arrowcolor=MUTED,
                 padding=(8, 4), bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD)
    st.map('TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', TEXT)],
           selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', TEXT)],
           bordercolor=[('focus', ACCENT)], arrowcolor=[('active', TEXT)])
    root.option_add('*TCombobox*Listbox.background', FIELD)
    root.option_add('*TCombobox*Listbox.foreground', TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
    root.option_add('*TCombobox*Listbox.selectForeground', 'white')
    root.option_add('*TCombobox*Listbox.borderWidth', 0)

    st.configure('Accent.TButton', background=ACCENT, foreground='white', font=fonts['button'], padding=(14, 9),
                 borderwidth=0, bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT, focusthickness=0)
    st.map('Accent.TButton', background=[('disabled', '#5a3a2a'), ('pressed', '#d85f22'), ('active', ACCENT_HI)],
           foreground=[('disabled', '#b89a8a')], lightcolor=[('active', ACCENT_HI)], darkcolor=[('active', ACCENT_HI)])
    st.configure('Ghost.TButton', background=FIELD, foreground=TEXT, padding=(12, 7), borderwidth=0,
                 bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD, focusthickness=0)
    st.map('Ghost.TButton', background=[('pressed', LINE), ('active', HOVER)],
           lightcolor=[('active', HOVER)], darkcolor=[('active', HOVER)])
    st.configure('Nav.TButton', background=NAV, foreground=MUTED, font=fonts['nav'], anchor='w', padding=(18, 11),
                 borderwidth=0, bordercolor=NAV, lightcolor=NAV, darkcolor=NAV, focusthickness=0)
    st.map('Nav.TButton', background=[('active', HOVER)], foreground=[('active', TEXT)],
           lightcolor=[('active', HOVER)], darkcolor=[('active', HOVER)])
    st.configure('NavOn.TButton', background=HOVER, foreground=TEXT, font=fonts['nav'], anchor='w', padding=(18, 11),
                 borderwidth=0, bordercolor=HOVER, lightcolor=HOVER, darkcolor=HOVER, focusthickness=0)

    # Segmented control: radiobuttons drawn as flat buttons
    st.layout('Seg.TRadiobutton', [('Radiobutton.padding', {'sticky': 'nswe', 'children': [
        ('Radiobutton.label', {'sticky': 'nswe'})]})])
    st.configure('Seg.TRadiobutton', background=FIELD, foreground=MUTED, padding=(10, 6), anchor='center')
    st.map('Seg.TRadiobutton', background=[('selected', ACCENT), ('active', HOVER)],
           foreground=[('selected', 'white'), ('active', TEXT)])

    st.configure('TCheckbutton', background=CARD, foreground=TEXT, indicatorbackground=FIELD,
                 indicatorforeground='white', indicatormargin=(0, 0, 8, 0), focusthickness=0)
    st.map('TCheckbutton', indicatorbackground=[('selected', ACCENT), ('active', HOVER)],
           background=[('active', CARD)])
    st.configure('Chip.TFrame', background=FIELD)
    st.configure('Chip.TCheckbutton', background=FIELD, foreground=TEXT, indicatorbackground=CARD,
                 indicatorforeground='white', indicatormargin=(0, 0, 8, 0), font=fonts['button'], focusthickness=0)
    st.map('Chip.TCheckbutton', indicatorbackground=[('selected', ACCENT)], indicatorforeground=[('selected', ACCENT)],
           background=[('active', FIELD)])
    st.configure('Chip.TLabel', background=FIELD, foreground=MUTED, font=fonts['small'])

    st.configure('Horizontal.TProgressbar', background=ACCENT, troughcolor=FIELD, bordercolor=FIELD,
                 lightcolor=ACCENT, darkcolor=ACCENT, thickness=4)
    st.configure('Treeview', background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=28,
                 bordercolor=CARD, borderwidth=0)
    st.map('Treeview', background=[('selected', HOVER)], foreground=[('selected', TEXT)])
    st.configure('Treeview.Heading', background=CARD, foreground=MUTED, font=fonts['section'], relief='flat',
                 bordercolor=LINE, lightcolor=CARD, darkcolor=CARD, padding=(6, 6))
    st.map('Treeview.Heading', background=[('active', CARD)])
    st.configure('Vertical.TScrollbar', background=FIELD, troughcolor=CARD, bordercolor=CARD, arrowcolor=MUTED,
                 lightcolor=FIELD, darkcolor=FIELD)
    st.configure('TSeparator', background=LINE)
    return fonts


def card(parent, **kw):
    """A padded card frame."""
    f = ttk.Frame(parent, style='Card.TFrame', padding=kw.pop('padding', 16))
    return f


# ---------------------------------------------------------------------------------------------- worker
class Worker:
    """Runs one job at a time in a background thread and hands results back to the Tk loop."""

    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.busy = False
        self.root.after(100, self._poll)

    def run(self, job, on_done, on_progress=None):
        if self.busy:
            messagebox.showinfo('Busy', 'A calculation is already running.')
            return False
        self.busy = True
        self._on_done, self._on_progress = on_done, on_progress

        def target():
            try:
                res = job(lambda p: self.q.put(('progress', p)))
                self.q.put(('done', res))
            except Exception as exc:  # report any solver error in the GUI
                self.q.put(('error', (exc, traceback.format_exc())))
        threading.Thread(target=target, daemon=True).start()
        return True

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == 'progress' and self._on_progress:
                    self._on_progress(val)
                elif kind == 'done':
                    self.busy = False
                    self._on_done(val, None)
                elif kind == 'error':
                    self.busy = False
                    self._on_done(None, val)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)


# ---------------------------------------------------------------------------------------------- form
class Form:
    """Rows of labelled inputs in a two-column grid; rows can be hidden by name."""

    def __init__(self, parent):
        self.frame = parent
        self.frame.columnconfigure(1, weight=1)
        self.vars, self.rows, self.labels, self.row = {}, {}, {}, 0

    def _add(self, name, widgets):
        self.rows.setdefault(name, []).extend(widgets)

    def section(self, text):
        lab = ttk.Label(self.frame, text=text.upper(), style='Section.TLabel')
        lab.grid(row=self.row, column=0, columnspan=2, sticky='w', pady=(14, 4))
        self.row += 1
        return lab

    def entry(self, name, label, value, unit=''):
        var = tk.StringVar(value=str(value))
        lab = ttk.Label(self.frame, text=label, style='Muted.TLabel')
        ent = ttk.Entry(self.frame, textvariable=var, width=11, justify='right')
        lab.grid(row=self.row, column=0, sticky='w', pady=3, padx=(0, 10))
        ent.grid(row=self.row, column=1, sticky='ew', pady=3)
        widgets = [lab, ent]
        if unit:
            u = ttk.Label(self.frame, text=unit, style='Small.TLabel', width=4)
            u.grid(row=self.row, column=2, sticky='w', padx=(6, 0))
            widgets.append(u)
        self.vars[name], self.labels[name] = var, label
        self._add(name, widgets)
        self.row += 1
        return var

    def combo(self, name, label, values, value=None, command=None):
        var = tk.StringVar(value=value or values[0])
        lab = ttk.Label(self.frame, text=label, style='Muted.TLabel')
        cb = ttk.Combobox(self.frame, textvariable=var, values=list(values), state='readonly')
        lab.grid(row=self.row, column=0, columnspan=3, sticky='w', pady=(3, 2))
        cb.grid(row=self.row + 1, column=0, columnspan=3, sticky='ew', pady=(0, 4))
        if command:
            cb.bind('<<ComboboxSelected>>', lambda e: command())
        self.vars[name], self.labels[name] = var, label
        self._add(name, [lab, cb])
        self.row += 2
        return var

    def seg(self, name, label, values, value=None, command=None):
        var = tk.StringVar(value=value or values[0])
        widgets = []
        if label:
            lab = ttk.Label(self.frame, text=label, style='Muted.TLabel')
            lab.grid(row=self.row, column=0, columnspan=3, sticky='w', pady=(3, 2))
            widgets.append(lab)
            self.row += 1
        box = ttk.Frame(self.frame, style='Card.TFrame')
        box.grid(row=self.row, column=0, columnspan=3, sticky='ew', pady=(0, 4))
        for k, v in enumerate(values):
            box.columnconfigure(k, weight=1, uniform=name)
            ttk.Radiobutton(box, text=v, value=v, variable=var, style='Seg.TRadiobutton',
                            command=command).grid(row=0, column=k, sticky='ew', padx=(0 if k == 0 else 2, 0))
        widgets.append(box)
        self.vars[name], self.labels[name] = var, label or name
        self._add(name, widgets)
        self.row += 1
        return var

    def show(self, name, on):
        for w in self.rows[name]:
            w.grid() if on else w.grid_remove()

    def get(self, name):
        return self.vars[name].get()

    def num(self, name, kind=float, lo=None):
        txt = self.vars[name].get().strip()
        label = self.labels[name]
        try:
            v = int(float(txt)) if kind is int else float(txt)
        except ValueError:
            raise ValueError(f'"{label}" must be a number (got "{txt}")')
        if lo is not None and v < lo:
            raise ValueError(f'"{label}" must be at least {lo}')
        return v


# ---------------------------------------------------------------------------------------------- app
class EngineMapperApp:
    def __init__(self, root):
        self.root = root
        root.title('Kerbal Engine Mapper')
        root.geometry('1440x900')
        root.minsize(1150, 760)
        self.fonts = setup_style(root)
        self.worker = Worker(root)
        self.allowed = {'KSP1': get_allow_engines(), 'KSP2': get_allow_engines_KSP2()}
        self.engine_vars = {}
        self.hover = None
        self.designs = []
        self.selected = None
        self.specs = []
        self.game = tk.StringVar(value='KSP1')

        shell = ttk.Frame(root, style='Bg.TFrame')
        shell.pack(fill='both', expand=True)
        self._build_nav(shell)
        main = ttk.Frame(shell, style='Bg.TFrame', padding=(22, 16, 22, 18))
        main.pack(side='left', fill='both', expand=True)
        self._build_header(main)
        self.pages_frame = ttk.Frame(main, style='Bg.TFrame')
        self.pages_frame.pack(fill='both', expand=True, pady=(14, 0))
        self.pages = {}
        for key, builder in (('plot', self._build_plotter), ('engines', self._build_engines),
                             ('plan', self._build_planner)):
            page = ttk.Frame(self.pages_frame, style='Bg.TFrame')
            page.place(relx=0, rely=0, relwidth=1, relheight=1)
            builder(page)
            self.pages[key] = page
        self.show_page('plot')

    # ------------------------------------------------------------------ chrome
    def _build_nav(self, parent):
        nav = ttk.Frame(parent, style='Nav.TFrame', width=230)
        nav.pack(side='left', fill='y')
        nav.pack_propagate(False)
        logo = tk.Canvas(nav, width=230, height=96, bg=NAV, highlightthickness=0)
        logo.pack(fill='x')
        # small rocket glyph
        logo.create_polygon(34, 22, 44, 40, 24, 40, fill=TEXT, outline='')
        logo.create_rectangle(26, 40, 42, 66, fill=TEXT, outline='')
        logo.create_polygon(26, 54, 18, 68, 26, 66, fill=ACCENT, outline='')
        logo.create_polygon(42, 54, 50, 68, 42, 66, fill=ACCENT, outline='')
        logo.create_polygon(29, 66, 39, 66, 34, 78, fill=ACCENT, outline='')
        logo.create_text(62, 38, text='Kerbal', anchor='w', fill=TEXT, font=self.fonts['h2'])
        logo.create_text(62, 58, text='Engine Mapper', anchor='w', fill=MUTED, font=self.fonts['nav'])
        ttk.Separator(nav).pack(fill='x', padx=16, pady=(0, 10))
        self.nav_buttons = {}
        for key, text in (('plot', '◎   Engine Plotter'), ('engines', '⚙   Engines'), ('plan', '▲   Rocket Planner')):
            b = ttk.Button(nav, text=text, style='Nav.TButton', command=lambda k=key: self.show_page(k))
            b.pack(fill='x', padx=10, pady=2)
            self.nav_buttons[key] = b
        foot = ttk.Frame(nav, style='Nav.TFrame', padding=(18, 12))
        foot.pack(side='bottom', fill='x')
        ttk.Label(foot, text='GAME DATA', style='NavMuted.TLabel').pack(anchor='w', pady=(0, 4))
        seg = ttk.Frame(foot, style='Nav.TFrame')
        seg.pack(fill='x')
        for k, g in enumerate(('KSP1', 'KSP2')):
            seg.columnconfigure(k, weight=1)
            ttk.Radiobutton(seg, text=g.replace('KSP', 'KSP '), value=g, variable=self.game, style='Seg.TRadiobutton',
                            command=self._game_changed).grid(row=0, column=k, sticky='ew', padx=(0 if k == 0 else 2, 0))
        self.engine_count = ttk.Label(foot, text='', style='NavMuted.TLabel')
        self.engine_count.pack(anchor='w', pady=(8, 0))

    def _build_header(self, parent):
        head = ttk.Frame(parent, style='Bg.TFrame')
        head.pack(fill='x')
        self.page_title = ttk.Label(head, text='', style='Title.TLabel')
        self.page_title.pack(anchor='w')
        self.page_sub = ttk.Label(head, text='', style='Sub.TLabel')
        self.page_sub.pack(anchor='w', pady=(2, 0))

    PAGE_TEXT = {
        'plot': ('Engine Plotter', 'Best engine and staging for every delta-v and payload. Hover the chart to read a point.'),
        'engines': ('Engines', 'Choose which engines the optimizers are allowed to use.'),
        'plan': ('Rocket Planner', 'Stack a payload and stages, then optimize the whole rocket for mass or cost.'),
    }

    def show_page(self, key):
        self.pages[key].tkraise()
        for k, b in self.nav_buttons.items():
            b.configure(style='NavOn.TButton' if k == key else 'Nav.TButton')
        t, s = self.PAGE_TEXT[key]
        self.page_title.configure(text=t)
        self.page_sub.configure(text=s)

    def _game_changed(self):
        self._build_engine_checks()

    def stage_classes(self):
        game = self.game.get()
        allowed = {n: v.get() for n, v in self.engine_vars.items()}
        self.allowed[game] = allowed
        if not any(allowed.values()):
            raise ValueError('No engines are selected on the Engines page')
        return make_stage_classes(allowed, game)

    @staticmethod
    def _show_error(err):
        exc, tb = err
        if isinstance(exc, ValueError):
            messagebox.showerror('Input error', str(exc))
        else:
            messagebox.showerror('Error', f'{exc}\n\n{tb[-1500:]}')

    def _figure_card(self, parent, figsize, toolbar=True):
        """Card holding a matplotlib canvas (dark surface) with an optional toolbar row."""
        fig = Figure(figsize=figsize, dpi=100, facecolor=CARD)
        canvas = FigureCanvasTkAgg(fig, master=parent)
        if toolbar:
            bar = tk.Frame(parent, bg=CARD)
            bar.pack(side='bottom', fill='x')
            tb = NavigationToolbar2Tk(canvas, bar, pack_toolbar=False)
            tb.configure(background=CARD)
            for w in tb.winfo_children():
                for opt, val in (('background', CARD), ('foreground', TEXT), ('highlightbackground', CARD),
                                 ('activebackground', HOVER), ('selectcolor', HOVER), ('bd', 0)):
                    try:
                        w.configure(**{opt: val})
                    except tk.TclError:
                        pass
            for b in getattr(tb, '_buttons', {}).values():   # re-render icons for the dark background
                try:
                    tb._set_image_for_button(b)
                except Exception:
                    pass
            if hasattr(tb, '_message_label'):
                tb._message_label.configure(background=CARD, foreground=MUTED)
            for name in ('Back', 'Forward'):   # Tk draws these stippled while disabled; Home covers it
                if name in getattr(tb, '_buttons', {}):
                    tb._buttons[name].pack_forget()
            tb.update()
            tb.pack(side='left')
        canvas.get_tk_widget().configure(bg=CARD, highlightthickness=0)
        canvas.get_tk_widget().pack(fill='both', expand=True)
        return fig, canvas

    # ------------------------------------------------------------------ plotter page
    def _build_plotter(self, page):
        left = card(page, padding=(18, 8, 18, 16))
        left.pack(side='left', fill='y', padx=(0, 16))
        f = self.pf = Form(left)
        f.section('Plot')
        f.combo('type', 'What to plot', PLOT_TYPES, command=self._plot_enable)
        f.seg('arch', 'Staging', ARCHITECTURES, 'Asparagus', command=self._plot_enable)
        f.seg('cond', 'Flight condition', list(CONDITIONS), 'Vacuum')
        f.seg('opt', 'Optimize for', ('Mass', 'Cost'))
        f.section('Range')
        f.entry('dv_min', 'Min Δv', 100, 'm/s')
        f.entry('dv_max', 'Max Δv', 8000, 'm/s')
        f.entry('pl_min', 'Min payload', 0.1, 't')
        f.entry('pl_max', 'Max payload', 300, 't')
        f.entry('sweep_pl', 'Payload', 10, 't')
        f.entry('sweep_twr', 'Max TWR', 3.0)
        f.entry('twr', 'Required TWR', 1.2)
        f.entry('span', 'Fineness', 120, 'pts')
        self.limits_header = f.section('Engine limits')
        f.entry('max_eng', 'Max engines', 8)
        f.entry('max_tanks', 'Max drop tanks', 5)
        f.entry('max_core', 'Core engines', 8)
        f.entry('max_booster', 'Per booster', 4)
        f.entry('max_pairs', 'Booster pairs', 4)

        btns = ttk.Frame(left, style='Card.TFrame')
        btns.grid(row=f.row, column=0, columnspan=3, sticky='ew', pady=(18, 0))
        btns.columnconfigure(0, weight=3)
        btns.columnconfigure(1, weight=1)
        self.run_btn = ttk.Button(btns, text='Run  ▶', style='Accent.TButton', command=self._run_plot)
        self.run_btn.grid(row=0, column=0, sticky='ew', padx=(0, 6))
        ttk.Button(btns, text='Save', style='Ghost.TButton', command=self._save_plot).grid(row=0, column=1, sticky='ew')
        f.row += 1
        self.progress = ttk.Progressbar(left, maximum=1.0, style='Horizontal.TProgressbar')
        self.progress.grid(row=f.row, column=0, columnspan=3, sticky='ew', pady=(12, 4))
        f.row += 1
        self.status = ttk.Label(left, text='Ready', style='Small.TLabel', wraplength=280)
        self.status.grid(row=f.row, column=0, columnspan=3, sticky='w')

        right = card(page, padding=(10, 10, 10, 6))
        right.pack(side='left', fill='both', expand=True)
        self.readout = ttk.Label(right, text='Hover over the chart to read the rocket at a point.',
                                 style='Muted.TLabel', padding=(8, 6))
        self.readout.pack(side='bottom', fill='x')
        self.fig, self.canvas = self._figure_card(right, (9, 7))
        self.canvas.mpl_connect('motion_notify_event', self._on_hover)
        self._plot_enable()
        self._placeholder()

    def _placeholder(self):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.set_facecolor(CARD)
        ax.text(0.5, 0.54, 'Pick what to plot and press Run', ha='center', va='center', color=TEXT, fontsize=15)
        ax.text(0.5, 0.46, 'Asparagus maps take a few seconds at the default limits', ha='center', va='center',
                color=MUTED, fontsize=10)
        ax.set_axis_off()
        self.canvas.draw_idle()

    def _plot_enable(self):
        f, t, arch = self.pf, self.pf.get('type'), self.pf.get('arch')
        best, sweep = t == PLOT_TYPES[0], t == PLOT_TYPES[3]
        f.show('arch', best)
        f.show('opt', best and arch == 'Single stage')
        for n in ('pl_min', 'pl_max', 'twr'):
            f.show(n, not sweep)
        for n in ('sweep_pl', 'sweep_twr'):
            f.show(n, sweep)
        f.show('max_eng', not best or arch in ('Single stage', 'Sausage'))
        f.show('max_tanks', not best or arch == 'Sausage')
        for n in ('max_core', 'max_booster', 'max_pairs'):
            f.show(n, not best or arch == 'Asparagus')

    def _plot_inputs(self):
        f = self.pf
        p = dict(type=f.get('type'), arch=f.get('arch'), cond=CONDITIONS[f.get('cond')], opt=f.get('opt').lower(),
                 dv=(f.num('dv_min', lo=1), f.num('dv_max', lo=1)), span=f.num('span', int, 10),
                 pl=(f.num('pl_min', lo=1e-4), f.num('pl_max', lo=1e-4)), twr=f.num('twr', lo=0),
                 max_eng=f.num('max_eng', int, 1), max_tanks=f.num('max_tanks', int, 2),
                 max_core=f.num('max_core', int, 1), max_booster=f.num('max_booster', int, 1),
                 max_pairs=f.num('max_pairs', int, 1), sweep_pl=f.num('sweep_pl', lo=1e-4),
                 sweep_twr=f.num('sweep_twr', lo=0.2))
        if p['dv'][0] >= p['dv'][1] or p['pl'][0] >= p['pl'][1]:
            raise ValueError('Each minimum must be smaller than its maximum')
        if p['span'] > 400:
            raise ValueError('Fineness above 400 would be very slow')
        p['limits'] = {
            'Linear': dict(max_engines=p['max_eng']),
            'Sausage': dict(max_engines=p['max_eng'], max_drops=p['max_tanks']),
            'Asparagus': dict(max_core=p['max_core'], max_booster=p['max_booster'], max_pairs=p['max_pairs']),
        }
        return p

    def _run_plot(self):
        try:
            p = self._plot_inputs()
            classes = self.stage_classes()
        except ValueError as exc:
            messagebox.showerror('Input error', str(exc))
            return
        self.status.configure(text='Solving…')
        self.progress['value'] = 0
        self.run_btn.state(['disabled'])
        self.worker.run(lambda prog: self._compute_plot(p, classes, prog), self._plot_done,
                        lambda v: self.progress.configure(value=v))

    @staticmethod
    def _compute_plot(p, classes, prog):
        """Runs in the worker thread: only numbers, no drawing."""
        pl = np.logspace(np.log10(p['pl'][0]), np.log10(p['pl'][1]), p['span'])
        dv = np.linspace(p['dv'][0], p['dv'][1], p['span'])
        fam_cls = {'Linear': classes['LinearDrop'], 'Sausage': classes['Sausage'], 'Asparagus': classes['Asparagus']}

        def family(fam, pl_, dv_, twr, lo, hi):
            return fam_cls[fam].solve_grid(pl_, dv_, p['cond'], twr, progress=lambda x: prog(lo + (hi - lo) * x),
                                           **p['limits'][fam])

        if p['type'] == PLOT_TYPES[0]:
            if p['arch'] == 'Single stage':
                mtot, costs, _, names, quant = classes['Linear'].solve_grid(pl, dv, p['max_eng'], p['cond'], p['twr'])
                values = mtot if p['opt'] == 'mass' else costs
                idx = classes['Linear'].best_index(values)
                labels = [f'{q} × {n}' for q, n in zip(quant, names)]
                prog(1.0)
                safe = np.maximum(idx, 0)[..., None]
                return dict(p=p, pl=pl, dv=dv, idx=idx, labels=labels, chart_labels=[str(q) for q in quant], names=list(names),
                            sizes=np.asarray(quant, dtype=float),
                            mass=np.take_along_axis(mtot, safe, 2)[..., 0], cost=np.take_along_axis(costs, safe, 2)[..., 0])
            best, idx, cfgs = family(p['arch'], pl, dv, p['twr'], 0, 1)
            return dict(p=p, pl=pl, dv=dv, idx=idx, labels=[c.label for c in cfgs],
                        chart_labels=[c.chart_label or c.label for c in cfgs],
                        names=[c.engine.name for c in cfgs], sizes=[P.config_size(c) for c in cfgs], mass=best)

        if p['type'] == PLOT_TYPES[3]:
            tw = np.linspace(0.1, p['sweep_twr'], p['span'])
            plv = np.array([p['sweep_pl']])
            res = {fam: family(fam, plv, dv, tw, k / 3, (k + 1) / 3)[0][:, :, 0]
                   for k, fam in enumerate(('Linear', 'Sausage', 'Asparagus'))}
            ref = np.minimum(res['Linear'], res['Sausage'])
            return dict(p=p, dv=dv, tw=tw, saving=P.saving_pct(res['Asparagus'], ref), asp=res['Asparagus'], ref=ref)

        res = {fam: family(fam, pl, dv, p['twr'], k / 3, (k + 1) / 3)[0]
               for k, fam in enumerate(('Linear', 'Sausage', 'Asparagus'))}
        ref = np.minimum(res['Linear'], res['Sausage'])
        return dict(p=p, pl=pl, dv=dv, res=res, ref=ref, saving=P.saving_pct(res['Asparagus'], ref))

    def _plot_done(self, r, err):
        self.run_btn.state(['!disabled'])
        self.progress['value'] = 0
        if err:
            self.status.configure(text='Error')
            self._show_error(err)
            return
        p = r['p']
        cond = 'vacuum' if p['cond'] == 'vac' else 'sea level'
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        if p['type'] == PLOT_TYPES[0]:
            what = 'cheapest' if (p['arch'] == 'Single stage' and p['opt'] == 'cost') else 'lightest'
            P.draw_config_map(ax, r['idx'], r.get('chart_labels', r['labels']), r['names'], r['pl'], r['dv'],
                              f"{p['arch']} · {what} rocket · {cond} · TWR ≥ {p['twr']:g}", sizes=r['sizes'],
                              key=P.MAP_KEYS['Linear' if p['arch'] == 'Single stage' else p['arch']])
        elif p['type'] == PLOT_TYPES[1]:
            P.draw_winner_map(ax, r['dv'], r['pl'], {'Single stage': r['res']['Linear'], 'Sausage': r['res']['Sausage'],
                                                      'Asparagus': r['res']['Asparagus']},
                              f"Lightest architecture · {cond} · TWR ≥ {p['twr']:g}")
        elif p['type'] == PLOT_TYPES[2]:
            pc = P.draw_saving_map(ax, r['dv'], r['pl'], r['saving'].T, 'Delta-V (m/s)', 'Payload (t)',
                                   f"Asparagus vs sausage · {cond} · TWR ≥ {p['twr']:g}", log_y=True)
            self._colorbar(pc, ax)
        else:
            pc = P.draw_saving_map(ax, r['dv'], r['tw'], r['saving'], 'Delta-V (m/s)',
                                   'Minimum TWR required in every phase',
                                   f"Asparagus vs sausage · {p['sweep_pl']:g} t payload · {cond}")
            self._colorbar(pc, ax)
        ax.title.set_fontsize(12)
        self.fig.tight_layout()
        self.canvas.draw_idle()
        self.hover = r
        self.status.configure(text='Done · hover the chart to inspect a point')

    def _colorbar(self, pc, ax):
        cb = self.fig.colorbar(pc, ax=ax, extend='both', fraction=0.04, pad=0.02)
        cb.set_label('Asparagus mass saving (%)   ·   blue = asparagus lighter, red = sausage lighter',
                     color=MUTED, fontsize=9)
        cb.outline.set_edgecolor(P.AXIS)
        cb.ax.tick_params(colors=MUTED, labelsize=8)

    def _on_hover(self, event):
        r = self.hover
        if r is None or event.inaxes is None or event.xdata is None or event.inaxes is not self.fig.axes[0]:
            return
        p = r['p']
        i = int(np.clip(np.searchsorted(r['dv'], event.xdata), 0, len(r['dv']) - 1))
        dv = r['dv'][i]
        if p['type'] == PLOT_TYPES[3]:
            t = int(np.clip(np.searchsorted(r['tw'], event.ydata), 0, len(r['tw']) - 1))
            a, b, s = r['asp'][t, i], r['ref'][t, i], r['saving'][t, i]
            txt = (f'Δv {dv:,.0f} m/s  ·  TWR {r["tw"][t]:.2f}     asparagus {self._fmt(a)}   ·   best single/sausage '
                   f'{self._fmt(b)}' + ('' if np.isnan(s) else f'     →  saving {s:+.1f}%'))
            self.readout.configure(text=txt)
            return
        if event.ydata <= 0:
            return
        j = int(np.clip(np.searchsorted(np.log(r['pl']), np.log(event.ydata)), 0, len(r['pl']) - 1))
        head = f'Δv {dv:,.0f} m/s  ·  {r["pl"][j]:.3g} t payload    '
        if p['type'] == PLOT_TYPES[0]:
            k = r['idx'][i, j]
            if k < 0:
                txt = head + 'infeasible'
            else:
                txt = head + f"{r['labels'][k]}   ·   total mass {r['mass'][i, j]:,.2f} t"
                if 'cost' in r:
                    txt += f"   ·   cost {r['cost'][i, j]:,.0f}"
        else:
            res = r['res']
            txt = head + '  ·  '.join(f'{n} {self._fmt(res[f][i, j])}' for n, f in
                                        (('single', 'Linear'), ('sausage', 'Sausage'), ('asparagus', 'Asparagus')))
            s = r['saving'][i, j]
            if not np.isnan(s):
                txt += f'    →  asparagus {s:+.1f}%'
        self.readout.configure(text=txt)

    @staticmethod
    def _fmt(m):
        return f'{m:,.2f} t' if np.isfinite(m) else 'infeasible'

    def _save_plot(self):
        path = filedialog.asksaveasfilename(defaultextension='.png', initialdir=os.path.join(HERE, 'plots'),
                                            filetypes=[('PNG image', '*.png'), ('PDF', '*.pdf'), ('SVG', '*.svg')])
        if path:
            self.fig.savefig(path, dpi=150, bbox_inches='tight', facecolor=CARD)
            self.status.configure(text=f'Saved {os.path.basename(path)}')

    # ------------------------------------------------------------------ engines page
    def _build_engines(self, page):
        bar = ttk.Frame(page, style='Bg.TFrame')
        bar.pack(fill='x', pady=(0, 12))
        for text, cmd in (('Select all', lambda: self._set_all(True)), ('Select none', lambda: self._set_all(False)),
                          ('Defaults', self._defaults)):
            ttk.Button(bar, text=text, style='Ghost.TButton', command=cmd).pack(side='left', padx=(0, 8))
        ttk.Label(bar, text='SRBs: single stages only  ·  Twin-Boar: not used for sausage/asparagus',
                  style='Sub.TLabel').pack(side='left', padx=10)

        holder = ttk.Frame(page, style='Bg.TFrame')
        holder.pack(fill='both', expand=True)
        cv = tk.Canvas(holder, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(holder, orient='vertical', command=cv.yview)
        self.check_frame = ttk.Frame(cv, style='Bg.TFrame')
        win = cv.create_window(0, 0, window=self.check_frame, anchor='nw')
        self.check_frame.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        cv.bind('<Configure>', lambda e: cv.itemconfigure(win, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        cv.bind_all('<MouseWheel>', lambda e: cv.yview_scroll(int(-e.delta / 120), 'units')
                    if str(self.pages['engines']) in str(e.widget) else None)
        self._build_engine_checks()

    @staticmethod
    def _engine_table(game):
        rf = pd.read_csv(os.path.join('data', 'RFEngines_KSP2.csv' if game == 'KSP2' else 'RFEngines.csv'))
        srb = pd.read_csv(os.path.join('data', 'SRB.csv'))
        rows = {}
        for _, e in rf.iterrows():
            if e['Name'] in ('Nerv', 'SWERV'):
                group = 'Nuclear'
            elif e['Name'] == 'Dawn':
                group = 'Ion'
            else:
                group = 'Liquid fuel'
            rows[e['Name']] = (group, e['Mass'], e['Thrust VAC'], e['ISP VAC'])
        for _, e in srb.iterrows():
            rows[e['Name']] = ('Solid boosters', e['Mass Full'], e['Thrust VAC'], e['ISP VAC'])
        return rows

    def _build_engine_checks(self):
        if self.engine_vars:   # remember the other game's choices before switching
            for g in ('KSP1', 'KSP2'):
                if set(self.engine_vars) == set(self.allowed[g]):
                    self.allowed[g] = {n: v.get() for n, v in self.engine_vars.items()}
        for w in self.check_frame.winfo_children():
            w.destroy()
        game = self.game.get()
        allowed = self.allowed[game]
        stats = self._engine_table(game)
        groups = {}
        for name in allowed:
            groups.setdefault(stats.get(name, ('Other',))[0], []).append(name)
        self.engine_vars = {}
        cols = 4
        for group in ('Liquid fuel', 'Nuclear', 'Ion', 'Solid boosters', 'Other'):
            if group not in groups:
                continue
            c = card(self.check_frame, padding=(16, 10, 16, 14))
            c.pack(fill='x', pady=(0, 12))
            ttk.Label(c, text=group.upper(), style='Section.TLabel').grid(row=0, column=0, sticky='w', pady=(0, 8))
            for k in range(cols):
                c.columnconfigure(k, weight=1, uniform='chips')
            for k, name in enumerate(groups[group]):
                var = tk.BooleanVar(value=bool(allowed[name]))
                var.trace_add('write', lambda *a: self._update_count())
                chip = ttk.Frame(c, style='Chip.TFrame', padding=(12, 8))
                chip.grid(row=1 + k // cols, column=k % cols, sticky='ew', padx=4, pady=4)
                ttk.Checkbutton(chip, text=name, variable=var, style='Chip.TCheckbutton').pack(anchor='w')
                if name in stats:
                    _, m, t, isp = stats[name]
                    ttk.Label(chip, text=f'{m:g} t  ·  {t:g} kN  ·  {isp:g} s vac', style='Chip.TLabel').pack(
                        anchor='w', padx=(26, 0))
                self.engine_vars[name] = var
        self._update_count()

    def _update_count(self):
        n = sum(v.get() for v in self.engine_vars.values())
        self.engine_count.configure(text=f'{n} of {len(self.engine_vars)} engines enabled')

    def _set_all(self, on):
        for v in self.engine_vars.values():
            v.set(on)

    def _defaults(self):
        d = get_allow_engines() if self.game.get() == 'KSP1' else get_allow_engines_KSP2()
        for n, v in self.engine_vars.items():
            v.set(d.get(n, False))

    # ------------------------------------------------------------------ planner page
    def _build_planner(self, page):
        left = card(page, padding=(18, 8, 18, 16))
        left.pack(side='left', fill='y', padx=(0, 16))
        f = self.sf = Form(left)
        f.section('Add a stage')
        f.seg('kind', '', list(STAGE_KINDS), command=self._stage_enable)
        f.entry('payload', 'Payload', 5, 't')
        f.entry('dv', 'Δv', 2000, 'm/s')
        f.seg('cond', 'Flight condition', list(CONDITIONS), 'Vacuum')
        f.entry('twr', 'Required TWR', 1.0)
        f.entry('max_eng', 'Max engines', 8)
        f.entry('max_tanks', 'Max drop tanks', 5)
        f.entry('max_booster', 'Per booster', 4)
        f.entry('max_pairs', 'Booster pairs', 4)
        b = ttk.Frame(left, style='Card.TFrame')
        b.grid(row=f.row, column=0, columnspan=3, sticky='ew', pady=(10, 0))
        b.columnconfigure(0, weight=2)
        b.columnconfigure(1, weight=1)
        b.columnconfigure(2, weight=1)
        ttk.Button(b, text='+  Add stage', style='Ghost.TButton', command=self._add_stage).grid(
            row=0, column=0, sticky='ew', padx=(0, 4))
        ttk.Button(b, text='Undo', style='Ghost.TButton', command=self._remove_stage).grid(
            row=0, column=1, sticky='ew', padx=(0, 4))
        ttk.Button(b, text='Clear', style='Ghost.TButton', command=self._clear_stages).grid(row=0, column=2, sticky='ew')
        f.row += 1
        f.section('Rocket, top to bottom')
        self.stage_list = tk.Text(left, height=8, width=44, wrap='word', bg=FIELD, fg=TEXT, highlightthickness=0,
                                  bd=0, relief='flat', font=self.fonts['small'], padx=8, pady=6, cursor='arrow',
                                  spacing1=2, spacing3=4, state='disabled')
        self.stage_list.tag_configure('kind', foreground=ACCENT)
        self.stage_list.grid(row=f.row, column=0, columnspan=3, sticky='ew')
        f.row += 1
        f.section('Optimize')
        f.seg('which', '', ('Lowest mass', 'Lowest cost'), command=self._show_choice)
        self.plan_btn = ttk.Button(left, text='Run optimizer  ▶', style='Accent.TButton', command=self._run_plan)
        self.plan_btn.grid(row=f.row, column=0, columnspan=3, sticky='ew', pady=(10, 6))
        f.row += 1
        self.plan_status = ttk.Label(left, text='Start with a Payload, then add the stages below it.',
                                     style='Small.TLabel', wraplength=300)
        self.plan_status.grid(row=f.row, column=0, columnspan=3, sticky='w')
        self._stage_enable()

        right = ttk.Frame(page, style='Bg.TFrame')
        right.pack(side='left', fill='both', expand=True)
        tiles = ttk.Frame(right, style='Bg.TFrame')
        tiles.pack(fill='x')
        self.tiles = {}
        for k, (key, cap) in enumerate((('mass', 'Total mass'), ('cost', 'Total cost'), ('dv', 'Total Δv'),
                                        ('stages', 'Stages'))):
            tiles.columnconfigure(k, weight=1, uniform='tiles')
            c = card(tiles, padding=(16, 10, 16, 12))
            c.grid(row=0, column=k, sticky='ew', padx=(0 if k == 0 else 12, 0))
            ttk.Label(c, text=cap.upper(), style='Section.TLabel').pack(anchor='w')
            lab = ttk.Label(c, text='–', style='Stat.TLabel')
            lab.pack(anchor='w', pady=(4, 0))
            self.tiles[key] = lab

        table_card = card(right, padding=(12, 8, 12, 8))
        table_card.pack(fill='x', pady=12)
        cols = ('stage', 'type', 'config', 'dv', 'mass', 'total', 'fuel', 'cost')
        heads = ('#', 'TYPE', 'CONFIGURATION', 'Δv', 'MASS (t)', 'IGNITION (t)', 'FUEL', 'COST')
        widths = (26, 80, 290, 52, 62, 80, 52, 58)
        self.table = ttk.Treeview(table_card, columns=cols, show='headings', height=5)
        for c, h, w in zip(cols, heads, widths):
            self.table.heading(c, text=h, anchor='w' if c in ('type', 'config') else 'e')
            self.table.column(c, width=w, minwidth=w, stretch=(c == 'config'),
                              anchor='w' if c in ('type', 'config') else 'e')
        self.table.tag_configure('odd', background='#191f2b')
        self.table.pack(fill='x')

        chart_card = card(right, padding=(8, 8, 8, 8))
        chart_card.pack(fill='both', expand=True)
        self.pfig, self.pcanvas = self._figure_card(chart_card, (9, 4), toolbar=False)
        self.pcanvas.mpl_connect('pick_event', self._on_pick)
        self._draw_planner_empty()

    def _stage_enable(self):
        k = STAGE_KINDS[self.sf.get('kind')]
        self.sf.show('payload', k == 'Payload')
        for n in ('dv', 'cond', 'twr', 'max_eng'):
            self.sf.show(n, k != 'Payload')
        self.sf.show('max_tanks', k == 'Sausage')
        self.sf.show('max_booster', k == 'Asparagus')
        self.sf.show('max_pairs', k == 'Asparagus')

    def _add_stage(self):
        f = self.sf
        try:
            k = STAGE_KINDS[f.get('kind')]
            if k == 'Payload':
                spec = StageSpec('Payload', payload=f.num('payload', lo=1e-4))
            else:
                if not self.specs:
                    raise ValueError('Start with a Payload stage')
                spec = StageSpec(k, dv=f.num('dv', lo=1), cond=CONDITIONS[f.get('cond')], twr=f.num('twr', lo=0),
                                 max_engines=f.num('max_eng', int, 1), max_tanks=f.num('max_tanks', int, 2),
                                 max_booster=f.num('max_booster', int, 1), max_pairs=f.num('max_pairs', int, 1))
        except ValueError as exc:
            messagebox.showerror('Input error', str(exc))
            return
        self.specs.append(spec)
        self._render_stages()
        if k == 'Payload':
            self.sf.vars['kind'].set('Single')
            self._stage_enable()

    def _remove_stage(self):
        if self.specs:
            self.specs.pop()
            self._render_stages()

    def _clear_stages(self):
        self.specs = []
        self._render_stages()

    def _render_stages(self):
        self.stage_list.configure(state='normal')
        self.stage_list.delete('1.0', 'end')
        for k, spec in enumerate(self.specs):
            head, _, rest = spec.describe().partition(':')
            self.stage_list.insert('end', f'{k + 1}. ' + head, 'kind')
            self.stage_list.insert('end', (':' + rest if rest else '') + '\n')
        self.stage_list.configure(state='disabled')

    def _run_plan(self):
        if len(self.specs) < 2:
            messagebox.showerror('Input error', 'Add a Payload stage and at least one engine stage')
            return
        try:
            classes = self.stage_classes()
        except ValueError as exc:
            messagebox.showerror('Input error', str(exc))
            return
        specs = list(self.specs)
        self.plan_status.configure(text='Optimizing…')
        self.plan_btn.state(['disabled'])
        self.worker.run(lambda prog: plan_rocket(specs, classes, progress=prog), self._plan_done,
                        lambda msg: self.plan_status.configure(text=msg))

    def _plan_done(self, designs, err):
        self.plan_btn.state(['!disabled'])
        if err:
            self.plan_status.configure(text='Error')
            self._show_error(err)
            return
        self.designs = designs or []
        if not self.designs:
            self.plan_status.configure(text='No feasible rocket. Try a lower TWR, less Δv or more engines.')
            self.table.delete(*self.table.get_children())
            for t in self.tiles.values():
                t.configure(text='–')
            self._draw_planner_empty()
            return
        self.plan_status.configure(text=f'{len(self.designs)} best cost/mass trade-offs found. '
                                        'Click a point on the chart to inspect it.')
        self._show_choice()

    def _show_choice(self):
        if not self.designs:
            return
        key = (lambda d: d.mass) if self.sf.get('which') == 'Lowest mass' else (lambda d: (d.cost, d.mass))
        self._show_design(min(range(len(self.designs)), key=lambda i: key(self.designs[i])))

    def _show_design(self, i):
        self.selected = i
        d = self.designs[i]
        self.table.delete(*self.table.get_children())
        for k, row in enumerate(d.rows()):
            row = list(row)
            row[1] = 'Single' if row[1] == 'Linear' else row[1]
            row[3:] = [f'{v:,}' if isinstance(v, (int, float)) else v for v in row[3:]]
            self.table.insert('', 'end', values=row, tags=('odd',) if k % 2 else ())
        self.tiles['mass'].configure(text=f'{d.mass:,.1f} t')
        self.tiles['cost'].configure(text=f'{d.cost:,.0f}')
        self.tiles['dv'].configure(text=f'{d.dv:,.0f} m/s')
        self.tiles['stages'].configure(text=str(sum(s.kind != 'Payload' for s in d.stages)))
        self._draw_planner()

    def _draw_planner_empty(self):
        self.pfig.clear()
        ax = self.pfig.add_subplot(111)
        ax.set_facecolor(CARD)
        ax.text(0.5, 0.55, 'Your rocket will appear here', ha='center', va='center', color=TEXT, fontsize=14)
        ax.text(0.5, 0.45, 'e.g. Payload 5 t  →  Single 1500 m/s  →  Asparagus 3200 m/s', ha='center', va='center',
                color=MUTED, fontsize=10)
        ax.set_axis_off()
        self.pcanvas.draw_idle()

    def _draw_planner(self):
        self.pfig.clear()
        gs = self.pfig.add_gridspec(1, 2, width_ratios=[1, 1.7], wspace=0.25)
        self._draw_rocket(self.pfig.add_subplot(gs[0, 0]), self.designs[self.selected])
        ax = self.pfig.add_subplot(gs[0, 1])
        m = np.array([d.mass for d in self.designs])
        c = np.array([d.cost for d in self.designs])
        o = np.argsort(m)
        ax.plot(m[o], c[o], '-', color=P.CATEGORICAL[0], lw=2, alpha=0.5, zorder=1)
        ax.scatter(m, c, s=46, color=P.CATEGORICAL[0], edgecolors=CARD, linewidths=2, picker=7, zorder=2)
        ax.scatter([m[self.selected]], [c[self.selected]], s=170, facecolors='none', edgecolors=ACCENT,
                   linewidths=2, zorder=3)
        ax.set_xlabel('Total mass (t)')
        ax.set_ylabel('Total cost (funds)')
        ax.set_title('Cost vs mass trade-offs · click a point', loc='left', fontsize=11)
        P.style_axes(ax)
        self.pfig.subplots_adjust(left=0.03, right=0.98, top=0.9, bottom=0.14)
        self.pcanvas.draw_idle()

    @staticmethod
    def _draw_rocket(ax, design):
        """Side view of the rocket: payload on top, each stage a block (boosters drawn for asparagus)."""
        ax.set_facecolor(CARD)
        ax.set_axis_off()
        y = 0.0
        blocks = []
        for s in design.stages:   # top first, so we draw downward
            h = 0.6 + 0.9 * np.cbrt(max(s.stage_mass, 0.01))
            blocks.append((s, y, h))
            y -= h + 0.25
        bottom = y
        w0 = 1.2
        for k, (s, top, h) in enumerate(blocks):
            y0 = top - h
            if s.kind == 'Payload':
                ax.add_patch(Polygon([(-w0 / 2, y0), (w0 / 2, y0), (0.18, top), (-0.18, top)], closed=True,
                                     facecolor='#cfd6e2', edgecolor='none'))
                label = f'Payload · {s.stage_mass:g} t'
            else:
                color = P.CATEGORICAL[KIND_COLOR.get(s.kind, 3)]
                ax.add_patch(FancyBboxPatch((-w0 / 2, y0), w0, h, boxstyle='round,pad=0,rounding_size=0.08',
                                            facecolor=color, edgecolor='none'))
                if s.kind == 'Sausage' and s.tanks > 1:
                    for t in range(1, s.tanks):
                        yy = y0 + h * t / s.tanks
                        ax.plot([-w0 / 2, w0 / 2], [yy, yy], color=CARD, lw=2)
                if s.kind == 'Asparagus':
                    for side in (-1, 1):
                        for q in range(min(s.pairs, 3)):
                            bw, bh = 0.42, h * (0.92 - 0.14 * q)
                            x = side * (w0 / 2 + 0.06 + q * (bw + 0.05)) - (bw if side < 0 else 0)
                            ax.add_patch(FancyBboxPatch((x, y0), bw, bh, boxstyle='round,pad=0,rounding_size=0.06',
                                                        facecolor=color, alpha=0.65 - 0.12 * q, edgecolor='none'))
                n = max(1, min(s.engines, 5))
                for e in range(n):
                    cx = -w0 / 2 + w0 * (e + 0.5) / n
                    ax.add_patch(Polygon([(cx - 0.09, y0), (cx + 0.09, y0), (cx + 0.14, y0 - 0.18),
                                          (cx - 0.14, y0 - 0.18)], closed=True, facecolor='#8f98a8',
                                         edgecolor='none'))
                kind = 'Single' if s.kind == 'Linear' else s.kind
                label = f'{kind} · {s.stage_mass:,.1f} t\n' + '\n'.join(textwrap.wrap(s.configuration, 26))
            ax.text(2.0, top - h / 2, label, va='center', ha='left', fontsize=8, color=TEXT if k else MUTED,
                    linespacing=1.4)
        ax.set_xlim(-1.9, 6.4)
        ax.set_ylim(bottom - 0.2, 0.3)
        ax.set_title('Rocket', loc='left', fontsize=11, color=TEXT)

    def _on_pick(self, event):
        if len(event.ind):
            self._show_design(int(event.ind[0]))


def main():
    root = tk.Tk()
    EngineMapperApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()

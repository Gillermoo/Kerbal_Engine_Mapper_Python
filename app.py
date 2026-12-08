"""
Kerbal Engine Mapper - desktop app (the Python counterpart of GillermooKerbalEngineMapper.mlapp).

    python app.py

Tabs:
  * Engine Plotter     - delta-v vs payload maps of the best rocket for single stage, sausage or
                         asparagus staging, and asparagus-vs-sausage comparison maps.  Hover over a
                         plot to read the rocket at that point.
  * Allowable Engines  - choose which engines the optimizers may use (KSP 1 or KSP 2 data).
  * Rocket Planner     - stack a payload and stages, then optimize the whole rocket for lowest
                         mass or lowest cost.  Click a point on the cost/mass chart to inspect it.

Only needs numpy, pandas and matplotlib (tkinter ships with Python).
"""
import os
import sys
import queue
import threading
import traceback

# Data files are read with relative paths, so run from the repository folder
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import matplotlib
matplotlib.use('TkAgg')
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

from utils import get_allow_engines, get_allow_engines_KSP2
from Rocket import StageSpec, plan_rocket, make_stage_classes, STAGE_TYPES
from plotting import (draw_config_map, draw_winner_map, draw_saving_map, saving_pct, style_axes,
                      SAVING_LABEL, CATEGORICAL, INK, INK2)

PLOT_TYPES = ('Best rocket map', 'Lightest architecture', 'Asparagus vs sausage (dv x payload)',
              'Asparagus vs sausage (dv x TWR)')
ARCHITECTURES = ('Single stage', 'Sausage', 'Asparagus')
CONDITIONS = {'Sea Level': 'asl', 'Vacuum': 'vac'}
PAD = dict(padx=4, pady=2)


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


class Form:
    """Labelled entry / combobox rows in a grid, with enable/disable by name."""

    def __init__(self, parent):
        self.frame = parent
        self.vars, self.widgets, self.row = {}, {}, 0

    def entry(self, name, label, value, width=10):
        var = tk.StringVar(value=str(value))
        lab = ttk.Label(self.frame, text=label)
        ent = ttk.Entry(self.frame, textvariable=var, width=width)
        lab.grid(row=self.row, column=0, sticky='w', **PAD)
        ent.grid(row=self.row, column=1, sticky='ew', **PAD)
        self.vars[name], self.widgets[name] = var, (lab, ent)
        self.row += 1
        return var

    def combo(self, name, label, values, value=None, command=None, width=12):
        var = tk.StringVar(value=value or values[0])
        lab = ttk.Label(self.frame, text=label)
        cb = ttk.Combobox(self.frame, textvariable=var, values=list(values), state='readonly', width=width)
        lab.grid(row=self.row, column=0, sticky='w', **PAD)
        cb.grid(row=self.row, column=1, sticky='ew', **PAD)
        if command:
            cb.bind('<<ComboboxSelected>>', lambda e: command())
        self.vars[name], self.widgets[name] = var, (lab, cb)
        self.row += 1
        return var

    def enable(self, name, on):
        lab, w = self.widgets[name]
        lab.configure(state='normal' if on else 'disabled')
        if isinstance(w, ttk.Combobox):
            w.configure(state='readonly' if on else 'disabled')
        else:
            w.configure(state='normal' if on else 'disabled')

    def get(self, name):
        return self.vars[name].get()

    def num(self, name, kind=float, lo=None):
        txt = self.vars[name].get().strip()
        label = self.widgets[name][0].cget('text')
        try:
            v = kind(float(txt)) if kind is int else kind(txt)
        except ValueError:
            raise ValueError(f'"{label}" must be a number (got "{txt}")')
        if lo is not None and v < lo:
            raise ValueError(f'"{label}" must be at least {lo}')
        return v


class EngineMapperApp:
    def __init__(self, root):
        self.root = root
        root.title('Kerbal Engine Mapper')
        root.geometry('1360x880')
        root.minsize(1000, 700)
        self.worker = Worker(root)
        self.allowed = {'KSP1': get_allow_engines(), 'KSP2': get_allow_engines_KSP2()}
        self.engine_vars = {}
        self.hover = None
        self.designs = []

        top = ttk.Frame(root)
        top.pack(fill='x', padx=8, pady=(6, 0))
        ttk.Label(top, text='Game data').pack(side='left')
        self.game = tk.StringVar(value='KSP1')
        game_cb = ttk.Combobox(top, textvariable=self.game, values=['KSP1', 'KSP2'], state='readonly', width=6)
        game_cb.pack(side='left', padx=6)
        game_cb.bind('<<ComboboxSelected>>', lambda e: self._build_engine_checks())

        nb = ttk.Notebook(root)
        nb.pack(fill='both', expand=True, padx=8, pady=6)
        self.plot_tab, self.engine_tab, self.plan_tab = ttk.Frame(nb), ttk.Frame(nb), ttk.Frame(nb)
        nb.add(self.plot_tab, text='Engine Plotter')
        nb.add(self.engine_tab, text='Allowable Engines')
        nb.add(self.plan_tab, text='Rocket Planner')
        self._build_plotter()
        self._build_engine_tab()
        self._build_planner()

    # ------------------------------------------------------------------ shared
    def stage_classes(self):
        game = self.game.get()
        allowed = {n: v.get() for n, v in self.engine_vars.items()} if self.engine_vars else self.allowed[game]
        self.allowed[game] = allowed
        if not any(allowed.values()):
            raise ValueError('No engines are selected on the Allowable Engines tab')
        return make_stage_classes(allowed, game)

    @staticmethod
    def _show_error(err):
        exc, tb = err
        if isinstance(exc, ValueError):
            messagebox.showerror('Input error', str(exc))
        else:
            messagebox.showerror('Error', f'{exc}\n\n{tb[-1500:]}')

    # ------------------------------------------------------------------ plotter tab
    def _build_plotter(self):
        left = ttk.LabelFrame(self.plot_tab, text='Inputs')
        left.pack(side='left', fill='y', padx=(0, 6), pady=4)
        f = self.pf = Form(left)
        f.combo('type', 'Plot type', PLOT_TYPES, command=self._plot_enable, width=30)
        f.combo('arch', 'Architecture', ARCHITECTURES, command=self._plot_enable)
        f.combo('cond', 'Flight condition', list(CONDITIONS), 'Vacuum')
        f.entry('dv_min', 'Min delta-v (m/s)', 100)
        f.entry('dv_max', 'Max delta-v (m/s)', 8000)
        f.entry('pl_min', 'Min payload (t)', 0.1)
        f.entry('pl_max', 'Max payload (t)', 300)
        f.entry('span', 'Plot fineness', 120)
        f.entry('twr', 'Required TWR', 1.2)
        f.combo('opt', 'Optimize for', ('Mass', 'Cost'))
        ttk.Separator(left).grid(row=f.row, column=0, columnspan=2, sticky='ew', pady=4)
        f.row += 1
        f.entry('max_eng', 'Max engines', 8)
        f.entry('max_tanks', 'Max tanks (sausage)', 5)
        f.entry('max_core', 'Max core engines (asp.)', 8)
        f.entry('max_booster', 'Engines per booster (asp.)', 4)
        f.entry('max_pairs', 'Max booster pairs (asp.)', 4)
        ttk.Separator(left).grid(row=f.row, column=0, columnspan=2, sticky='ew', pady=4)
        f.row += 1
        f.entry('sweep_pl', 'Payload for TWR sweep (t)', 10)
        f.entry('sweep_twr', 'Max TWR in sweep', 3.0)

        btns = ttk.Frame(left)
        btns.grid(row=f.row, column=0, columnspan=2, sticky='ew', pady=(8, 2))
        self.run_btn = ttk.Button(btns, text='Run', command=self._run_plot)
        self.run_btn.pack(side='left', expand=True, fill='x', padx=2)
        ttk.Button(btns, text='Save PNG', command=self._save_plot).pack(side='left', expand=True, fill='x', padx=2)
        f.row += 1
        self.progress = ttk.Progressbar(left, maximum=1.0)
        self.progress.grid(row=f.row, column=0, columnspan=2, sticky='ew', **PAD)
        f.row += 1
        self.status = ttk.Label(left, text='Ready', foreground=INK2, wraplength=260)
        self.status.grid(row=f.row, column=0, columnspan=2, sticky='w', **PAD)

        right = ttk.Frame(self.plot_tab)
        right.pack(side='left', fill='both', expand=True)
        self.fig = Figure(figsize=(9, 7), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.readout = ttk.Label(right, text='Hover over the plot to read the rocket at a point.', foreground=INK2)
        self.readout.pack(side='bottom', fill='x', pady=2)
        NavigationToolbar2Tk(self.canvas, right).update()
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        self.canvas.mpl_connect('motion_notify_event', self._on_hover)
        self._plot_enable()
        self._placeholder()

    def _placeholder(self):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.text(0.5, 0.5, 'Choose inputs and press Run', ha='center', va='center', color=INK2, fontsize=13)
        ax.set_axis_off()
        self.canvas.draw_idle()

    def _plot_enable(self):
        f, t, arch = self.pf, self.pf.get('type'), self.pf.get('arch')
        best = t == PLOT_TYPES[0]
        sweep = t == PLOT_TYPES[3]
        f.enable('arch', best)
        f.enable('opt', best and arch == 'Single stage')
        f.enable('pl_min', not sweep)
        f.enable('pl_max', not sweep)
        f.enable('twr', not sweep)
        f.enable('sweep_pl', sweep)
        f.enable('sweep_twr', sweep)
        f.enable('max_eng', not best or arch in ('Single stage', 'Sausage'))
        f.enable('max_tanks', not best or arch == 'Sausage')
        for n in ('max_core', 'max_booster', 'max_pairs'):
            f.enable(n, not best or arch == 'Asparagus')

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
            raise ValueError('Plot fineness above 400 would be very slow')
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
        self.status.configure(text='Running...')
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
                labels = [f'{q}x {n}' for q, n in zip(quant, names)]
                prog(1.0)
                return dict(p=p, pl=pl, dv=dv, idx=idx, labels=labels, names=list(names),
                            mass=np.take_along_axis(mtot, np.maximum(idx, 0)[..., None], 2)[..., 0],
                            cost=np.take_along_axis(costs, np.maximum(idx, 0)[..., None], 2)[..., 0])
            fam = p['arch']
            best, idx, cfgs = family(fam, pl, dv, p['twr'], 0, 1)
            return dict(p=p, pl=pl, dv=dv, idx=idx, labels=[c.label for c in cfgs],
                        names=[c.engine.name for c in cfgs], mass=best)

        if p['type'] == PLOT_TYPES[3]:
            tw = np.linspace(0.1, p['sweep_twr'], p['span'])
            plv = np.array([p['sweep_pl']])
            res = {fam: family(fam, plv, dv, tw, k / 3, (k + 1) / 3)[0][:, :, 0]
                   for k, fam in enumerate(('Linear', 'Sausage', 'Asparagus'))}
            ref = np.minimum(res['Linear'], res['Sausage'])
            return dict(p=p, dv=dv, tw=tw, saving=saving_pct(res['Asparagus'], ref), asp=res['Asparagus'], ref=ref)

        res = {fam: family(fam, pl, dv, p['twr'], k / 3, (k + 1) / 3)[0]
               for k, fam in enumerate(('Linear', 'Sausage', 'Asparagus'))}
        ref = np.minimum(res['Linear'], res['Sausage'])
        return dict(p=p, pl=pl, dv=dv, res=res, ref=ref, saving=saving_pct(res['Asparagus'], ref))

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
            draw_config_map(ax, r['idx'], r['labels'], r['names'], r['pl'], r['dv'],
                            f"{p['arch']}: {what} rocket, {cond} @ TWR {p['twr']:g}")
        elif p['type'] == PLOT_TYPES[1]:
            draw_winner_map(ax, r['dv'], r['pl'], {'Single stage': r['res']['Linear'], 'Sausage': r['res']['Sausage'],
                                                    'Asparagus': r['res']['Asparagus']},
                            f"Lightest architecture, {cond} @ TWR {p['twr']:g} (contours: asparagus saving)")
        elif p['type'] == PLOT_TYPES[2]:
            pc = draw_saving_map(ax, r['dv'], r['pl'], r['saving'].T, 'Delta-V (m/s)', 'Payload (t)',
                                 f"Asparagus vs sausage, {cond} @ TWR {p['twr']:g}", log_y=True)
            self.fig.colorbar(pc, ax=ax, extend='both').set_label(SAVING_LABEL, color=INK2)
        else:
            pc = draw_saving_map(ax, r['dv'], r['tw'], r['saving'],
                                 'Delta-V (m/s)', 'Minimum TWR required in every phase',
                                 f"Asparagus vs sausage, {p['sweep_pl']:g} t payload, {cond}")
            self.fig.colorbar(pc, ax=ax, extend='both').set_label(SAVING_LABEL, color=INK2)
        self.fig.tight_layout()
        self.canvas.draw_idle()
        self.hover = r
        self.status.configure(text='Done. Hover over the plot to inspect a point.')

    def _on_hover(self, event):
        r = self.hover
        if r is None or event.inaxes is None or event.xdata is None:
            return
        p = r['p']
        i = int(np.clip(np.searchsorted(r['dv'], event.xdata), 0, len(r['dv']) - 1))
        dv = r['dv'][i]
        if p['type'] == PLOT_TYPES[3]:
            t = int(np.clip(np.searchsorted(r['tw'], event.ydata), 0, len(r['tw']) - 1))
            a, b, s = r['asp'][t, i], r['ref'][t, i], r['saving'][t, i]
            txt = (f'dv {dv:.0f} m/s, TWR {r["tw"][t]:.2f}:  asparagus {self._fmt(a)}, best single/sausage '
                   f'{self._fmt(b)}' + ('' if np.isnan(s) else f'  ->  saving {s:+.1f}%'))
            self.readout.configure(text=txt)
            return
        if event.ydata <= 0:
            return
        j = int(np.clip(np.searchsorted(np.log(r['pl']), np.log(event.ydata)), 0, len(r['pl']) - 1))
        pl = r['pl'][j]
        head = f'dv {dv:.0f} m/s, payload {pl:.3g} t:  '
        if p['type'] == PLOT_TYPES[0]:
            k = r['idx'][i, j]
            if k < 0:
                txt = head + 'infeasible'
            else:
                txt = head + f"{r['labels'][k]}, total mass {r['mass'][i, j]:.2f} t"
                if 'cost' in r:
                    txt += f", cost {r['cost'][i, j]:,.0f}"
        else:
            res = r['res']
            txt = head + '   '.join(f'{n} {self._fmt(res[f][i, j])}' for n, f in
                                    (('single', 'Linear'), ('sausage', 'Sausage'), ('asparagus', 'Asparagus')))
            s = r['saving'][i, j]
            if not np.isnan(s):
                txt += f'  ->  asparagus saving {s:+.1f}%'
        self.readout.configure(text=txt)

    @staticmethod
    def _fmt(m):
        return f'{m:.2f} t' if np.isfinite(m) else 'infeasible'

    def _save_plot(self):
        path = filedialog.asksaveasfilename(defaultextension='.png', initialdir=os.path.join(HERE, 'plots'),
                                            filetypes=[('PNG image', '*.png'), ('PDF', '*.pdf'), ('SVG', '*.svg')])
        if path:
            self.fig.savefig(path, dpi=150, bbox_inches='tight')
            self.status.configure(text=f'Saved {os.path.basename(path)}')

    # ------------------------------------------------------------------ engines tab
    def _build_engine_tab(self):
        bar = ttk.Frame(self.engine_tab)
        bar.pack(fill='x', pady=6)
        ttk.Button(bar, text='Select All', command=lambda: self._set_all(True)).pack(side='left', padx=4)
        ttk.Button(bar, text='Deselect All', command=lambda: self._set_all(False)).pack(side='left', padx=4)
        ttk.Button(bar, text='Defaults', command=self._defaults).pack(side='left', padx=4)
        ttk.Label(bar, text='SRBs are only used by single stages; the Twin-Boar is skipped by sausage/asparagus '
                            '(its built-in fuel is not modelled).', foreground=INK2).pack(side='left', padx=12)
        self.check_frame = ttk.Frame(self.engine_tab)
        self.check_frame.pack(fill='both', expand=True, padx=8)
        self._build_engine_checks()

    def _build_engine_checks(self):
        if self.engine_vars:   # remember the other game's choices before switching
            other = 'KSP2' if self.game.get() == 'KSP1' else 'KSP1'
            if set(self.engine_vars) == set(self.allowed[other]):
                self.allowed[other] = {n: v.get() for n, v in self.engine_vars.items()}
        for w in self.check_frame.winfo_children():
            w.destroy()
        allowed = self.allowed[self.game.get()]
        self.engine_vars = {}
        cols = 4
        for k, (name, on) in enumerate(allowed.items()):
            var = tk.BooleanVar(value=bool(on))
            ttk.Checkbutton(self.check_frame, text=name, variable=var).grid(
                row=k // cols, column=k % cols, sticky='w', padx=10, pady=3)
            self.engine_vars[name] = var

    def _set_all(self, on):
        for v in self.engine_vars.values():
            v.set(on)

    def _defaults(self):
        d = get_allow_engines() if self.game.get() == 'KSP1' else get_allow_engines_KSP2()
        for n, v in self.engine_vars.items():
            v.set(d.get(n, False))

    # ------------------------------------------------------------------ planner tab
    def _build_planner(self):
        left = ttk.LabelFrame(self.plan_tab, text='Stage')
        left.pack(side='left', fill='y', padx=(0, 6), pady=4)
        f = self.sf = Form(left)
        f.combo('kind', 'Stage type', STAGE_TYPES, command=self._stage_enable)
        f.entry('payload', 'Payload (t)', 5)
        f.entry('dv', 'Delta-v (m/s)', 2000)
        f.combo('cond', 'Flight condition', list(CONDITIONS), 'Vacuum')
        f.entry('twr', 'Required TWR', 1.0)
        f.entry('max_eng', 'Max engines (core for asp.)', 8)
        f.entry('max_tanks', 'Max tanks (sausage)', 5)
        f.entry('max_booster', 'Engines per booster (asp.)', 4)
        f.entry('max_pairs', 'Max booster pairs (asp.)', 4)
        b = ttk.Frame(left)
        b.grid(row=f.row, column=0, columnspan=2, sticky='ew', pady=6)
        ttk.Button(b, text='Add Stage', command=self._add_stage).pack(side='left', expand=True, fill='x', padx=2)
        ttk.Button(b, text='Remove Stage', command=self._remove_stage).pack(side='left', expand=True, fill='x', padx=2)
        ttk.Button(b, text='Clear', command=self._clear_stages).pack(side='left', expand=True, fill='x', padx=2)
        f.row += 1
        ttk.Label(left, text='Rocket input (top stage first)').grid(row=f.row, column=0, columnspan=2, sticky='w', **PAD)
        f.row += 1
        self.stage_list = tk.Listbox(left, height=9, width=48, activestyle='none')
        self.stage_list.grid(row=f.row, column=0, columnspan=2, sticky='ew', **PAD)
        f.row += 1
        self.specs = []
        f.combo('which', 'Which optimal', ('Lowest Mass', 'Lowest Cost'), command=self._show_choice)
        self.plan_btn = ttk.Button(left, text='Run Optimizer', command=self._run_plan)
        self.plan_btn.grid(row=f.row, column=0, columnspan=2, sticky='ew', pady=6, padx=4)
        f.row += 1
        self.plan_status = ttk.Label(left, text='Add a Payload stage, then the stages below it.', foreground=INK2,
                                     wraplength=330)
        self.plan_status.grid(row=f.row, column=0, columnspan=2, sticky='w', **PAD)
        self._stage_enable()

        right = ttk.Frame(self.plan_tab)
        right.pack(side='left', fill='both', expand=True)
        cols = ('stage', 'type', 'config', 'dv', 'mass', 'total', 'fuel', 'cost')
        heads = ('Stage', 'Type', 'Configuration', 'Delta-v', 'Stage mass (t)', 'Mass at ignition (t)', 'Fuel', 'Cost')
        widths = (50, 80, 260, 70, 100, 130, 70, 80)
        self.table = ttk.Treeview(right, columns=cols, show='headings', height=8)
        for c, h, w in zip(cols, heads, widths):
            self.table.heading(c, text=h)
            self.table.column(c, width=w, anchor='w' if c in ('type', 'config') else 'e')
        self.table.pack(fill='x', pady=(4, 2))
        self.summary = ttk.Label(right, text='', foreground=INK)
        self.summary.pack(fill='x', pady=2)
        self.pfig = Figure(figsize=(8, 4.5), dpi=100)
        self.pcanvas = FigureCanvasTkAgg(self.pfig, master=right)
        self.pcanvas.get_tk_widget().pack(fill='both', expand=True)
        self.pcanvas.mpl_connect('pick_event', self._on_pick)
        self.selected = None

    def _stage_enable(self):
        k = self.sf.get('kind')
        self.sf.enable('payload', k == 'Payload')
        for n in ('dv', 'cond', 'twr', 'max_eng'):
            self.sf.enable(n, k != 'Payload')
        self.sf.enable('max_tanks', k == 'Sausage')
        self.sf.enable('max_booster', k == 'Asparagus')
        self.sf.enable('max_pairs', k == 'Asparagus')

    def _add_stage(self):
        f = self.sf
        try:
            k = f.get('kind')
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
        self.stage_list.insert('end', spec.describe())

    def _remove_stage(self):
        if self.specs:
            self.specs.pop()
            self.stage_list.delete('end')

    def _clear_stages(self):
        self.specs = []
        self.stage_list.delete(0, 'end')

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
        self.plan_status.configure(text='Running...')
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
            self.plan_status.configure(text='No feasible rocket: try lower TWR, less delta-v or more engines.')
            self.table.delete(*self.table.get_children())
            self.summary.configure(text='')
            self.pfig.clear()
            self.pcanvas.draw_idle()
            return
        self.plan_status.configure(text=f'Done: {len(self.designs)} pareto-optimal rockets. '
                                        'Click a point on the chart to inspect it.')
        self._show_choice()

    def _show_choice(self):
        if not self.designs:
            return
        key = (lambda d: d.mass) if self.sf.get('which') == 'Lowest Mass' else (lambda d: (d.cost, d.mass))
        self._show_design(min(range(len(self.designs)), key=lambda i: key(self.designs[i])))

    def _show_design(self, i):
        self.selected = i
        d = self.designs[i]
        self.table.delete(*self.table.get_children())
        for row in d.rows():
            self.table.insert('', 'end', values=row)
        self.summary.configure(text=f'Total mass {d.mass:.3f} t    Total cost {d.cost:,.0f}    '
                                    f'Total delta-v {d.dv:,.0f} m/s')
        self._draw_pareto()

    def _draw_pareto(self):
        self.pfig.clear()
        ax = self.pfig.add_subplot(111)
        m = np.array([d.mass for d in self.designs])
        c = np.array([d.cost for d in self.designs])
        ax.plot(m, c, '-', color=CATEGORICAL[0], lw=1.5, alpha=0.6, zorder=1)
        ax.scatter(m, c, s=40, color=CATEGORICAL[0], edgecolors='white', linewidths=1.5, picker=6, zorder=2)
        if self.selected is not None:
            ax.scatter([m[self.selected]], [c[self.selected]], s=120, facecolors='none',
                       edgecolors=INK, linewidths=1.5, zorder=3)
        ax.set_xlabel('Total mass (t)')
        ax.set_ylabel('Total cost (funds)')
        ax.set_title('Pareto front of the optimized rockets (click to inspect)', loc='left')
        style_axes(ax)
        self.pfig.tight_layout()
        self.pcanvas.draw_idle()

    def _on_pick(self, event):
        if len(event.ind):
            self._show_design(int(event.ind[0]))


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use('clam')
    except tk.TclError:
        pass
    EngineMapperApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()

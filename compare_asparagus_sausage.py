"""
Asparagus vs sausage staging.

Produces, in plots/:
  * <Family>_<cond>_TWR<x>.png       best-configuration delta-v/payload maps (the single-stage map,
                                     extended to sausage and asparagus staging)
  * winner_map_<cond>.png            which architecture gives the lightest rocket, for several
                                     TWR requirements, with contours of asparagus' mass saving
  * asp_vs_sausage_dv_twr_<cond>.png asparagus' mass saving over sausage as a function of
                                     delta-v and TWR requirement, for fixed payloads

"Sausage" below always means the best of single stage and sausage (a 1-tank sausage is a
single stage), so a positive saving means asparagus beats every fixed-engine design.
"""
import time
import numpy as np
from matplotlib import pyplot as plt

from Stages.AsparagusStage import AsparagusStage
from Stages.SausageStage import SausageStage, LinearDropStage
from plotting import (plot_config_map, config_size, MAP_KEYS, draw_winner_map, draw_saving_map, saving_pct, save_fig,
                      SAVING_LABEL, INK)

# Search limits.  Sausage/linear may use as many engines as the biggest asparagus lifts off with.
LIMITS = {
    'Linear': dict(max_engines=100),
    'Sausage': dict(max_engines=100, max_drops=5),          # 2..5 tank blocks
    'Asparagus': dict(max_core=36, max_booster=8, max_pairs=4),
}
CLASSES = {'Linear': LinearDropStage, 'Sausage': SausageStage, 'Asparagus': AsparagusStage}
DISPLAY = {'Linear': 'Single stage', 'Sausage': 'Sausage', 'Asparagus': 'Asparagus'}

PL_SPAN = [0.1, 300]
DV_SPAN = [200, 12000]
SPAN = 150


def solve(family, pl, dv, cond, twr, classes=CLASSES, limits=LIMITS):
    return classes[family].solve_grid(pl, dv, cond, twr, **limits[family])


def grids(span=SPAN, pl_span=PL_SPAN, dv_span=DV_SPAN):
    return np.logspace(np.log10(pl_span[0]), np.log10(pl_span[1]), span), np.linspace(*dv_span, span)


def config_maps(cond, twr):
    pl, dv = grids()
    for fam in CLASSES:
        _, idx, cfgs = solve(fam, pl, dv, cond, twr)
        plot_config_map(idx, [c.chart_label or c.label for c in cfgs], [c.engine.name for c in cfgs], pl, dv,
                        f'{DISPLAY[fam]}: lightest rocket, {cond} @ min TWR {twr}', f'{fam}_{cond}_TWR{twr}.png',
                        sizes=[config_size(c) for c in cfgs], key=MAP_KEYS[fam])


def winner_map(cond, twrs=(0.3, 0.8, 1.3, 2.0)):
    pl, dv = grids()
    tw = np.array(twrs)
    res = {fam: solve(fam, pl, dv, cond, tw)[0] for fam in CLASSES}   # (n_twr, n_dv, n_pl)

    fig, axes = plt.subplots(2, 2, figsize=(14, 11), sharex=True, sharey=True)
    for t, ax in enumerate(axes.ravel()):
        draw_winner_map(ax, dv, pl, {DISPLAY[f]: res[f][t] for f in CLASSES}, f'min TWR {tw[t]}')
        if t != 1:   # one legend, to the right of the top-right panel
            ax.get_legend().remove()
        if t < 2:
            ax.set_xlabel('')
        if t % 2:
            ax.set_ylabel('')
    fig.suptitle(f'Lightest architecture ({cond}). Contours: asparagus mass saving vs best single/sausage rocket',
                 x=0.01, ha='left', color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    save_fig(fig, f'winner_map_{cond}.png')
    plt.close(fig)


def dv_twr_saving(cond, payloads, dv, tw, classes=CLASSES, limits=LIMITS):
    """Asparagus saving (%) with shape (len(tw), len(dv), len(payloads))."""
    pl = np.array(payloads, dtype=float)
    res = {fam: solve(fam, pl, dv, cond, tw, classes, limits)[0] for fam in classes}
    return saving_pct(res['Asparagus'], np.minimum(res['Linear'], res['Sausage']))


def dv_twr_map(cond, payloads=(1, 10, 100), n_twr=60, n_dv=120):
    dv = np.linspace(*DV_SPAN, n_dv)
    tw = np.linspace(0.1, 3.0, n_twr)
    sv = dv_twr_saving(cond, payloads, dv, tw)

    fig, axes = plt.subplots(1, len(payloads), figsize=(6 * len(payloads), 5.5), sharey=True)
    axes = np.atleast_1d(axes)
    for j, ax in enumerate(axes):
        pc = draw_saving_map(ax, dv, tw, sv[:, :, j], 'Delta-V (m/s)',
                             'Minimum TWR required in every phase' if j == 0 else '', f'Payload {payloads[j]:g} t')
    cb = fig.colorbar(pc, ax=axes, shrink=0.85, extend='both')
    cb.set_label(SAVING_LABEL)
    fig.suptitle(f'Where asparagus beats sausage staging ({cond}); black line = break-even, hatched = infeasible',
                 x=0.01, ha='left', color=INK)
    save_fig(fig, f'asp_vs_sausage_dv_twr_{cond}.png')
    plt.close(fig)


def main():
    for cond in ('vac', 'asl'):
        t0 = time.time()
        config_maps(cond, 1.3)
        winner_map(cond)
        dv_twr_map(cond)
        print(f'{cond}: done in {time.time() - t0:.0f} s')


if __name__ == '__main__':
    main()

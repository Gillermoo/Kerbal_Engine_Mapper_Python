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
import os
import time
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.colors import ListedColormap, LinearSegmentedColormap
from matplotlib.patches import Patch

from Stages.AsparagusStage import AsparagusStage
from Stages.SausageStage import SausageStage, LinearDropStage
from Stages.staging_plots import plot_config_map, _style, INK, INK2

# Search limits.  Sausage/linear may use as many engines as the biggest asparagus lifts off with.
LIMITS = {
    'Linear': dict(max_engines=100),
    'Sausage': dict(max_engines=100, max_drops=5),          # 2..5 tank blocks
    'Asparagus': dict(max_core=36, max_booster=8, max_pairs=4),
}
CLASSES = {'Linear': LinearDropStage, 'Sausage': SausageStage, 'Asparagus': AsparagusStage}

PL_SPAN = [0.1, 300]
DV_SPAN = [200, 12000]
SPAN = 150

FAMILY_COLOR = {'Single stage': '#257de0', 'Sausage': '#f47230', 'Asparagus': '#00b894'}
DIVERGING = LinearSegmentedColormap.from_list(
    'asp_saus', ['#8f1d1e', '#ec4647', '#f5a3a3', '#efefef', '#84b9f3', '#257de0', '#0e3d7e'])


def solve(family, pl, dv, cond, twr):
    cls = CLASSES[family]
    return cls.solve_grid(pl, dv, cond, twr, **LIMITS[family])


def saving_pct(m_asp, m_saus):
    """Asparagus mass saving relative to the best fixed-engine rocket, in % (positive = asparagus lighter)."""
    with np.errstate(invalid='ignore', divide='ignore'):
        s = (m_saus - m_asp) / m_saus * 100
    s[np.isinf(m_saus) & np.isfinite(m_asp)] = 100        # only asparagus can do it
    s[np.isinf(m_asp) & np.isfinite(m_saus)] = -100       # only sausage can do it
    s[np.isinf(m_asp) & np.isinf(m_saus)] = np.nan        # nothing can do it
    return s


def config_maps(cond, twr):
    pl = np.logspace(np.log10(PL_SPAN[0]), np.log10(PL_SPAN[1]), SPAN)
    dv = np.linspace(*DV_SPAN, SPAN)
    for fam in CLASSES:
        _, idx, cfgs = solve(fam, pl, dv, cond, twr)
        name = 'Single stage' if fam == 'Linear' else fam
        plot_config_map(idx, cfgs, pl, dv, f'{name}: lightest rocket, {cond} @ min TWR {twr}',
                        f'{fam}_{cond}_TWR{twr}.png')


def winner_map(cond, twrs=(0.3, 0.8, 1.3, 2.0)):
    pl = np.logspace(np.log10(PL_SPAN[0]), np.log10(PL_SPAN[1]), SPAN)
    dv = np.linspace(*DV_SPAN, SPAN)
    tw = np.array(twrs)
    res = {fam: solve(fam, pl, dv, cond, tw)[0] for fam in CLASSES}   # (n_twr, n_dv, n_pl)

    fig, axes = plt.subplots(2, 2, figsize=(14, 11), sharex=True, sharey=True)
    cmap = ListedColormap(['#ffffff'] + list(FAMILY_COLOR.values()))
    DV, PL = np.meshgrid(dv, pl, indexing='ij')
    for t, ax in enumerate(axes.ravel()):
        stack = np.stack([res['Linear'][t], res['Sausage'][t], res['Asparagus'][t]])
        win = np.argmin(stack, axis=0) + 1
        win[np.all(np.isinf(stack), axis=0)] = 0
        ax.pcolormesh(DV, PL, win, cmap=cmap, vmin=-0.5, vmax=3.5, shading='nearest', rasterized=True, alpha=0.8)
        sv = saving_pct(res['Asparagus'][t], np.minimum(res['Linear'][t], res['Sausage'][t]))
        cs = ax.contour(DV, PL, sv, levels=[-10, -5, 0, 5, 10, 20, 30], colors=INK, linewidths=0.7)
        ax.clabel(cs, fmt='%+d%%', fontsize=7)
        ax.set_yscale('log')
        ax.set_title(f'min TWR {tw[t]}', loc='left', color=INK)
        _style(ax)
    for ax in axes[-1]:
        ax.set_xlabel('Delta-V (m/s)')
    for ax in axes[:, 0]:
        ax.set_ylabel('Payload (t)')
    handles = [Patch(color=c, label=k) for k, c in FAMILY_COLOR.items()] + \
              [Patch(facecolor='#ffffff', edgecolor='#c2c2c2', label='Infeasible')]
    fig.legend(handles=handles, loc='upper right', ncol=4, frameon=False)
    fig.suptitle(f'Lightest architecture ({cond}). Contours: asparagus mass saving vs best single/sausage rocket',
                 x=0.01, ha='left', color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join('plots', f'winner_map_{cond}.png'), dpi=150)
    plt.close(fig)


def dv_twr_map(cond, payloads=(1, 10, 100), n_twr=60, n_dv=120):
    dv = np.linspace(*DV_SPAN, n_dv)
    tw = np.linspace(0.1, 3.0, n_twr)
    pl = np.array(payloads, dtype=float)
    res = {fam: solve(fam, pl, dv, cond, tw) for fam in CLASSES}      # (n_twr, n_dv, n_pl)
    m_saus = np.minimum(res['Linear'][0], res['Sausage'][0])
    m_asp = res['Asparagus'][0]
    sv = saving_pct(m_asp, m_saus)

    fig, axes = plt.subplots(1, len(payloads), figsize=(6 * len(payloads), 5.5), sharey=True)
    DV, TW = np.meshgrid(dv, tw)
    for j, ax in enumerate(np.atleast_1d(axes)):
        z = sv[:, :, j]
        ax.set_facecolor('#ffffff')
        ax.contourf(DV, TW, np.isnan(z).astype(float), levels=[0.5, 1.5], colors='none', hatches=['///'])
        pc = ax.pcolormesh(DV, TW, np.ma.masked_invalid(z), cmap=DIVERGING, vmin=-30, vmax=30,
                           shading='nearest', rasterized=True)
        cs = ax.contour(DV, TW, np.nan_to_num(z, nan=-999), levels=[0], colors=INK, linewidths=1.2)
        ax.set_title(f'Payload {payloads[j]:g} t', loc='left', color=INK)
        ax.set_xlabel('Delta-V (m/s)')
        _style(ax)
    np.atleast_1d(axes)[0].set_ylabel('Minimum TWR required in every phase')
    cb = fig.colorbar(pc, ax=axes, shrink=0.85, extend='both')
    cb.set_label('Asparagus mass saving vs best single/sausage (%)\nblue = asparagus lighter, red = sausage lighter',
                 color=INK2)
    fig.suptitle(f'Where asparagus beats sausage staging ({cond}); black line = break-even, hatched = infeasible',
                 x=0.01, ha='left', color=INK)
    fig.savefig(os.path.join('plots', f'asp_vs_sausage_dv_twr_{cond}.png'), dpi=150, bbox_inches='tight')
    plt.close(fig)
    return dv, tw, pl, res


def main():
    os.makedirs('plots', exist_ok=True)
    for cond in ('vac', 'asl'):
        t0 = time.time()
        config_maps(cond, 1.3)
        winner_map(cond)
        dv_twr_map(cond)
        print(f'{cond}: done in {time.time() - t0:.0f} s')


if __name__ == '__main__':
    main()

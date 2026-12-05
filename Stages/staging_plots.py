"""Plot helpers shared by the drop-staging (sausage / asparagus) classes and comparison script."""
import os
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch

# Fixed categorical order (never cycled); anything past slot 7 folds into "Other".
CATEGORICAL = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2']
OTHER = '#b0b0b0'
INFEASIBLE = '#efefef'
INK = '#191919'
INK2 = '#666666'
GRID = '#e7e7e7'


def _style(ax):
    ax.grid(which='both', color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_color('#c2c2c2')
    ax.tick_params(colors=INK2)
    ax.xaxis.label.set_color(INK2)
    ax.yaxis.label.set_color(INK2)


def plot_config_map(best_idx, configs, pl, dv, title, filename, ax=None, label_min_frac=0.004):
    """
    Delta-v vs payload map of the best configuration, in the style of RocketStage.plotDVPLDiagram:
    regions are coloured by engine type, outlined where the configuration changes, and labelled.
    """
    own_fig = ax is None
    if own_fig:
        fig, ax = plt.subplots(figsize=(11, 9))

    valid = best_idx >= 0
    names = np.array([configs[i].engine.name if i >= 0 else '' for i in best_idx.ravel()]).reshape(best_idx.shape)
    uniq, counts = np.unique(names[valid], return_counts=True)
    order = uniq[np.argsort(-counts)]
    colored = list(order[:len(CATEGORICAL)])
    eng_code = np.full(best_idx.shape, -1)
    for k, n in enumerate(colored):
        eng_code[names == n] = k
    eng_code[valid & (eng_code == -1)] = len(CATEGORICAL)

    cmap = ListedColormap([INFEASIBLE] + CATEGORICAL + [OTHER])
    DV, PL = np.meshgrid(dv, pl, indexing='ij')
    ax.pcolormesh(DV, PL, eng_code + 1, cmap=cmap, vmin=-0.5, vmax=len(CATEGORICAL) + 1.5,
                  shading='nearest', rasterized=True, alpha=0.85)

    # Outline regions where the configuration (engine count, staging) changes
    edge = np.zeros(best_idx.shape, dtype=bool)
    edge[1:, :] |= best_idx[1:, :] != best_idx[:-1, :]
    edge[:, 1:] |= best_idx[:, 1:] != best_idx[:, :-1]
    ax.pcolormesh(DV, PL, np.ma.masked_where(~edge, edge), cmap=ListedColormap(['white']),
                  shading='nearest', rasterized=True, alpha=0.45)

    # Label each large enough region at the cell closest to its centroid
    total = best_idx.size
    for cid in np.unique(best_idx[valid]):
        pts = np.argwhere(best_idx == cid)
        if len(pts) < label_min_frac * total:
            continue
        c = pts.mean(axis=0)
        p = pts[np.argmin(((pts - c) ** 2).sum(axis=1))]
        ax.plot(dv[p[0]], pl[p[1]], 'o', ms=3, color=INK)
        ax.text(dv[p[0]], pl[p[1]], ' ' + configs[cid].label, fontsize=7, color=INK,
                rotation=20, rotation_mode='anchor')

    ax.set_yscale('log')
    ax.set_xlabel('Delta-V (m/s)')
    ax.set_ylabel('Payload (t)')
    ax.set_title(title, color=INK, loc='left')
    _style(ax)
    handles = [Patch(color=CATEGORICAL[k], label=n) for k, n in enumerate(colored)]
    if len(order) > len(colored):
        handles.append(Patch(color=OTHER, label='Other engines'))
    handles.append(Patch(color=INFEASIBLE, label='Infeasible'))
    ax.legend(handles=handles, loc='upper right', fontsize=8, frameon=True)
    if own_fig:
        os.makedirs('plots', exist_ok=True)
        fig.tight_layout()
        fig.savefig(os.path.join('plots', filename), dpi=150)
        plt.close(fig)
    return ax

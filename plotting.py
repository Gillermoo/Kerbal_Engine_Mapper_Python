"""
Shared plotting for the engine mapper: the scripts, the stage classes and the GUI app all draw
through these functions so every chart uses the same colours and layout.

Colours: engines get a fixed categorical order (most-used engine first, never randomised),
anything past the 7th engine folds into grey "Other", and comparison maps use a blue/red
diverging scale with a neutral grey midpoint.
"""
import os
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.colors import ListedColormap, LinearSegmentedColormap
from matplotlib.patches import Patch
from matplotlib.collections import LineCollection

import matplotlib
from matplotlib import patheffects

THEMES = {
    'light': dict(
        CATEGORICAL=['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2'],
        OTHER='#b0b0b0', INFEASIBLE='#f3f3f3', INK='#191919', INK2='#666666', GRID='#e7e7e7',
        AXIS='#c2c2c2', SURFACE='#ffffff',
        DIVERGING=['#8f1d1e', '#ec4647', '#f5a3a3', '#efefef', '#84b9f3', '#257de0', '#0e3d7e']),
    'dark': dict(
        CATEGORICAL=['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef'],
        OTHER='#5d6474', INFEASIBLE='#1e2431', INK='#e8ecf2', INK2='#9aa3b2', GRID='#242b3a',
        AXIS='#3a4254', SURFACE='#161b26',
        DIVERGING=['#f19a9a', '#eb6263', '#a8393a', '#3a3f4a', '#1b64be', '#338ced', '#9dc8f7']),
}

CATEGORICAL = OTHER = INFEASIBLE = INK = INK2 = GRID = AXIS = SURFACE = None
FAMILY_COLOR = {}
DIVERGING = None
THEME = 'light'


def use_theme(name='light'):
    """Switch every chart drawn afterwards to the 'light' or 'dark' theme (also sets matplotlib rcParams)."""
    global CATEGORICAL, OTHER, INFEASIBLE, INK, INK2, GRID, AXIS, SURFACE, FAMILY_COLOR, DIVERGING, THEME
    t = THEMES[name]
    THEME = name
    CATEGORICAL, OTHER, INFEASIBLE = t['CATEGORICAL'], t['OTHER'], t['INFEASIBLE']
    INK, INK2, GRID, AXIS, SURFACE = t['INK'], t['INK2'], t['GRID'], t['AXIS'], t['SURFACE']
    FAMILY_COLOR = {'Single stage': CATEGORICAL[0], 'Sausage': CATEGORICAL[1], 'Asparagus': CATEGORICAL[2]}
    DIVERGING = LinearSegmentedColormap.from_list('asp_saus_' + name, t['DIVERGING'])
    matplotlib.rcParams.update({
        'figure.facecolor': SURFACE, 'axes.facecolor': SURFACE, 'savefig.facecolor': SURFACE,
        'text.color': INK, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
        'axes.edgecolor': AXIS, 'hatch.color': INK2, 'legend.labelcolor': INK2,
    })


use_theme('light')

PLOT_DIR = 'plots'


def style_axes(ax):
    ax.grid(which='both', color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.xaxis.label.set_color(INK2)
    ax.yaxis.label.set_color(INK2)
    ax.title.set_color(INK)


def save_fig(fig, filename, **kwargs):
    """Save a figure into plots/, creating the folder if needed."""
    os.makedirs(PLOT_DIR, exist_ok=True)
    if not os.path.splitext(filename)[1]:
        filename += '.png'
    path = os.path.join(PLOT_DIR, filename)
    fig.savefig(path, dpi=150, bbox_inches='tight', **kwargs)
    return path


def engine_colors(best_idx, engine_names):
    """
    Map each grid cell to a colour code by engine: 0..6 for the seven engines covering the most
    area, 7 for any other engine, -1 for infeasible.  Returns (codes, coloured engine names, has_other).
    """
    engine_names = np.asarray(engine_names, dtype=object)
    valid = best_idx >= 0
    names = np.full(best_idx.shape, '', dtype=object)
    names[valid] = engine_names[best_idx[valid]]
    uniq, counts = np.unique(names[valid].astype(str), return_counts=True)
    order = list(uniq[np.argsort(-counts, kind='stable')])
    colored = order[:len(CATEGORICAL)]
    codes = np.full(best_idx.shape, -1)
    codes[valid] = len(CATEGORICAL)
    for k, n in enumerate(colored):
        codes[names == n] = k
    return codes, colored, len(order) > len(colored)


def draw_config_map(ax, best_idx, labels, engine_names, pl, dv, title='', label_min_frac=0.004, max_labels=30):
    """
    Delta-v (x) vs payload (y, log) map of the best rocket in each cell.

    best_idx[i_dv, i_pl] indexes into labels / engine_names (-1 = infeasible).  Regions are coloured
    by engine, configuration boundaries (engine count, staging) are drawn as faint white lines and
    every region big enough gets its label.
    """
    codes, colored, has_other = engine_colors(best_idx, engine_names)
    cmap = ListedColormap([INFEASIBLE] + CATEGORICAL + [OTHER])
    DV, PL = np.meshgrid(dv, pl, indexing='ij')
    ax.pcolormesh(DV, PL, codes + 1, cmap=cmap, vmin=-0.5, vmax=len(CATEGORICAL) + 1.5,
                  shading='nearest', rasterized=True)

    # Thin white lines on the cell borders where the configuration changes
    xe = _cell_edges(dv, log=False)
    ye = _cell_edges(pl, log=True)
    segs = []
    for i, j in np.argwhere(best_idx[1:, :] != best_idx[:-1, :]):
        segs.append([(xe[i + 1], ye[j]), (xe[i + 1], ye[j + 1])])
    for i, j in np.argwhere(best_idx[:, 1:] != best_idx[:, :-1]):
        segs.append([(xe[i], ye[j + 1]), (xe[i + 1], ye[j + 1])])
    if segs:
        ax.add_collection(LineCollection(segs, colors='white', linewidths=0.5, alpha=0.8))

    # Label the largest regions at the cell closest to their centroid
    valid = best_idx >= 0
    ids, counts = np.unique(best_idx[valid], return_counts=True)
    order = np.argsort(-counts)
    for cid, n in zip(ids[order][:max_labels], counts[order][:max_labels]):
        if n < label_min_frac * best_idx.size:
            break
        pts = np.argwhere(best_idx == cid)
        c = pts.mean(axis=0)
        p = pts[np.argmin(((pts - c) ** 2).sum(axis=1))]
        ax.plot(dv[p[0]], pl[p[1]], 'o', ms=3, color=INK, mec=SURFACE, mew=0.6)
        ax.text(dv[p[0]], pl[p[1]], ' ' + labels[cid], fontsize=7, color=INK, rotation=20,
                rotation_mode='anchor', clip_on=True,
                path_effects=[patheffects.withStroke(linewidth=2, foreground=SURFACE, alpha=0.7)])

    ax.set_yscale('log')
    ax.set_xlim(dv[0], dv[-1])
    ax.set_ylim(pl[0], pl[-1])
    ax.set_xlabel('Delta-V (m/s)')
    ax.set_ylabel('Payload (t)')
    ax.set_title(title, loc='left')
    style_axes(ax)
    handles = [Patch(color=CATEGORICAL[k], label=n) for k, n in enumerate(colored)]
    if has_other:
        handles.append(Patch(color=OTHER, label='Other engines'))
    handles.append(Patch(facecolor=INFEASIBLE, edgecolor=AXIS, label='Infeasible'))
    ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(1.01, 1), fontsize=8, frameon=False)


def _cell_edges(centers, log):
    """Cell boundaries around grid centres (geometric midpoints on a log axis)."""
    c = np.log(centers) if log else np.asarray(centers, dtype=float)
    if len(c) == 1:
        e = np.array([c[0] - 0.5, c[0] + 0.5])
    else:
        mid = (c[1:] + c[:-1]) / 2
        e = np.concatenate(([2 * c[0] - mid[0]], mid, [2 * c[-1] - mid[-1]]))
    return np.exp(e) if log else e


def plot_config_map(best_idx, labels, engine_names, pl, dv, title, filename):
    """draw_config_map into its own figure, saved as plots/<filename>."""
    fig, ax = plt.subplots(figsize=(12, 9))
    draw_config_map(ax, best_idx, labels, engine_names, pl, dv, title)
    fig.tight_layout()
    path = save_fig(fig, filename)
    plt.close(fig)
    return path


def saving_pct(m_asp, m_ref):
    """Mass saving of asparagus over a reference rocket in % (positive = asparagus lighter)."""
    with np.errstate(invalid='ignore', divide='ignore'):
        s = (m_ref - m_asp) / m_ref * 100
    s[np.isinf(m_ref) & np.isfinite(m_asp)] = 100        # only asparagus can do it
    s[np.isinf(m_asp) & np.isfinite(m_ref)] = -100       # only the reference can do it
    s[np.isinf(m_asp) & np.isinf(m_ref)] = np.nan        # nothing can do it
    return s


def draw_winner_map(ax, dv, pl, masses, title='', contour_saving=True):
    """
    Which architecture is lightest at each (dv, payload).  masses: dict of
    {'Single stage'|'Sausage'|'Asparagus': array(len(dv), len(pl))}.
    Contours show the asparagus saving over the best of the others.
    """
    names = [n for n in FAMILY_COLOR if n in masses]
    stack = np.stack([masses[n] for n in names])
    win = np.argmin(stack, axis=0) + 1
    win[np.all(np.isinf(stack), axis=0)] = 0
    cmap = ListedColormap([INFEASIBLE] + [FAMILY_COLOR[n] for n in names])
    DV, PL = np.meshgrid(dv, pl, indexing='ij')
    ax.pcolormesh(DV, PL, win, cmap=cmap, vmin=-0.5, vmax=len(names) + 0.5, shading='nearest',
                  rasterized=True, alpha=0.8)
    if contour_saving and 'Asparagus' in masses and len(names) > 1:
        others = np.min(np.stack([masses[n] for n in names if n != 'Asparagus']), axis=0)
        sv = saving_pct(masses['Asparagus'], others)
        if np.isfinite(sv).any():
            cs = ax.contour(DV, PL, sv, levels=[-10, 0, 10, 20, 30], colors=INK, linewidths=0.6, alpha=0.6)
            ax.clabel(cs, fmt='%+d%%', fontsize=7)
    ax.set_yscale('log')
    ax.set_xlabel('Delta-V (m/s)')
    ax.set_ylabel('Payload (t)')
    ax.set_title(title, loc='left')
    style_axes(ax)
    handles = [Patch(color=FAMILY_COLOR[n], label=n) for n in names] + \
              [Patch(facecolor=INFEASIBLE, edgecolor=AXIS, label='Infeasible')]
    ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(1.01, 1), fontsize=8, frameon=False)


def draw_saving_map(ax, x, y, saving, xlabel, ylabel, title='', log_y=False, limit=30):
    """
    Diverging map of asparagus' % mass saving, saving[i_y, i_x]; black line = break-even,
    hatched = infeasible for both.  Returns the mappable for a colorbar.
    """
    X, Y = np.meshgrid(x, y)
    nan = np.isnan(saving)
    if nan.any():
        ax.contourf(X, Y, nan.astype(float), levels=[0.5, 1.5], colors='none', hatches=['///'])
    pc = ax.pcolormesh(X, Y, np.ma.masked_invalid(saving), cmap=DIVERGING, vmin=-limit, vmax=limit,
                       shading='nearest', rasterized=True)
    z = np.nan_to_num(saving, nan=-999)
    if (z > 0).any() and (z < 0).any():
        ax.contour(X, Y, z, levels=[0], colors=INK, linewidths=1.2)
    if log_y:
        ax.set_yscale('log')
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc='left')
    style_axes(ax)
    return pc


SAVING_LABEL = 'Asparagus mass saving vs best single/sausage (%)\nblue = asparagus lighter, red = sausage lighter'

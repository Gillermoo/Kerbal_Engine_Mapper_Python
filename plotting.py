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


def _shade(color, t):
    """Lighten (t < 0, toward white) or darken (t > 0, toward black) a hex colour."""
    rgb = np.array(matplotlib.colors.to_rgb(color))
    rgb = rgb + (1 - rgb) * (-t) if t < 0 else rgb * (1 - t)
    return tuple(np.clip(rgb, 0, 1))


def config_colors(best_idx, engine_names, sizes=None):
    """
    A colour per configuration: the hue says which engine, the shade which configuration of it.
    Within an engine, configurations are ordered by sizes[config] (e.g. engines at liftoff) when given,
    otherwise by where they sit on the payload axis, and shaded from light (smallest) to dark (largest).

    Returns (colors: dict config index -> rgb, coloured engine names, has_other).
    """
    codes, colored, has_other = engine_colors(best_idx, engine_names)
    base = CATEGORICAL + [OTHER]
    valid = best_idx >= 0
    groups = {}
    for cid in np.unique(best_idx[valid]):
        cells = best_idx == cid
        code = int(codes[cells][0])
        centroid = np.argwhere(cells)[:, 1].mean()        # mean payload index
        key = (sizes[cid], centroid) if sizes is not None else (centroid, 0)
        groups.setdefault(code, []).append((key, cid))
    light, dark = (0.5, 0.35) if THEME == 'dark' else (0.6, 0.3)
    colors = {}
    for code, members in groups.items():
        members.sort()
        n = len(members)
        for r, (_, cid) in enumerate(members):
            t = 0.0 if n == 1 else -light + (light + dark) * r / (n - 1)
            colors[cid] = _shade(base[code], t)
    return colors, colored, has_other


# Legend for the short region codes that draw_config_map writes on the maps, by staging family
MAP_KEYS = {
    'Linear': 'Labels: number of engines',
    'Sausage': 'Labels: engines · drop tanks   (4·3 = 4 engines, 3 tanks dropped one at a time)',
    'Asparagus': 'Labels: core engines + booster pairs × engines per booster   (2+3×1 = 2 core, 3 pairs of 1, 8 engines)',
}


def draw_config_map(ax, best_idx, labels, engine_names, pl, dv, title='', label_min_frac=0.004, max_labels=30,
                    sizes=None, key=''):
    """
    Delta-v (x) vs payload (y, log) map of the best rocket in each cell.

    best_idx[i_dv, i_pl] indexes into labels / engine_names (-1 = infeasible).  The hue of a region is
    its engine and the shade its configuration: with sizes (one number per configuration, e.g. engines at
    liftoff) darker means bigger, otherwise darker means used for bigger payloads.  Every region big
    enough gets its label (keep them short and explain them with key, drawn above the plot).
    """
    colors, colored, has_other = config_colors(best_idx, engine_names, sizes)
    ids = sorted(colors)
    slot = {cid: k + 1 for k, cid in enumerate(ids)}
    grid = np.zeros(best_idx.shape, dtype=int)
    for cid, k in slot.items():
        grid[best_idx == cid] = k
    cmap = ListedColormap([matplotlib.colors.to_rgb(INFEASIBLE)] + [colors[c] for c in ids])
    DV, PL = np.meshgrid(dv, pl, indexing='ij')
    ax.pcolormesh(DV, PL, grid, cmap=cmap, vmin=-0.5, vmax=len(ids) + 0.5, shading='nearest', rasterized=True)

    # Label the largest regions at the cell closest to their centroid, skipping labels that would collide
    valid = best_idx >= 0
    ids, counts = np.unique(best_idx[valid], return_counts=True)
    order = np.argsort(-counts)
    placed = []
    for cid, n in zip(ids[order], counts[order]):
        if n < label_min_frac * best_idx.size or len(placed) >= max_labels:
            break
        pts = np.argwhere(best_idx == cid)
        c = pts.mean(axis=0)
        p = pts[np.argmin(((pts - c) ** 2).sum(axis=1))]
        fx, fy = p[0] / max(len(dv) - 1, 1), p[1] / max(len(pl) - 1, 1)    # position as axes fraction
        lines = labels[cid].count('\n') + 1
        if any(abs(fx - x) < 0.1 and abs(fy - y) < 0.03 * (lines + l) for x, y, l in placed):
            continue
        placed.append((fx, fy, lines))
        right = fx > 0.72
        ax.plot(dv[p[0]], pl[p[1]], 'o', ms=3, color=INK, mec=SURFACE, mew=0.6)
        ax.text(dv[p[0]], pl[p[1]], (labels[cid] + ' ') if right else (' ' + labels[cid]), fontsize=7.5, color=INK,
                ha='right' if right else 'left', va='center', linespacing=1.15, clip_on=True,
                path_effects=[patheffects.withStroke(linewidth=1.6, foreground=SURFACE, alpha=0.6)])

    ax.set_yscale('log')
    ax.set_xlim(dv[0], dv[-1])
    ax.set_ylim(pl[0], pl[-1])
    ax.set_xlabel('Delta-V (m/s)')
    ax.set_ylabel('Payload (t)')
    ax.set_title(title, loc='left', pad=20 if key else None)
    if key:
        ax.text(0, 1.012, key + '   ·   colour = engine', transform=ax.transAxes, fontsize=8, color=INK2,
                ha='left', va='bottom')
    style_axes(ax)
    handles = [Patch(color=CATEGORICAL[k], label=n) for k, n in enumerate(colored)]
    if has_other:
        handles.append(Patch(color=OTHER, label='Other engines'))
    handles.append(Patch(facecolor=INFEASIBLE, edgecolor=AXIS, label='Infeasible'))
    leg = ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(1.01, 1), fontsize=8, frameon=False,
                    title='Engine\n(lighter shade = fewer engines,\n darker = more)' if sizes is not None
                    else 'Engine\n(shade = configuration)', title_fontsize=7.5)
    leg._legend_box.align = 'left'
    leg.get_title().set_color(INK2)


def config_size(cfg):
    """Size of a drop-staging configuration for shading: engines at liftoff, then number of phases."""
    return cfg.n[0] + 0.01 * len(cfg.n)


def plot_config_map(best_idx, labels, engine_names, pl, dv, title, filename, sizes=None, key=''):
    """draw_config_map into its own figure, saved as plots/<filename>."""
    fig, ax = plt.subplots(figsize=(12, 9))
    draw_config_map(ax, best_idx, labels, engine_names, pl, dv, title, sizes=sizes, key=key)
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

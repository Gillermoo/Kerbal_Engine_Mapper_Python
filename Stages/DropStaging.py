"""
Vectorized solver for "drop" staging architectures that use a single engine type:

    * Linear (single stage)  - N engines, one tank block, nothing dropped.
    * Sausage                - N engines that stay for the whole flight, k equal tank blocks
                               that are emptied and decoupled one after another.
    * Asparagus              - a centre core (n_c engines, 1 tank block) plus s pairs of side
                               boosters (n_b engines and 1 tank block each).  With ideal
                               cross-feed every running engine drains the outermost pair, so
                               each pair is dropped *together with its engines* as soon as it
                               is empty.  This is the model used by aspStage/aspDV in the
                               Matlab version of this tool.

Every architecture is described as a list of burn phases.  For phase p:

    n_p   engines running (and attached)
    u_p   tank blocks still attached at the start of the phase
    b_p   tank blocks whose fuel is burned during the phase (dropped at its end)

    m_start = PL + n_p * m_eng + u_p * Mt
    m_end   = m_start - b_p * Mt * (1 - f)          f = structural fraction of a tank
    dv     += Isp * g * ln(m_start / m_end)
    TWR_p   = n_p * T / (m_start * g)               must be >= TWR_req in *every* phase

All tank blocks have the same mass Mt (as in the Matlab model).  For a payload, Mt is swept on
a fine log grid, which gives delta-v as a monotonic function of Mt; that curve is inverted to
find the lightest rocket for every requested delta-v.

Decoupler, nose-cone and fuel-line masses are ignored, and asparagus cross-feed is ideal.
"""
from dataclasses import dataclass
import numpy as np

G0 = 9.8


@dataclass
class Config:
    family: str          # 'Linear', 'Sausage' or 'Asparagus'
    engine: object       # Engine instance
    n: np.ndarray        # engines running per phase
    u: np.ndarray        # tank blocks attached at phase start
    b: np.ndarray        # tank blocks burned (then dropped) in phase
    label: str           # one line, for tables and readouts
    chart_label: str = ''  # short code for labelling map regions, explained by plotting.MAP_KEYS

    @property
    def liftoff_engines(self):
        return int(self.n[0])


def engine_label(n, name):
    """'4 × Dart'"""
    return f'{n} × {name}'


def linear_config(eng, n_eng):
    return Config('Linear', eng, np.array([n_eng]), np.array([1]), np.array([1]),
                  engine_label(n_eng, eng.name), f'{n_eng}')


def sausage_config(eng, n_eng, k):
    n = np.full(k, n_eng)
    u = np.arange(k, 0, -1)
    b = np.ones(k, dtype=int)
    return Config('Sausage', eng, n, u, b, f'{engine_label(n_eng, eng.name)} · {k} drop tanks',
                  f'{n_eng}·{k}')


def asparagus_config(eng, n_core, n_booster, s):
    q = np.arange(s, -1, -1)                 # pairs still attached: s, s-1, ..., 0
    n = n_core + 2 * q * n_booster
    u = 2 * q + 1
    b = np.where(q > 0, 2, 1)
    pairs = f'{s} booster pair{"s" if s > 1 else ""}'
    total = n_core + 2 * s * n_booster
    return Config('Asparagus', eng, n, u, b,
                  f'{n_core} core + {pairs} of {n_booster} {eng.name} ({total} engines)',
                  f'{n_core}+{s}×{n_booster}')


def _allowed_counts(eng, max_n):
    counts = np.arange(1, max_n + 1)
    if eng.is_radial:                        # radial engines come in symmetric pairs
        counts = counts[counts >= 2]
    return counts


def build_configs(engines, family, max_engines=30, max_drops=5, max_core=6, max_booster=6,
                  max_pairs=4):
    """Enumerate every configuration of one family for a list of engines."""
    configs = []
    for eng in engines:
        if family == 'Linear':
            configs += [linear_config(eng, n) for n in _allowed_counts(eng, max_engines)]
        elif family == 'Sausage':
            configs += [sausage_config(eng, n, k) for n in _allowed_counts(eng, max_engines)
                        for k in range(2, max_drops + 1)]
        elif family == 'Asparagus':
            configs += [asparagus_config(eng, nc, nb, s)
                        for nc in _allowed_counts(eng, max_core)
                        for nb in _allowed_counts(eng, max_booster)
                        for s in range(1, max_pairs + 1)]
        else:
            raise ValueError(family)
    return configs


def solve_config(cfg, pl, dv, twr_req, asl_or_vac, struct_frac, n_mt=600):
    """
    Lightest liftoff mass of one configuration on a (dv, pl) grid.

    twr_req may be a scalar or a 1-D array.  Returns m0 with shape (len(dv), len(pl)), or
    (len(twr_req), len(dv), len(pl)) for an array; np.inf where the config cannot reach the
    delta-v or cannot hold TWR >= twr_req in every phase.
    """
    eng = cfg.engine
    isp = eng.isp_asl if asl_or_vac == 'asl' else eng.isp_vac
    thrust = eng.thrust_asl if asl_or_vac == 'asl' else eng.thrust_vac
    f = struct_frac
    scalar = np.ndim(twr_req) == 0
    twr_req = np.atleast_1d(twr_req).astype(float)

    pl = np.atleast_1d(pl).astype(float)
    dv = np.atleast_1d(dv).astype(float)
    m_eng_max = cfg.n.max() * eng.mass
    # Tank block mass grid, scaled to each payload: shape (n_pl, n_mt)
    ratio = np.logspace(-5, 4, n_mt)
    mt = (pl[:, None] + m_eng_max) * ratio[None, :]

    dv_curve = np.zeros_like(mt)
    twr_min = np.full_like(mt, np.inf)       # lowest phase-start TWR over the flight
    for n_p, u_p, b_p in zip(cfg.n, cfg.u, cfg.b):
        m_start = pl[:, None] + n_p * eng.mass + u_p * mt
        m_end = m_start - b_p * mt * (1 - f)
        dv_curve += isp * G0 * np.log(m_start / m_end)
        twr_min = np.minimum(twr_min, n_p * thrust / (m_start * G0))
    log_m0 = np.log(pl[:, None] + cfg.n[0] * eng.mass + cfg.u[0] * mt)

    out = np.full((len(twr_req), len(dv), len(pl)), np.inf)
    for j in range(len(pl)):
        # Mass if TWR were unconstrained (dv_curve is increasing in Mt)
        m_all = np.exp(np.interp(dv, dv_curve[j], log_m0[j], left=np.nan, right=np.nan))
        m_all[np.isnan(m_all)] = np.inf
        # twr_min falls as tanks grow, so each TWR requirement caps the reachable delta-v
        n_ok = (twr_min[j][None, :] >= twr_req[:, None]).sum(axis=1)   # feasible prefix length
        for t, n in enumerate(n_ok):
            if n == 0:
                continue
            res = m_all.copy()
            res[dv > dv_curve[j, n - 1]] = np.inf
            out[t, :, j] = res
    return out[0] if scalar else out


def solve_family(configs, pl, dv, twr_req, asl_or_vac, struct_frac_fn, progress=None):
    """
    Best (minimum liftoff mass) rocket of a family on a (dv, pl) grid.

    Returns (min_mass, best_idx) with shapes (len(dv), len(pl)) (with a leading len(twr_req)
    axis when twr_req is an array); best_idx = -1 where nothing in the family is feasible.
    progress, if given, is called with the fraction of configurations done.
    """
    pl = np.atleast_1d(pl)
    shape = (len(dv), len(pl)) if np.ndim(twr_req) == 0 else (len(twr_req), len(dv), len(pl))
    best = np.full(shape, np.inf)
    best_idx = np.full(shape, -1, dtype=int)
    for i, cfg in enumerate(configs):
        m0 = solve_config(cfg, pl, dv, twr_req, asl_or_vac, struct_frac_fn(cfg.engine))
        better = m0 < best
        best[better] = m0[better]
        best_idx[better] = i
        if progress and (i % 50 == 0 or i == len(configs) - 1):
            progress((i + 1) / len(configs))
    return best, best_idx

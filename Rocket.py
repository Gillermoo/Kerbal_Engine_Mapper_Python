"""
Multi-stage rocket planner (the Python counterpart of Rocket.m in the Matlab version).

A rocket is described top-down: a payload, then the stages under it, each with its own
delta-v, flight condition and TWR requirement.  Stages can be single stage ('Linear'),
'Sausage' or 'Asparagus'.  Planning works upward from the payload: every stage is optimized for
every candidate rocket above it, and the set of candidates is pruned to the pareto front of
(total cost, total mass) at each step, so both the lightest and the cheapest rocket survive.
"""
from dataclasses import dataclass, field
import numpy as np

from Engine import Engine, KSP2_Engine
from Fuels import Fuels, FuelsKSP2
from Stages.LinearStage import LinearStage, LinearStageKSP2
from Stages.RocketStage import RocketStage
from Stages.AsparagusStage import AsparagusStage
from Stages.SausageStage import SausageStage, LinearDropStage
from utils import pareto, get_allow_engines, get_allow_engines_KSP2

STAGE_TYPES = ('Payload', 'Linear', 'Sausage', 'Asparagus')


def make_stage_classes(allowed_engines=None, game='KSP1'):
    """
    Stage classes bound to a set of allowed engines and a game's data.

    Returns {'Linear': LinearStage subclass, 'LinearDrop': ..., 'Sausage': ..., 'Asparagus': ...}.
    """
    if game == 'KSP2':
        allowed = allowed_engines if allowed_engines is not None else get_allow_engines_KSP2()
        attrs = dict(engines=KSP2_Engine.setupEngines(allowed), tanks=LinearStageKSP2.tanks, fuels=FuelsKSP2)
    else:
        allowed = allowed_engines if allowed_engines is not None else get_allow_engines()
        attrs = dict(engines=Engine.setupEngines(allowed), tanks=RocketStage.tanks, fuels=Fuels)
    return {
        'Linear': type('LinearStageCustom', (LinearStage,), dict(attrs)),
        'LinearDrop': type('LinearDropCustom', (LinearDropStage,), dict(attrs)),
        'Sausage': type('SausageCustom', (SausageStage,), dict(attrs)),
        'Asparagus': type('AsparagusCustom', (AsparagusStage,), dict(attrs)),
    }


@dataclass
class StageSpec:
    """One requested stage.  Payload stages use only `payload`."""
    kind: str
    payload: float = 0.0
    dv: float = 0.0
    cond: str = 'vac'
    twr: float = 1.0
    max_engines: int = 8          # Linear / Sausage: engine count; Asparagus: centre core engines
    max_tanks: int = 5            # Sausage: tank blocks
    max_booster: int = 4          # Asparagus: engines per side booster
    max_pairs: int = 4            # Asparagus: booster pairs

    def describe(self):
        if self.kind == 'Payload':
            return f'Payload {self.payload:g} t'
        kind = 'Single stage' if self.kind == 'Linear' else self.kind
        s = f'{kind}: {self.dv:g} m/s {self.cond}, TWR {self.twr:g}'
        if self.kind == 'Linear':
            s += f', up to {self.max_engines} engines'
        elif self.kind == 'Sausage':
            s += f', up to {self.max_engines} engines, {self.max_tanks} drop tanks'
        else:
            s += (f', up to {self.max_engines} core, {self.max_booster} per booster, '
                  f'{self.max_pairs} booster pairs')
        return s

    def limits(self):
        if self.kind == 'Sausage':
            return dict(max_engines=self.max_engines, max_drops=self.max_tanks)
        if self.kind == 'Asparagus':
            return dict(max_core=self.max_engines, max_booster=self.max_booster, max_pairs=self.max_pairs)
        return {}


@dataclass
class PlannedStage:
    kind: str
    configuration: str
    dv: float
    stage_mass: float
    cost: float
    fuel: float
    engines: int = 0      # engines at ignition
    tanks: int = 1        # tank blocks (sausage)
    pairs: int = 0        # side booster pairs (asparagus)


@dataclass
class RocketDesign:
    stages: list = field(default_factory=list)   # top (payload) first

    @property
    def mass(self):
        return sum(s.stage_mass for s in self.stages)

    @property
    def cost(self):
        return sum(s.cost for s in self.stages)

    @property
    def dv(self):
        return sum(s.dv for s in self.stages)

    def rows(self):
        """Table rows from the bottom stage up: stage, type, configuration, dv, stage mass, mass at ignition, fuel, cost."""
        out, above = [], 0.0
        tops = []
        for s in self.stages:
            above += s.stage_mass
            tops.append(above)
        for i in range(len(self.stages) - 1, -1, -1):
            s = self.stages[i]
            out.append((len(self.stages) - 1 - i if s.kind != 'Payload' else '-', s.kind, s.configuration,
                        round(s.dv), round(s.stage_mass, 3), round(tops[i], 3), round(s.fuel), round(s.cost)))
        return out

    def __str__(self):
        hdr = '| {:>5} | {:<9} | {:<38} | {:>7} | {:>10} | {:>10} | {:>8} | {:>9} |'
        lines = [hdr.format('Stage', 'Type', 'Configuration', 'dv', 'Mass (t)', 'Total (t)', 'Fuel', 'Cost')]
        for r in self.rows():
            lines.append(hdr.format(*[str(x) for x in r]))
        lines.append(f'Total: {self.mass:.3f} t, {self.cost:.0f} funds, {self.dv:.0f} m/s')
        return '\n'.join(lines)


def _prune(designs, max_keep):
    """Keep the pareto front of (cost, mass), thinned to at most max_keep designs."""
    if len(designs) <= 1:
        return designs
    pts = np.array([[d.cost, d.mass] for d in designs])
    front = sorted(pareto(pts, [-1, -1]), key=lambda i: pts[i, 1])
    if len(front) > max_keep:
        keep = np.unique(np.round(np.linspace(0, len(front) - 1, max_keep)).astype(int))
        front = [front[k] for k in keep]
    return [designs[i] for i in front]


def _stage_options(spec, classes, payloads):
    """For each payload, a list of PlannedStage options for this spec."""
    if spec.kind == 'Linear':
        out = []
        for pl in payloads:
            stages = classes['Linear'].optimize_point(pl, spec.dv, spec.max_engines, spec.cond, spec.twr, 'cost')
            out.append([PlannedStage('Linear', f'{s.num_engines} × {s.engine}', spec.dv, s.mass - pl,
                                     float(s.cost), float(s.fuel), engines=int(s.num_engines)) for s in stages])
        return out
    cls = classes[spec.kind]
    cands = cls.candidates(np.array(payloads), spec.dv, spec.cond, spec.twr, **spec.limits())
    out = []
    for per_pl in cands:
        if not per_pl:
            out.append([])
            continue
        pts = np.array([[c[1], c[0]] for c in per_pl])
        front = pareto(pts, [-1, -1])
        out.append([_drop_stage(spec, *per_pl[i]) for i in front])
    return out


def _drop_stage(spec, mass, cost, fuel, cfg):
    pairs = len(cfg.n) - 1 if cfg.family == 'Asparagus' else 0
    tanks = len(cfg.u) if cfg.family == 'Sausage' else 1
    return PlannedStage(spec.kind, cfg.label, spec.dv, mass, cost, fuel, engines=int(cfg.n[0]), tanks=tanks,
                        pairs=pairs)


def plan_rocket(specs, classes=None, max_keep=25, progress=None):
    """
    Optimize a rocket described by specs (top-down, the first one must be a Payload).

    Returns the pareto set of RocketDesign (lightest first); empty if no design is feasible.
    progress, if given, is called with a status string after each stage.
    """
    if not specs or specs[0].kind != 'Payload':
        raise ValueError('The first stage must be a Payload stage')
    classes = classes or make_stage_classes()
    pl = specs[0].payload
    designs = [RocketDesign([PlannedStage('Payload', f'{pl:g} t payload', 0.0, pl, 0.0, 0.0)])]
    for k, spec in enumerate(specs[1:], start=1):
        if spec.kind == 'Payload':
            # Extra payload mounted between stages
            for d in designs:
                d.stages.append(PlannedStage('Payload', f'{spec.payload:g} t payload', 0.0, spec.payload, 0.0, 0.0))
            continue
        options = _stage_options(spec, classes, [d.mass for d in designs])
        designs = [RocketDesign(d.stages + [o]) for d, opts in zip(designs, options) for o in opts]
        designs = _prune(designs, max_keep)
        if progress:
            progress(f'Stage {k}/{len(specs) - 1} ({spec.kind}): {len(designs)} candidate rockets')
        if not designs:
            return []
    return designs

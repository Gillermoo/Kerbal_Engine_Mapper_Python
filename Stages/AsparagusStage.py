from Stages.RocketStage import RocketStage
from Stages import DropStaging
from plotting import plot_config_map, config_size, MAP_KEYS
import numpy as np


class DropStagingStage(RocketStage):
    """
    Common code for single-engine-type staging architectures solved by Stages.DropStaging.
    Subclasses set `family`.  SRBs are excluded (they cannot cross-feed), as is the Twin-Boar
    (its built-in fuel is not modelled, so it would be scored as 42.5 t of dead engine).
    """
    family = None
    excluded_engines = ('Twin-Boar',)
    allowed_fuels = ('LFOX', 'LF', 'Hydrogen')

    def __init__(self, mass, config, cost, dv, fuel):
        super().__init__(mass, config.engine.name, config.liftoff_engines, cost, self.family, dv, fuel)
        self.config = config

    def toString(self, print_header=True):
        if print_header:
            print('| {:^15} | {:^40} | {:^10} | {:^10} | {:^12} |'.format('Mass', 'Configuration', 'Delta-V',
                                                                       'Type', 'Total Fuel'))
        print('| {:^15} | {:^40} | {:^10} | {:^10} | {:^12} |'.format(np.round(self.mass, 3), self.config.label,
                                                                   self.dv, self.type, np.round(self.fuel)))

    @classmethod
    def candidate_engines(cls):
        return [e for e in cls.engines if e.fuel_type in cls.allowed_fuels and e.name not in cls.excluded_engines]

    @classmethod
    def struct_frac(cls, eng):
        return cls.tanks.__getattribute__(eng.fuel_type)['percent_structure']

    @classmethod
    def configs(cls, **limits):
        return DropStaging.build_configs(cls.candidate_engines(), cls.family, **limits)

    @classmethod
    def solve_grid(cls, pl, dv, asl_or_vac, TWR_req, progress=None, **limits):
        """Best (lightest) configuration on a (dv, pl) grid: returns (min_mass, best_idx, configs)."""
        configs = cls.configs(**limits)
        best, idx = DropStaging.solve_family(configs, pl, dv, TWR_req, asl_or_vac, cls.struct_frac, progress)
        return best, idx, configs

    @classmethod
    def stage_cost_and_fuel(cls, cfg, m0, pl):
        """Cost (funds) and fuel units of a stage with liftoff mass m0 carrying payload pl."""
        eng = cfg.engine
        f = cls.struct_frac(eng)
        tank_mass = m0 - pl - cfg.n[0] * eng.mass
        structure = tank_mass * f
        fuel_mass = tank_mass - structure
        fuel_units = fuel_mass / cls.fuels.get_fuel_data(eng.fuel_type, 'Density')
        block_units = fuel_units / cfg.u[0]
        try:
            cpts = cls.tanks.best_cost_per_ton_structure(block_units, eng.fuel_type)
        except NotImplementedError:
            cpts = 0
        cost = cfg.n[0] * eng.cost + structure * cpts + fuel_mass * cls.fuels.get_fuel_data(eng.fuel_type, 'Cost')
        return cost, fuel_units

    @classmethod
    def candidates(cls, pl, dv, asl_or_vac, TWR_req, **limits):
        """
        Every feasible configuration for each payload in pl at one delta-v.

        Returns a list (one per payload) of lists of (stage_mass, cost, fuel_units, config), where
        stage_mass excludes the payload.
        """
        pl = np.atleast_1d(pl).astype(float)
        out = [[] for _ in pl]
        for cfg in cls.configs(**limits):
            m0 = DropStaging.solve_config(cfg, pl, np.array([float(dv)]), TWR_req, asl_or_vac,
                                          cls.struct_frac(cfg.engine))[0]
            for j in np.flatnonzero(np.isfinite(m0)):
                cost, fuel = cls.stage_cost_and_fuel(cfg, m0[j], pl[j])
                out[j].append((m0[j] - pl[j], float(cost), float(fuel), cfg))
        return out

    @classmethod
    def optimize_point(cls, pl, dv, max_eng_quant, asl_or_vac, TWR_req, min_type='mass', **limits):
        """Lightest stage (min_type='mass') or lowest cost stage (min_type='cost') for one point."""
        cands = cls.candidates(pl, dv, asl_or_vac, TWR_req, **limits)[0]
        if not cands:
            return []
        key = 0 if min_type == 'mass' else 1
        mass, cost, fuel, cfg = min(cands, key=lambda c: c[key])
        return [cls(mass, cfg, cost, dv, fuel)]

    @classmethod
    def optimize_plot(cls, pl_span, dv_span, span, max_eng_quant, asl_or_vac, TWR_req, plot=True,
                      min_type='mass', filename=None, **limits):
        pl = np.logspace(np.log10(pl_span[0]), np.log10(pl_span[1]), span)
        dv = np.linspace(dv_span[0], dv_span[1], span)
        best, idx, configs = cls.solve_grid(pl, dv, asl_or_vac, TWR_req, **limits)
        if plot:
            filename = filename or f'{cls.family}_{asl_or_vac}_TWR{TWR_req}.png'
            plot_config_map(idx, [c.chart_label or c.label for c in configs], [c.engine.name for c in configs], pl, dv,
                            f'{cls.family} staging: lightest rocket, {asl_or_vac} @ TWR {TWR_req}', filename,
                            sizes=[config_size(c) for c in configs], key=MAP_KEYS[cls.family])
        return best, idx, configs


class AsparagusStage(DropStagingStage):
    """Centre core + s pairs of side boosters with ideal cross-feed; boosters drop with their engines."""
    family = 'Asparagus'

    def __init__(self, mass, config, cost, dv, fuel):
        super().__init__(mass, config, cost, dv, fuel)
        self.num_engines_array = config.n

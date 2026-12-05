from Stages.RocketStage import RocketStage
from Stages import DropStaging
from Stages.staging_plots import plot_config_map
import numpy as np


class DropStagingStage(RocketStage):
    """
    Common code for single-engine-type staging architectures solved by Stages.DropStaging.
    Subclasses set `family`.  SRBs are excluded (they cannot cross-feed), as is the Twin-Boar
    (its built-in fuel is not modelled, so it would be scored as 42.5 t of dead engine).
    """
    family = None
    excluded_engines = ('Twin-Boar',)
    allowed_fuels = ('LFOX', 'LF')

    def __init__(self, mass, config, cost, dv, fuel):
        super().__init__(mass, config.engine.name, config.liftoff_engines, cost, self.family, dv, fuel)
        self.config = config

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
    def solve_grid(cls, pl, dv, asl_or_vac, TWR_req, **limits):
        configs = cls.configs(**limits)
        best, idx = DropStaging.solve_family(configs, pl, dv, TWR_req, asl_or_vac, cls.struct_frac)
        return best, idx, configs

    @classmethod
    def optimize_point(cls, pl, dv, max_eng_quant, asl_or_vac, TWR_req, min_type='mass', **limits):
        if min_type != 'mass':
            raise NotImplementedError('Drop staging is only optimized for mass')
        best, idx, configs = cls.solve_grid(np.array([pl]), np.array([dv]), asl_or_vac, TWR_req, **limits)
        if idx[0, 0] < 0:
            return []
        cfg = configs[idx[0, 0]]
        m0 = best[0, 0]
        tank_mass = m0 - pl - cfg.n[0] * cfg.engine.mass
        fuel = tank_mass * (1 - cls.struct_frac(cfg.engine)) / cls.fuels.get_fuel_data(cfg.engine.fuel_type, 'Density')
        return [cls(m0 - pl, cfg, np.nan, dv, fuel)]

    @classmethod
    def optimize_plot(cls, pl_span, dv_span, span, max_eng_quant, asl_or_vac, TWR_req, plot=True,
                      min_type='mass', filename=None, **limits):
        pl = np.logspace(np.log10(pl_span[0]), np.log10(pl_span[1]), span)
        dv = np.linspace(dv_span[0], dv_span[1], span)
        best, idx, configs = cls.solve_grid(pl, dv, asl_or_vac, TWR_req, **limits)
        if plot:
            filename = filename or f'{cls.family}_{asl_or_vac}_TWR{TWR_req}.png'
            plot_config_map(idx, configs, pl, dv, f'{cls.family} staging, {asl_or_vac} @ TWR {TWR_req}', filename)
        return best, idx, configs


class AsparagusStage(DropStagingStage):
    """Centre core + s pairs of side boosters with ideal cross-feed; boosters drop with their engines."""
    family = 'Asparagus'

    def __init__(self, mass, config, cost, dv, fuel):
        super().__init__(mass, config, cost, dv, fuel)
        self.num_engines_array = config.n

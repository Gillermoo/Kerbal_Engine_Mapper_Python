from Stages.RocketStage import RocketStage
import numpy as np
from Fuels import FuelsKSP2
from utils import pareto
from Engine import KSP2_Engine
from utils import get_allow_engines_KSP2
from FuelTank import FuelTankKSP2


class LinearStage(RocketStage):

    def __init__(self, mass, engine, num_engines, cost, dv, fuel):
        super().__init__(mass, engine, num_engines, cost, 'Linear', dv, fuel)

    @classmethod
    def optimize_point(cls, pl, dv, max_eng_quant, asl_or_vac, TWR_req, min_type):
        stages = cls.optimize_plot([pl, pl], [dv, dv], 1, max_eng_quant, asl_or_vac, TWR_req,
                                   plot=False, min_type=min_type)
        return stages

    @classmethod
    def get_best_empty_fraction(cls, eng_type, max_eng_quant, num_engines):
        if eng_type == 'SolidFuel':
            best_empty_fraction = [eng.empty_ratio for eng in cls.engines if eng.fuel_type == eng_type]
            best_empty_fraction = np.tile(best_empty_fraction, max_eng_quant)
            best_empty_fraction = np.reshape(best_empty_fraction, [1, 1, len(num_engines)])
        else:
            best_empty_fraction = cls.tanks.__getattribute__(eng_type)['percent_structure']
        return best_empty_fraction

    @classmethod
    def solve_grid(cls, pl, dv, max_eng_quant, asl_or_vac, TWR_req):
        """
        Solves every engine / engine count on a (dv, pl) grid.

        Returns:
            all_mtot, all_costs, all_mfs: arrays (len(dv), len(pl), n_options) of total mass (including
                payload), cost and fuel units; np.inf where an option is infeasible.
            all_engines, all_quant_engines: engine name and count of each option.
        """
        # Group engines by fuel type (sorted so option indices are stable between runs)
        unique_eng_types = sorted(set([eng.fuel_type for eng in cls.engines]))

        all_engines = []
        all_quant_engines = []
        all_mfs = np.empty([len(dv), len(pl), 0])
        all_mtot = np.empty([len(dv), len(pl), 0])
        all_costs = np.empty([len(dv), len(pl), 0])

        for eng_type in unique_eng_types:
            dv_array, pl_array, isp, T, eng_mass, eng_cost, eng_name, num_engines, built_in_fuel = \
                cls.setup_physics_arrays(dv, pl, eng_type, max_eng_quant, asl_or_vac)

            best_empty_fraction = cls.get_best_empty_fraction(eng_type, max_eng_quant, num_engines)

            # Solve the rocket equation for the total mass of fuel tanks m100
            # dv = ISP * g * ln(m0 / m1)
            # m100 = mass_structure + mass_fuel
            # ms   = mass_structure = m100 * empty_fraction
            # m0   = mass_PL + mass_engines + m100
            # m1   = mass_PL + mass_engines + m100 * empty_fraction
            #
            # exp  = e ^ (dv / (isp * g))
            # m100 = (PL + mass_engine) * (1 - exp) / (empty_fraction * exp - 1)
            exp = np.exp(dv_array / (isp * cls.g))
            with np.errstate(divide='ignore', invalid='ignore'):
                m100 = (pl_array + eng_mass) * (1 - exp) / (best_empty_fraction * exp - 1)

            ms = m100 * best_empty_fraction          # structure
            mf = m100 - ms                           # fuel
            fuel_units = mf / cls.fuels.get_fuel_data(eng_type, 'Density')
            costs = ms * cls.tanks.best_cost_per_ton_structure(fuel_units, eng_type) + eng_cost + \
                mf * cls.fuels.get_fuel_data(eng_type, 'Cost')
            m_tot = m100 + pl_array + eng_mass
            TWR0 = T / (m_tot * cls.g)

            infeasible = (m100 <= 0) | (TWR0 < TWR_req) | ~np.isfinite(m100)
            if eng_type == 'SolidFuel':
                infeasible |= built_in_fuel < fuel_units
            m_tot = np.where(infeasible, np.inf, m_tot)
            costs = np.where(infeasible, np.inf, costs)

            all_engines.extend(eng_name)
            all_quant_engines.extend(num_engines)
            all_mtot = np.concatenate((all_mtot, m_tot), axis=2)
            all_costs = np.concatenate((all_costs, costs), axis=2)
            all_mfs = np.concatenate((all_mfs, fuel_units), axis=2)

        return all_mtot, all_costs, all_mfs, all_engines, all_quant_engines

    @staticmethod
    def best_index(values):
        """Index of the minimum along the option axis, -1 where every option is infeasible."""
        idx = np.argmin(values, axis=2)
        idx[np.all(np.isinf(values), axis=2)] = -1
        return idx

    @classmethod
    def optimize_plot(cls, pl_span, dv_span, span, max_eng_quant, asl_or_vac, TWR_req, plot=True, min_type='mass',
                      filename='Optimal_Rocket_Plot.png'):
        """
        Optimizes a rocket stage for a sweep of payloads (log spaced) and delta-v (linear).

        With plot=True, saves a map of the best engine option for every point to plots/<filename>.
        With span == 1, returns the optimal stage(s) (pareto set of cost and mass for min_type='cost').
        """
        pl = np.logspace(np.log10(pl_span[0]), np.log10(pl_span[1]), span)
        dv = np.linspace(dv_span[0], dv_span[1], span)
        all_mtot, all_costs, all_mfs, all_engines, all_quant_engines = \
            cls.solve_grid(pl, dv, max_eng_quant, asl_or_vac, TWR_req)

        if plot:
            values = all_mtot if min_type == 'mass' else all_costs
            cls.plotDVPLDiagram(cls.best_index(values), all_engines, all_quant_engines, pl, dv, filename,
                                asl_or_vac, TWR_req, min_type)

        elif span == 1:
            if min_type == 'mass':
                idx = [np.argmin(all_mtot)]
                if not np.isfinite(all_mtot[0, 0, idx[0]]):
                    return []
            elif min_type == 'cost':
                feasible = np.flatnonzero(np.isfinite(all_mtot[0, 0, :]))
                if len(feasible) == 0:
                    return []
                pts = np.stack((all_costs[0, 0, feasible], all_mtot[0, 0, feasible]), axis=1)
                idx = feasible[pareto(pts, [-1, -1])]
            else:
                raise NotImplementedError("Optimization is only implemented for mass or cost")
            stages = [None] * len(idx)
            for i in range(len(idx)):
                stages[i] = cls(all_mtot[0, 0, idx[i]], all_engines[idx[i]], all_quant_engines[idx[i]],
                                all_costs[0, 0, idx[i]], dv[0], all_mfs[0, 0, idx[i]])
            return stages
        else:
            raise NotImplementedError("Multi-span pareto optimization is currently not supported")

    @classmethod
    def _forward_data_generator(cls, eng, flight_cond, pl_array, m100_array, n_eng_max):

        num_eng = np.arange(1, n_eng_max + 1)

        if m100_array.ndim < 3:
            m100_array = np.expand_dims(m100_array, 2)
            m100_array = np.tile(m100_array, (1, 1, len(num_eng)))

        pl_array = np.expand_dims(pl_array, 2)
        pl_array = np.tile(pl_array, (1, 1, len(num_eng)))

        num_eng_in = np.arange(1, n_eng_max + 1)
        num_eng_in = np.reshape(num_eng_in, [1, 1, len(num_eng_in)])
        if eng.is_radial:
            num_eng_in[0] = 2
        best_empty_fraction = cls.get_best_empty_fraction(eng.fuel_type, n_eng_max, num_eng_in)
        m1 = pl_array + num_eng_in * eng.mass + m100_array * best_empty_fraction
        m0 = pl_array + num_eng_in * eng.mass + m100_array
        if flight_cond == 'asl':
            isp = eng.isp_asl
            T = eng.thrust_asl
        else:
            isp = eng.isp_vac
            T = eng.thrust_vac
        dv_array = isp * 9.8 * np.log(m0 / m1)

        return dv_array, pl_array, m100_array


class LinearStageKSP2(LinearStage):
    tanks = FuelTankKSP2()
    engines = KSP2_Engine.setupEngines(get_allow_engines_KSP2())
    fuels = FuelsKSP2

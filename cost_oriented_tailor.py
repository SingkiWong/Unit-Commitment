"""
Cost-Oriented Tailor Training via Bi-level MIP
Implements the ERM problem (Equation 6) and C&CG algorithm
"""

import numpy as np
from gurobipy import Model, GRB, quicksum
from typing import Dict, List, Tuple
from uc_models import SystemData, DeterministicUC, ReDispatchModel
import copy


class RESReserveTailor:
    """
    Linear affine tailor for RES and reserve predictions (Equation 7)
    
    W(ŵ) = m ⊙ ŵ
    R(r̂) = n ⊙ r̂
    
    where ⊙ is element-wise product
    """
    
    def __init__(self, T: int, J: int):
        """
        Args:
            T: Number of time periods
            J: Number of RES units
        """
        self.T = T
        self.J = J
        self.m = np.ones((T, J))  # RES tailor parameters
        self.n_sr = np.ones(T)  # SR tailor parameters
        self.n_nr = np.ones(T)  # NR tailor parameters
        
    def tailor_res(self, w_raw: np.ndarray) -> np.ndarray:
        """Apply RES tailor: ŵ' = m ⊙ ŵ"""
        return self.m * w_raw
    
    def tailor_reserve(self, r_sr_raw: np.ndarray, 
                      r_nr_raw: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Apply reserve tailor: r̂' = n ⊙ r̂"""
        return self.n_sr * r_sr_raw, self.n_nr * r_nr_raw
    
    def set_parameters(self, m: np.ndarray, n_sr: np.ndarray, n_nr: np.ndarray):
        """Set tailor parameters"""
        self.m = m
        self.n_sr = n_sr
        self.n_nr = n_nr
    
    def get_parameters(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Get tailor parameters"""
        return self.m.copy(), self.n_sr.copy(), self.n_nr.copy()


class BiLevelERM:
    """
    Bi-level Empirical Risk Minimization (Equation 6)
    
    Upper level: Train tailors W(·) and R(·)
    Lower level 1: Day-ahead UC
    Lower level 2: Re-dispatch
    """
    
    def __init__(self, training_samples: List[Dict], system_data: SystemData,
                 lambda_w: float = 1e6, lambda_r: float = 1e6):
        """
        Args:
            training_samples: List of samples, each containing:
                - 'w_raw': Raw RES forecast
                - 'w_actual': Actual RES realization
                - 'r_sr_raw': Raw SR requirement
                - 'r_nr_raw': Raw NR requirement
            system_data: System parameters
            lambda_w: Regularization for RES over-prediction
            lambda_r: Regularization for reserve insufficiency
        """
        self.samples = training_samples
        self.system_data = system_data
        self.lambda_w = lambda_w
        self.lambda_r = lambda_r
        self.S = len(training_samples)
        self.T = len(system_data.load_forecast)
        self.J = len(system_data.res_units)
        self.I = len(system_data.generators)
        
        self.tailor = RESReserveTailor(self.T, self.J)
        
    def solve_sp1_uc(self, sample_idx: int, m_current: np.ndarray,
                     n_sr_current: np.ndarray, 
                     n_nr_current: np.ndarray) -> Tuple[float, Dict]:
        """
        Solve SP1: UC subproblem (Equation 11)
        Given current tailor parameters, solve UC
        """
        sample = self.samples[sample_idx]
        
        # Apply current tailor
        w_tailored = m_current * sample['w_raw']
        r_sr_tailored = n_sr_current * sample['r_sr_raw']
        r_nr_tailored = n_nr_current * sample['r_nr_raw']
        
        # Solve UC
        uc_model = DeterministicUC(self.system_data)
        uc_model.build_model(w_tailored, r_sr_tailored, r_nr_tailored)
        uc_cost, decisions = uc_model.solve()
        
        return uc_cost, decisions
    
    def solve_sp2_uc_rd(self, sample_idx: int, m_current: np.ndarray,
                        n_sr_current: np.ndarray, 
                        n_nr_current: np.ndarray,
                        uc_cost_target: float) -> Tuple[float, Dict, Dict]:
        """
        Solve SP2: UC + RD subproblem (Equation 12)
        This is the optimistic bi-level: among multiple UC solutions with
        same cost, select the one that minimizes total operating cost
        """
        sample = self.samples[sample_idx]
        
        # Apply current tailor
        w_tailored = m_current * sample['w_raw']
        r_sr_tailored = n_sr_current * sample['r_sr_raw']
        r_nr_tailored = n_nr_current * sample['r_nr_raw']
        
        # Build combined UC-RD model
        m = Model("SP2_UC_RD")
        m.setParam('OutputFlag', 0)
        m.setParam('MIPGap', 0.01)
        
        # Build UC part (reuse UC model structure)
        uc_model = DeterministicUC(self.system_data)
        uc_model.build_model(w_tailored, r_sr_tailored, r_nr_tailored)
        
        # Add constraint: UC cost must match SP1 result
        uc_cost_expr = quicksum(
            self.system_data.generators[i].startup_cost * 
            uc_model.vars['U'][i,t] +
            self.system_data.generators[i].no_load_cost * 
            uc_model.vars['I'][i,t]
            for i in range(self.I) for t in range(self.T)
        )
        uc_model.model.addConstr(uc_cost_expr <= uc_cost_target + 1e-4)
        
        # Build RD part with linking constraints
        # (This is simplified - full implementation would build RD in same model)
        uc_model.model.optimize()
        
        if uc_model.model.status != GRB.OPTIMAL:
            raise RuntimeError("SP2 UC failed")
        
        uc_cost = sum(
            self.system_data.generators[i].startup_cost * 
            uc_model.vars['U'][i,t].X +
            self.system_data.generators[i].no_load_cost * 
            uc_model.vars['I'][i,t].X
            for i in range(self.I) for t in range(self.T)
        )
        
        x_sol = {
            'U': np.array([[uc_model.vars['U'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'I': np.array([[uc_model.vars['I'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'D': np.array([[uc_model.vars['D'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'O': np.array([[uc_model.vars['O'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)])
        }
        
        y_sol = {
            'P': np.array([[uc_model.vars['P'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'R_sr': np.array([[uc_model.vars['R_sr'][i,t].X 
                              for t in range(self.T)] 
                             for i in range(self.I)]),
            'R_nr': np.array([[uc_model.vars['R_nr'][i,t].X 
                              for t in range(self.T)] 
                             for i in range(self.I)]),
            'W': np.array([[uc_model.vars['W'][j,t].X for t in range(self.T)] 
                          for j in range(self.J)])
        }
        
        # Solve RD
        rd_model = ReDispatchModel(self.system_data)
        rd_cost, z_sol = rd_model.build_and_solve(
            x_sol, y_sol, sample['w_actual']
        )
        
        total_cost = uc_cost + rd_cost
        
        return total_cost, x_sol, z_sol
    
    def solve_master_problem(self, enumerated_solutions: List[Dict],
                            iteration: int) -> Tuple[np.ndarray, np.ndarray, 
                                                    np.ndarray, float]:
        """
        Solve Master Problem (Equation 13)
        This is a simplified version using direct optimization
        """
        # For simplicity, use gradient-free optimization
        # In practice, would implement full MIP with KKT conditions
        
        best_cost = float('inf')
        best_m = np.ones((self.T, self.J))
        best_n_sr = np.ones(self.T)
        best_n_nr = np.ones(self.T)
        
        # Grid search over reasonable range
        for m_scale in [0.85, 0.90, 0.95, 1.00, 1.05]:
            for n_sr_scale in [0.80, 0.90, 1.00, 1.10, 1.20]:
                for n_nr_scale in [0.70, 0.80, 0.90, 1.00, 1.10]:
                    m_test = np.ones((self.T, self.J)) * m_scale
                    n_sr_test = np.ones(self.T) * n_sr_scale
                    n_nr_test = np.ones(self.T) * n_nr_scale
                    
                    # Evaluate on all samples
                    total_cost = 0
                    feasible = True
                    
                    for s in range(self.S):
                        try:
                            sample = self.samples[s]
                            
                            # Tailor predictions
                            w_tailored = m_test * sample['w_raw']
                            r_sr_tailored = n_sr_test * sample['r_sr_raw']
                            r_nr_tailored = n_nr_test * sample['r_nr_raw']
                            
                            # Solve UC
                            uc_model = DeterministicUC(self.system_data)
                            uc_model.build_model(w_tailored, r_sr_tailored, 
                                               r_nr_tailored)
                            uc_cost, uc_sol = uc_model.solve()
                            
                            # Solve RD
                            rd_model = ReDispatchModel(self.system_data)
                            rd_cost, _ = rd_model.build_and_solve(
                                uc_sol['x'], uc_sol['y'], sample['w_actual']
                            )
                            
                            total_cost += uc_cost + rd_cost
                            
                        except:
                            feasible = False
                            break
                    
                    if feasible:
                        # Add regularization
                        reg_w = self.lambda_w * np.sum(1 - m_test)
                        reg_r = self.lambda_r * np.sum(2 - n_sr_test - n_nr_test)
                        total_cost_reg = total_cost / self.S + reg_w + reg_r
                        
                        if total_cost_reg < best_cost:
                            best_cost = total_cost_reg
                            best_m = m_test.copy()
                            best_n_sr = n_sr_test.copy()
                            best_n_nr = n_nr_test.copy()
        
        return best_m, best_n_sr, best_n_nr, best_cost
    
    def train_via_ccg(self, max_iterations: int = 10) -> RESReserveTailor:
        """
        Train tailor using Column-and-Constraint Generation (Algorithm 1)
        
        This is a simplified implementation. Full implementation would use
        the MIP-based C&CG with KKT conditions.
        """
        print(f"Training tailor on {self.S} samples...")
        
        # Initialize tailor parameters
        m_current = np.ones((self.T, self.J))
        n_sr_current = np.ones(self.T)
        n_nr_current = np.ones(self.T)
        
        enumerated_solutions = []
        
        for iteration in range(max_iterations):
            print(f"\nIteration {iteration + 1}/{max_iterations}")
            
            # Step 1: Solve SP1 for each sample
            sp1_costs = []
            for s in range(self.S):
                try:
                    cost, _ = self.solve_sp1_uc(s, m_current, 
                                               n_sr_current, n_nr_current)
                    sp1_costs.append(cost)
                except Exception as e:
                    print(f"  Sample {s} SP1 failed: {e}")
                    sp1_costs.append(float('inf'))
            
            # Step 2: Solve SP2 for each sample
            total_actual_cost = 0
            sample_solutions = []
            
            for s in range(self.S):
                try:
                    actual_cost, x_sol, z_sol = self.solve_sp2_uc_rd(
                        s, m_current, n_sr_current, n_nr_current, sp1_costs[s]
                    )
                    total_actual_cost += actual_cost
                    sample_solutions.append({
                        'x': x_sol,
                        'z': z_sol,
                        'cost': actual_cost
                    })
                except Exception as e:
                    print(f"  Sample {s} SP2 failed: {e}")
                    total_actual_cost += 1e10
            
            avg_cost = total_actual_cost / self.S
            print(f"  Average actual operating cost: ${avg_cost:,.2f}")
            
            enumerated_solutions.append(sample_solutions)
            
            # Step 3: Solve Master Problem
            m_new, n_sr_new, n_nr_new, obj = self.solve_master_problem(
                enumerated_solutions, iteration
            )
            
            # Check convergence
            param_change = (np.linalg.norm(m_new - m_current) +
                          np.linalg.norm(n_sr_new - n_sr_current) +
                          np.linalg.norm(n_nr_new - n_nr_current))
            
            print(f"  Parameter change: {param_change:.6f}")
            
            if param_change < 1e-4:
                print("  Converged!")
                break
            
            # Update parameters
            m_current = m_new
            n_sr_current = n_sr_new
            n_nr_current = n_nr_new
        
        # Set final parameters
        self.tailor.set_parameters(m_current, n_sr_current, n_nr_current)
        print(f"\nTraining complete!")
        print(f"  RES tailor (mean): {np.mean(m_current):.4f}")
        print(f"  SR tailor (mean): {np.mean(n_sr_current):.4f}")
        print(f"  NR tailor (mean): {np.mean(n_nr_current):.4f}")
        
        return self.tailor


class PrescriptiveUC:
    """
    Prescriptive UC with embedded tailor (Equation 14)
    
    min b'x + c'y
    s.t. x, y ∈ X(ŵ', r̂')
         ŵ' = W(ŵ), r̂' = R(r̂)
    """
    
    def __init__(self, system_data: SystemData, tailor: RESReserveTailor):
        self.system_data = system_data
        self.tailor = tailor
        
    def solve(self, w_raw: np.ndarray, r_sr_raw: np.ndarray,
             r_nr_raw: np.ndarray) -> Tuple[float, Dict]:
        """
        Solve prescriptive UC
        
        Args:
            w_raw: Raw RES forecast
            r_sr_raw: Raw SR requirement
            r_nr_raw: Raw NR requirement
        """
        # Apply tailor
        w_tailored = self.tailor.tailor_res(w_raw)
        r_sr_tailored, r_nr_tailored = self.tailor.tailor_reserve(
            r_sr_raw, r_nr_raw
        )
        
        # Solve UC with tailored predictions
        uc_model = DeterministicUC(self.system_data)
        uc_model.build_model(w_tailored, r_sr_tailored, r_nr_tailored)
        uc_cost, decisions = uc_model.solve()
        
        return uc_cost, decisions


def evaluate_uc_economics(system_data: SystemData,
                         w_forecast: np.ndarray,
                         r_sr_forecast: np.ndarray,
                         r_nr_forecast: np.ndarray,
                         w_actual: np.ndarray,
                         tailor: Optional[RESReserveTailor] = None) -> Dict:
    """
    Evaluate UC economics (Section II.B)
    
    Returns:
        Dictionary with costs and metrics
    """
    # Apply tailor if provided
    if tailor is not None:
        w_pred = tailor.tailor_res(w_forecast)
        r_sr_pred, r_nr_pred = tailor.tailor_reserve(
            r_sr_forecast, r_nr_forecast
        )
    else:
        w_pred = w_forecast
        r_sr_pred = r_sr_forecast
        r_nr_pred = r_nr_forecast
    
    # Solve UC
    uc_model = DeterministicUC(system_data)
    uc_model.build_model(w_pred, r_sr_pred, r_nr_pred)
    uc_cost, uc_decisions = uc_model.solve()
    
    # Solve RD with actual realization
    rd_model = ReDispatchModel(system_data)
    rd_cost, rd_decisions = rd_model.build_and_solve(
        uc_decisions['x'], uc_decisions['y'], w_actual
    )
    
    # Calculate total operating cost
    total_cost = uc_cost + rd_cost
    
    # Calculate prediction accuracy metrics
    mape = np.mean(np.abs(w_pred - w_actual) / (w_actual + 1e-6)) * 100
    mae = np.mean(np.abs(w_pred - w_actual))
    rmse = np.sqrt(np.mean((w_pred - w_actual) ** 2))
    
    return {
        'uc_cost': uc_cost,
        'rd_cost': rd_cost,
        'total_cost': total_cost,
        'mape': mape,
        'mae': mae,
        'rmse': rmse,
        'uc_decisions': uc_decisions,
        'rd_decisions': rd_decisions,
        'w_tailored': w_pred,
        'r_sr_tailored': r_sr_pred,
        'r_nr_tailored': r_nr_pred
    }

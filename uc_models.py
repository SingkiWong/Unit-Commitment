"""
Unit Commitment and Re-Dispatch Models
Based on: "Towards Improving Unit Commitment Economics: An Add-On Tailor 
for Renewable Energy and Reserve Predictions"
"""

import numpy as np
from gurobipy import Model, GRB, quicksum
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional


@dataclass
class GeneratorData:
    """Generator technical and cost parameters"""
    name: str
    p_min: float  # Minimum generation (MW)
    p_max: float  # Maximum generation (MW)
    ramp_up: float  # Upward ramping (MW/h)
    ramp_down: float  # Downward ramping (MW/h)
    ramp_startup: float  # Startup ramping (MW)
    ramp_shutdown: float  # Shutdown ramping (MW)
    min_up_time: int  # Minimum on time (hours)
    min_down_time: int  # Minimum off time (hours)
    startup_cost: float  # Startup cost ($)
    no_load_cost: float  # No-load cost ($/h)
    gen_cost_segments: List[Tuple[float, float]]  # [(MW, $/MW), ...]
    sr_max: float  # Max spinning reserve (MW)
    nr_max: float  # Max non-spinning reserve (MW)
    is_quick_start: bool = False


@dataclass
class RESData:
    """Renewable energy source data"""
    name: str
    capacity: float  # Maximum capacity (MW)


@dataclass
class SystemData:
    """System-level parameters"""
    generators: List[GeneratorData]
    res_units: List[RESData]
    load_forecast: np.ndarray  # Load forecast (T,)
    res_forecast: np.ndarray  # RES forecast (T, J)
    res_actual: np.ndarray  # RES actual realization (T, J)
    sr_requirement: np.ndarray  # SR requirement (T,)
    nr_requirement: np.ndarray  # NR requirement (T,)
    transmission_capacity: Optional[np.ndarray] = None
    slack_penalty: float = 2000.0  # $/MWh
    

class DeterministicUC:
    """
    Deterministic Unit Commitment Model (Equation 1 in paper)
    
    min b'x + c'y
    s.t. x, y ∈ X(ŵ, r̂)
    """
    
    def __init__(self, system_data: SystemData):
        self.data = system_data
        self.T = len(system_data.load_forecast)
        self.I = len(system_data.generators)
        self.J = len(system_data.res_units)
        self.model = None
        self.vars = {}
        
    def build_model(self, w_pred: np.ndarray, r_sr_pred: np.ndarray, 
                   r_nr_pred: np.ndarray) -> Model:
        """
        Build UC optimization model
        
        Args:
            w_pred: RES power predictions (T, J)
            r_sr_pred: SR requirement predictions (T,)
            r_nr_pred: NR requirement predictions (T,)
        """
        m = Model("UC")
        m.setParam('OutputFlag', 0)
        m.setParam('MIPGap', 0.01)
        
        # Decision variables
        # Binary variables
        U = {}  # Startup status
        I_var = {}  # On-off status
        D = {}  # Shutdown status
        O = {}  # NR commitment
        
        # Continuous variables
        P = {}  # Generation schedule
        P_sg = {}  # Piecewise generation
        R_sr = {}  # Spinning reserve
        R_nr = {}  # Non-spinning reserve
        W = {}  # RES generation
        
        # Create variables
        for i in range(self.I):
            gen = self.data.generators[i]
            for t in range(self.T):
                U[i,t] = m.addVar(vtype=GRB.BINARY, name=f"U_{i}_{t}")
                I_var[i,t] = m.addVar(vtype=GRB.BINARY, name=f"I_{i}_{t}")
                D[i,t] = m.addVar(vtype=GRB.BINARY, name=f"D_{i}_{t}")
                O[i,t] = m.addVar(vtype=GRB.BINARY, name=f"O_{i}_{t}")
                
                P[i,t] = m.addVar(lb=0, ub=gen.p_max, name=f"P_{i}_{t}")
                R_sr[i,t] = m.addVar(lb=0, ub=gen.sr_max, name=f"Rsr_{i}_{t}")
                R_nr[i,t] = m.addVar(lb=0, ub=gen.nr_max, name=f"Rnr_{i}_{t}")
                
                # Piecewise linear segments
                for k, (seg_max, _) in enumerate(gen.gen_cost_segments):
                    P_sg[i,t,k] = m.addVar(lb=0, ub=seg_max, 
                                          name=f"Psg_{i}_{t}_{k}")
        
        for j in range(self.J):
            for t in range(self.T):
                W[j,t] = m.addVar(lb=0, ub=w_pred[t,j], 
                                 name=f"W_{j}_{t}")
        
        m.update()
        
        # Objective function (19.1)
        startup_cost = quicksum(
            self.data.generators[i].startup_cost * U[i,t]
            for i in range(self.I) for t in range(self.T)
        )
        
        no_load_cost = quicksum(
            self.data.generators[i].no_load_cost * I_var[i,t]
            for i in range(self.I) for t in range(self.T)
        )
        
        gen_cost = quicksum(
            self.data.generators[i].gen_cost_segments[k][1] * P_sg[i,t,k]
            for i in range(self.I) for t in range(self.T)
            for k in range(len(self.data.generators[i].gen_cost_segments))
        )
        
        m.setObjective(startup_cost + no_load_cost + gen_cost, GRB.MINIMIZE)
        
        # Constraints
        for i in range(self.I):
            gen = self.data.generators[i]
            
            for t in range(self.T):
                # Generation limits (19.2-19.3)
                m.addConstr(P[i,t] - R_sr[i,t] >= gen.p_min * I_var[i,t])
                m.addConstr(P[i,t] + R_sr[i,t] <= gen.p_max * I_var[i,t])
                
                # Piecewise generation (19.4-19.5)
                m.addConstr(P[i,t] == quicksum(
                    P_sg[i,t,k] for k in range(len(gen.gen_cost_segments))
                ))
                for k in range(len(gen.gen_cost_segments)):
                    m.addConstr(P_sg[i,t,k] <= 
                               gen.gen_cost_segments[k][0] * I_var[i,t])
                
                # Reserve limits (19.6-19.9)
                m.addConstr(R_sr[i,t] <= gen.sr_max * I_var[i,t])
                m.addConstr(R_nr[i,t] >= gen.p_min * O[i,t])
                m.addConstr(R_nr[i,t] <= gen.nr_max * O[i,t])
                
                if not gen.is_quick_start:
                    m.addConstr(O[i,t] == 0)
                
                m.addConstr(O[i,t] + I_var[i,t] <= 1)
                
                # Startup/shutdown logic (19.10)
                if t > 0:
                    m.addConstr(U[i,t] - D[i,t] == I_var[i,t] - I_var[i,t-1])
                
                # Minimum up/down time (19.11-19.12)
                if t >= gen.min_up_time:
                    m.addConstr(quicksum(U[i,tau] for tau in range(
                        t-gen.min_up_time+1, t+1)) <= I_var[i,t])
                
                if t >= gen.min_down_time:
                    m.addConstr(quicksum(D[i,tau] for tau in range(
                        t-gen.min_down_time+1, t+1)) <= 1 - I_var[i,t])
                
                # Ramping limits (19.13-19.14)
                if t > 0:
                    m.addConstr(P[i,t] - P[i,t-1] <= 
                               gen.p_max * (1 - I_var[i,t]) +
                               gen.ramp_up * I_var[i,t-1] +
                               gen.ramp_startup * (I_var[i,t] - I_var[i,t-1]))
                    
                    m.addConstr(P[i,t-1] - P[i,t] <= 
                               gen.p_max * (1 - I_var[i,t-1]) +
                               gen.ramp_down * I_var[i,t] +
                               gen.ramp_shutdown * (I_var[i,t-1] - I_var[i,t]))
        
        # RES limits (19.15)
        for j in range(self.J):
            for t in range(self.T):
                m.addConstr(W[j,t] <= w_pred[t,j])
        
        # System constraints
        for t in range(self.T):
            # Power balance (19.17)
            m.addConstr(quicksum(P[i,t] for i in range(self.I)) +
                       quicksum(W[j,t] for j in range(self.J)) ==
                       self.data.load_forecast[t])
            
            # Reserve requirements (19.19)
            m.addConstr(quicksum(R_sr[i,t] for i in range(self.I)) >= 
                       r_sr_pred[t])
            m.addConstr(quicksum(R_sr[i,t] + R_nr[i,t] 
                                for i in range(self.I)) >= 
                       r_sr_pred[t] + r_nr_pred[t])
        
        self.model = m
        self.vars = {
            'U': U, 'I': I_var, 'D': D, 'O': O,
            'P': P, 'P_sg': P_sg, 'R_sr': R_sr, 'R_nr': R_nr, 'W': W
        }
        
        return m
    
    def solve(self) -> Tuple[float, Dict]:
        """Solve UC model and return cost and decisions"""
        self.model.optimize()
        
        if self.model.status != GRB.OPTIMAL:
            raise RuntimeError(f"UC optimization failed: status {self.model.status}")
        
        # Extract binary decisions
        x_sol = {
            'U': np.array([[self.vars['U'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'I': np.array([[self.vars['I'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'D': np.array([[self.vars['D'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'O': np.array([[self.vars['O'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)])
        }
        
        # Extract continuous decisions
        y_sol = {
            'P': np.array([[self.vars['P'][i,t].X for t in range(self.T)] 
                          for i in range(self.I)]),
            'R_sr': np.array([[self.vars['R_sr'][i,t].X for t in range(self.T)] 
                             for i in range(self.I)]),
            'R_nr': np.array([[self.vars['R_nr'][i,t].X for t in range(self.T)] 
                             for i in range(self.I)]),
            'W': np.array([[self.vars['W'][j,t].X for t in range(self.T)] 
                          for j in range(self.J)])
        }
        
        # Calculate UC cost (startup + no-load)
        uc_cost = sum(
            self.data.generators[i].startup_cost * x_sol['U'][i,t] +
            self.data.generators[i].no_load_cost * x_sol['I'][i,t]
            for i in range(self.I) for t in range(self.T)
        )
        
        return uc_cost, {'x': x_sol, 'y': y_sol}


class ReDispatchModel:
    """
    Re-Dispatch Model (Equation 2 in paper)
    
    min d'z
    s.t. z ∈ Z(x*, y*, w̃)
    """
    
    def __init__(self, system_data: SystemData):
        self.data = system_data
        self.T = len(system_data.load_forecast)
        self.I = len(system_data.generators)
        self.J = len(system_data.res_units)
        
    def build_and_solve(self, x_uc: Dict, y_uc: Dict, 
                       w_actual: np.ndarray) -> Tuple[float, Dict]:
        """
        Build and solve RD model given UC decisions
        
        Args:
            x_uc: Binary UC decisions
            y_uc: Continuous UC decisions
            w_actual: Actual RES realization (T, J)
        """
        m = Model("RD")
        m.setParam('OutputFlag', 0)
        m.setParam('MIPGap', 0.01)
        
        # Decision variables for RD
        U_qs = {}  # Quick-start startup
        I_rd = {}  # RD commitment status
        I_qs = {}  # Quick-start commitment
        D_qs = {}  # Quick-start shutdown
        P_rd = {}  # RD generation
        P_rd_sg = {}  # RD piecewise generation
        W_rd = {}  # RD RES generation
        S_gs = {}  # Generation slack (load shedding)
        S_ls = {}  # Load slack (over-generation)
        
        # Create variables
        for i in range(self.I):
            gen = self.data.generators[i]
            for t in range(self.T):
                I_rd[i,t] = m.addVar(vtype=GRB.BINARY, name=f"I_rd_{i}_{t}")
                P_rd[i,t] = m.addVar(lb=0, ub=gen.p_max, name=f"P_rd_{i}_{t}")
                
                if gen.is_quick_start:
                    U_qs[i,t] = m.addVar(vtype=GRB.BINARY, name=f"U_qs_{i}_{t}")
                    I_qs[i,t] = m.addVar(vtype=GRB.BINARY, name=f"I_qs_{i}_{t}")
                    D_qs[i,t] = m.addVar(vtype=GRB.BINARY, name=f"D_qs_{i}_{t}")
                
                for k, (seg_max, _) in enumerate(gen.gen_cost_segments):
                    P_rd_sg[i,t,k] = m.addVar(lb=0, ub=seg_max,
                                              name=f"P_rd_sg_{i}_{t}_{k}")
        
        for j in range(self.J):
            for t in range(self.T):
                W_rd[j,t] = m.addVar(lb=0, ub=w_actual[t,j],
                                    name=f"W_rd_{j}_{t}")
        
        for t in range(self.T):
            S_gs[t] = m.addVar(lb=0, name=f"S_gs_{t}")
            S_ls[t] = m.addVar(lb=0, name=f"S_ls_{t}")
        
        m.update()
        
        # Objective (20.1)
        qs_startup_cost = quicksum(
            self.data.generators[i].startup_cost * U_qs[i,t]
            for i in range(self.I) if self.data.generators[i].is_quick_start
            for t in range(self.T)
        )
        
        qs_no_load_cost = quicksum(
            self.data.generators[i].no_load_cost * I_qs[i,t]
            for i in range(self.I) if self.data.generators[i].is_quick_start
            for t in range(self.T)
        )
        
        gen_cost = quicksum(
            self.data.generators[i].gen_cost_segments[k][1] * P_rd_sg[i,t,k]
            for i in range(self.I) for t in range(self.T)
            for k in range(len(self.data.generators[i].gen_cost_segments))
        )
        
        slack_cost = quicksum(
            self.data.slack_penalty * (S_gs[t] + S_ls[t])
            for t in range(self.T)
        )
        
        m.setObjective(qs_startup_cost + qs_no_load_cost + gen_cost + slack_cost,
                      GRB.MINIMIZE)
        
        # Constraints
        for i in range(self.I):
            gen = self.data.generators[i]
            
            for t in range(self.T):
                # RD commitment (20.2-20.4)
                if gen.is_quick_start:
                    m.addConstr(I_rd[i,t] == x_uc['I'][i,t] + I_qs[i,t])
                    m.addConstr(I_qs[i,t] <= x_uc['O'][i,t])
                    if t > 0:
                        m.addConstr(U_qs[i,t] - D_qs[i,t] == 
                                   I_qs[i,t] - I_qs[i,t-1])
                else:
                    m.addConstr(I_rd[i,t] == x_uc['I'][i,t])
                
                # Generation constraints (20.5-20.8)
                m.addConstr(P_rd[i,t] == quicksum(
                    P_rd_sg[i,t,k] for k in range(len(gen.gen_cost_segments))
                ))
                
                for k in range(len(gen.gen_cost_segments)):
                    m.addConstr(P_rd_sg[i,t,k] <= 
                               gen.gen_cost_segments[k][0] * I_rd[i,t])
                
                m.addConstr(P_rd[i,t] >= gen.p_min * I_rd[i,t])
                
                if gen.is_quick_start:
                    m.addConstr(P_rd[i,t] <= gen.p_max * x_uc['I'][i,t] +
                               y_uc['R_nr'][i,t] * I_qs[i,t])
                else:
                    m.addConstr(P_rd[i,t] <= gen.p_max * I_rd[i,t])
                
                # Dispatch adjustment limits (20.9-20.10)
                m.addConstr(P_rd[i,t] - y_uc['P'][i,t] >= 
                           -y_uc['R_sr'][i,t] * x_uc['I'][i,t])
                
                if gen.is_quick_start:
                    m.addConstr(P_rd[i,t] - y_uc['P'][i,t] <= 
                               y_uc['R_sr'][i,t] * x_uc['I'][i,t] +
                               gen.p_max * I_qs[i,t])
                else:
                    m.addConstr(P_rd[i,t] - y_uc['P'][i,t] <= 
                               y_uc['R_sr'][i,t] * x_uc['I'][i,t])
                
                # Ramping limits (20.11-20.12)
                if t > 0:
                    m.addConstr(P_rd[i,t] - P_rd[i,t-1] <= 
                               gen.p_max * (1 - I_rd[i,t]) +
                               gen.ramp_up * I_rd[i,t-1] +
                               gen.ramp_startup * (I_rd[i,t] - I_rd[i,t-1]))
                    
                    m.addConstr(P_rd[i,t-1] - P_rd[i,t] <= 
                               gen.p_max * (1 - I_rd[i,t-1]) +
                               gen.ramp_down * I_rd[i,t] +
                               gen.ramp_shutdown * (I_rd[i,t-1] - I_rd[i,t]))
        
        # RES constraints (20.13)
        for j in range(self.J):
            for t in range(self.T):
                m.addConstr(W_rd[j,t] <= w_actual[t,j])
        
        # System power balance with slack (20.15)
        for t in range(self.T):
            m.addConstr(quicksum(P_rd[i,t] for i in range(self.I)) +
                       quicksum(W_rd[j,t] for j in range(self.J)) -
                       S_gs[t] == self.data.load_forecast[t] - S_ls[t])
        
        # Solve
        m.optimize()
        
        if m.status != GRB.OPTIMAL:
            raise RuntimeError(f"RD optimization failed: status {m.status}")
        
        # Calculate balancing cost
        balancing_cost = m.objVal
        
        # Extract solutions
        z_sol = {
            'P_rd': np.array([[P_rd[i,t].X for t in range(self.T)] 
                             for i in range(self.I)]),
            'W_rd': np.array([[W_rd[j,t].X for t in range(self.T)] 
                             for j in range(self.J)]),
            'S_gs': np.array([S_gs[t].X for t in range(self.T)]),
            'S_ls': np.array([S_ls[t].X for t in range(self.T)])
        }
        
        return balancing_cost, z_sol


def calculate_actual_operating_cost(uc_cost: float, rd_cost: float) -> float:
    """Calculate total actual operating cost (Equation 3)"""
    return uc_cost + rd_cost

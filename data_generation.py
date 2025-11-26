"""
Data Generation and Test System Setup
Creates IEEE 14-bus equivalent system with generators and RES units
"""

import numpy as np
from typing import List, Tuple
from uc_models import GeneratorData, RESData, SystemData


def create_ieee14_system(T: int = 24, alpha: float = 0.5) -> SystemData:
    """
    Create IEEE 14-bus equivalent system
    
    Args:
        T: Number of time periods (hours)
        alpha: Reserve requirement as fraction of load (default 50%)
    
    Returns:
        SystemData object
    """
    
    # Generator data (5 thermal units)
    generators = [
        # Large coal unit
        GeneratorData(
            name="Gen1_Coal",
            p_min=100.0,
            p_max=500.0,
            ramp_up=120.0,
            ramp_down=120.0,
            ramp_startup=150.0,
            ramp_shutdown=150.0,
            min_up_time=4,
            min_down_time=4,
            startup_cost=5000.0,
            no_load_cost=1000.0,
            gen_cost_segments=[
                (100.0, 25.0),   # First 100 MW at $25/MW
                (200.0, 30.0),   # Next 200 MW at $30/MW
                (200.0, 40.0),   # Next 200 MW at $40/MW
            ],
            sr_max=100.0,
            nr_max=0.0,
            is_quick_start=False
        ),
        
        # Medium gas unit
        GeneratorData(
            name="Gen2_Gas",
            p_min=50.0,
            p_max=300.0,
            ramp_up=100.0,
            ramp_down=100.0,
            ramp_startup=120.0,
            ramp_shutdown=120.0,
            min_up_time=3,
            min_down_time=3,
            startup_cost=3000.0,
            no_load_cost=600.0,
            gen_cost_segments=[
                (50.0, 35.0),
                (150.0, 45.0),
                (100.0, 55.0),
            ],
            sr_max=80.0,
            nr_max=0.0,
            is_quick_start=False
        ),
        
        # Medium gas unit 2
        GeneratorData(
            name="Gen3_Gas",
            p_min=40.0,
            p_max=250.0,
            ramp_up=90.0,
            ramp_down=90.0,
            ramp_startup=100.0,
            ramp_shutdown=100.0,
            min_up_time=3,
            min_down_time=3,
            startup_cost=2800.0,
            no_load_cost=550.0,
            gen_cost_segments=[
                (40.0, 36.0),
                (130.0, 46.0),
                (80.0, 58.0),
            ],
            sr_max=70.0,
            nr_max=0.0,
            is_quick_start=False
        ),
        
        # Quick-start peaker 1
        GeneratorData(
            name="Gen4_Peaker",
            p_min=20.0,
            p_max=150.0,
            ramp_up=150.0,
            ramp_down=150.0,
            ramp_startup=150.0,
            ramp_shutdown=150.0,
            min_up_time=1,
            min_down_time=1,
            startup_cost=500.0,
            no_load_cost=200.0,
            gen_cost_segments=[
                (20.0, 60.0),
                (80.0, 80.0),
                (50.0, 100.0),
            ],
            sr_max=50.0,
            nr_max=100.0,
            is_quick_start=True
        ),
        
        # Quick-start peaker 2
        GeneratorData(
            name="Gen5_Peaker",
            p_min=15.0,
            p_max=100.0,
            ramp_up=100.0,
            ramp_down=100.0,
            ramp_startup=100.0,
            ramp_shutdown=100.0,
            min_up_time=1,
            min_down_time=1,
            startup_cost=400.0,
            no_load_cost=150.0,
            gen_cost_segments=[
                (15.0, 65.0),
                (50.0, 85.0),
                (35.0, 110.0),
            ],
            sr_max=40.0,
            nr_max=80.0,
            is_quick_start=True
        ),
    ]
    
    # RES units (5 wind farms)
    res_units = [
        RESData(name=f"Wind{i+1}", capacity=80.0)
        for i in range(5)
    ]
    
    # Total capacity: 1700 MW thermal + 400 MW wind
    
    # Generate load profile (typical daily pattern)
    base_load = 800.0  # MW
    load_pattern = np.array([
        0.70, 0.65, 0.60, 0.58, 0.57, 0.60,  # 0-5: Night valley
        0.70, 0.85, 0.95, 1.00, 1.00, 0.98,  # 6-11: Morning ramp
        0.95, 0.93, 0.95, 0.98, 1.00, 0.98,  # 12-17: Afternoon peak
        0.95, 0.90, 0.85, 0.80, 0.75, 0.72,  # 18-23: Evening decline
    ])
    
    if T != 24:
        # Interpolate for different T
        from scipy.interpolate import interp1d
        f = interp1d(np.linspace(0, 1, 24), load_pattern, kind='cubic')
        load_pattern = f(np.linspace(0, 1, T))
    
    load_forecast = base_load * load_pattern
    
    # Reserve requirements (based on CAISO practice)
    sr_requirement = alpha * load_forecast
    nr_requirement = alpha * load_forecast
    
    # Create dummy RES forecast and actual (will be replaced with real data)
    res_forecast = np.random.uniform(0.3, 0.8, (T, 5)) * 80.0
    res_actual = res_forecast.copy()
    
    return SystemData(
        generators=generators,
        res_units=res_units,
        load_forecast=load_forecast,
        res_forecast=res_forecast,
        res_actual=res_actual,
        sr_requirement=sr_requirement,
        nr_requirement=nr_requirement,
        slack_penalty=2000.0
    )


def generate_synthetic_res_data(T: int, J: int, 
                               num_samples: int,
                               capacity: float = 80.0,
                               noise_level: float = 0.15) -> List[Dict]:
    """
    Generate synthetic RES forecast and realization data
    
    Args:
        T: Number of time periods
        J: Number of RES units
        num_samples: Number of training samples
        capacity: RES capacity per unit (MW)
        noise_level: Forecast error level (0-1)
    
    Returns:
        List of samples with raw forecasts and actual realizations
    """
    samples = []
    
    for s in range(num_samples):
        # Generate base wind profile (following typical wind pattern)
        hour_angle = np.linspace(0, 2*np.pi, T)
        
        # Create diverse patterns for different samples
        phase_shift = np.random.uniform(0, 2*np.pi)
        amplitude = np.random.uniform(0.4, 0.7)
        
        # Wind tends to be stronger at night, weaker during day
        base_pattern = amplitude * (0.6 + 0.4 * np.sin(hour_angle + phase_shift))
        
        # Add randomness
        random_walk = np.cumsum(np.random.normal(0, 0.05, T))
        random_walk = random_walk - random_walk.mean()
        
        wind_profile = np.clip(base_pattern + random_walk, 0.2, 0.9)
        
        # Generate actual realization for each unit
        w_actual = np.zeros((T, J))
        for j in range(J):
            unit_variation = np.random.normal(1.0, 0.1)
            w_actual[:, j] = wind_profile * capacity * unit_variation
            w_actual[:, j] = np.clip(w_actual[:, j], 0, capacity)
        
        # Generate forecast with error
        forecast_error = np.random.normal(0, noise_level, (T, J))
        w_raw = w_actual * (1 + forecast_error)
        w_raw = np.clip(w_raw, 0, capacity)
        
        samples.append({
            'w_raw': w_raw,
            'w_actual': w_actual,
            'r_sr_raw': None,  # Will be set by system
            'r_nr_raw': None   # Will be set by system
        })
    
    return samples


def prepare_training_samples(system_data: SystemData, 
                             num_samples: int = 7) -> List[Dict]:
    """
    Prepare training samples with RES and reserve data
    
    Args:
        system_data: System configuration
        num_samples: Number of training samples
    
    Returns:
        List of training samples
    """
    T = len(system_data.load_forecast)
    J = len(system_data.res_units)
    
    # Generate RES data
    samples = generate_synthetic_res_data(T, J, num_samples)
    
    # Add reserve requirements
    for sample in samples:
        sample['r_sr_raw'] = system_data.sr_requirement.copy()
        sample['r_nr_raw'] = system_data.nr_requirement.copy()
    
    return samples


def create_test_weeks() -> List[Dict]:
    """
    Create test weeks data structure (similar to Table II in paper)
    
    Returns:
        List of test week configurations
    """
    return [
        {
            'name': 'Quarter 1 - Peak RES Week',
            'dates': 'Feb 04, 2020',
            'alpha': 0.50,
            'description': 'Winter high wind week'
        },
        {
            'name': 'Quarter 2 - Peak RES Week',
            'dates': 'Jun 28, 2020',
            'alpha': 0.50,
            'description': 'Spring high wind week'
        },
        {
            'name': 'Quarter 3 - Peak RES Week',
            'dates': 'Aug 20, 2020',
            'alpha': 0.50,
            'description': 'Summer high wind week'
        },
        {
            'name': 'Quarter 4 - Peak RES Week',
            'dates': 'Dec 17, 2020',
            'alpha': 0.50,
            'description': 'Fall high wind week'
        },
    ]


def calculate_metrics(results_tpo: Dict, results_cpo: Dict, 
                     results_ppo: Dict) -> Dict:
    """
    Calculate performance metrics
    
    Args:
        results_tpo: Traditional predict-then-optimize results
        results_cpo: Cost-oriented predict-then-optimize results
        results_ppo: Perfect prediction results
    
    Returns:
        Dictionary of metrics
    """
    # Economics Improvement (Equation 15)
    ei = (results_tpo['total_cost'] - results_cpo['total_cost']) / \
         results_tpo['total_cost'] * 100
    
    # Value of Tailoring (Equation 16)
    vot = (results_tpo['total_cost'] - results_cpo['total_cost']) / \
          (results_tpo['total_cost'] - results_ppo['total_cost'])
    
    return {
        'economics_improvement': ei,
        'value_of_tailoring': vot,
        'cost_reduction': results_tpo['total_cost'] - results_cpo['total_cost'],
        'tpo_cost': results_tpo['total_cost'],
        'cpo_cost': results_cpo['total_cost'],
        'ppo_cost': results_ppo['total_cost'],
    }

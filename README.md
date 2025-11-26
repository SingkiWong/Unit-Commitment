# Unit Commitment Economics Improvement via Cost-Oriented Tailor

Complete Python implementation of the paper:
**"Towards Improving Unit Commitment Economics: An Add-On Tailor for Renewable Energy and Reserve Predictions"**
by Xianbang Chen, Yikui Liu, and Lei Wu (IEEE Trans. on Sustainable Energy, 2024)

## Overview

This implementation provides a bi-level mixed-integer programming framework for training cost-oriented "tailors" that customize raw renewable energy and reserve predictions to improve unit commitment economics.

### Key Features

- **Deterministic Unit Commitment (UC)** model with detailed generator constraints
- **Re-Dispatch (RD)** model for balancing operations
- **Cost-Oriented Tailor** using linear affine transformations
- **Bi-level ERM Training** via Column-and-Constraint Generation
- **Comprehensive Case Studies** reproducing paper results

## Project Structure

```
.
├── uc_models.py                 # Core UC and RD optimization models
├── cost_oriented_tailor.py      # Tailor training and bi-level ERM
├── data_generation.py           # Test system and data generation
├── main.py                      # Main execution script
├── test_quick.py               # Quick functionality test
├── requirements.txt            # Python dependencies
└── README.md                   # This file
```

## Mathematical Framework

### 1. Unit Commitment Model (Equation 1)

```
min b'x + c'y
s.t. x, y ∈ X(ŵ, r̂)
```

Where:
- **x**: Binary decisions (startup, commitment, shutdown, NR commitment)
- **y**: Continuous decisions (generation, reserves, RES dispatch)
- **ŵ**: RES power predictions
- **r̂**: Reserve requirement predictions

### 2. Re-Dispatch Model (Equation 2)

```
min d'z
s.t. z ∈ Z(x*, y*, w̃)
```

Where:
- **z**: RD decisions (generation adjustments, quick-start commitments, slack)
- **x*, y***: UC decisions from day-ahead
- **w̃**: Actual RES realization

### 3. Actual Operating Cost (Equation 3)

```
c_act = b'x* + d'z*
```

This represents the UC economics: startup/no-load costs from UC plus balancing costs from RD.

### 4. Cost-Oriented Tailor (Equation 7)

```
W(ŵ) = m ⊙ ŵ    (element-wise product)
R(r̂) = n ⊙ r̂
```

Linear affine tailors that scale raw predictions to cost-oriented predictions.

### 5. Bi-level ERM Problem (Equation 6)

**Upper Level** (Train tailors):
```
min (1/S) Σ_s [b'x_s + d'z_s]
s.t. W(·) ∈ P_w, R(·) ∈ P_r
     ŵ'_s = W(ŵ_s), r̂'_s = R(r̂_s)
```

**Lower Level 1** (UC):
```
x_s, y_s ∈ arg min [b'x + c'y]
           s.t. x, y ∈ X(ŵ'_s, r̂'_s)
```

**Lower Level 2** (RD):
```
z_s ∈ arg min [d'z]
      s.t. z ∈ Z(x_s, y_s, w̃_s)
```

## Installation

### Prerequisites

1. **Python 3.8+**
2. **Gurobi Optimizer** (with valid license)
   - Academic licenses available at: https://www.gurobi.com/academia/
   - Free trial licenses: https://www.gurobi.com/downloads/

### Install Dependencies

```bash
pip install -r requirements.txt
```

Required packages:
- `gurobipy >= 10.0.0` - Optimization solver
- `numpy >= 1.21.0` - Numerical computations
- `matplotlib >= 3.5.0` - Visualization
- `scipy >= 1.7.0` - Scientific computing
- `tabulate >= 0.9.0` - Table formatting

## Usage

### Quick Test

Test the implementation without full optimization:

```bash
python test_quick.py
```

This verifies:
- Module imports
- System creation
- Model construction
- Tailor functionality
- Data generation

### Full Case Study

Run the complete case study (Section IV.B in paper):

```bash
python main.py
```

This executes:
1. **TPO Baseline**: Traditional predict-then-optimize
2. **CPO Method**: Cost-oriented prediction with trained tailor
3. **PPO Benchmark**: Perfect prediction (lower bound)
4. **Sensitivity Analysis**: Impact of training samples (NT)

Expected outputs:
- Console results with cost comparisons
- `/mnt/user-data/outputs/cpo_results.png` - Visualization
- `/mnt/user-data/outputs/sensitivity_nt.png` - Sensitivity plot

### Custom System Configuration

```python
from data_generation import create_ieee14_system
from cost_oriented_tailor import BiLevelERM, evaluate_uc_economics

# Create custom system
system = create_ieee14_system(T=24, alpha=0.5)

# Prepare training samples
from data_generation import prepare_training_samples
samples = prepare_training_samples(system, num_samples=7)

# Train tailor
erm = BiLevelERM(samples, system, lambda_w=1e6, lambda_r=1e6)
tailor = erm.train_via_ccg(max_iterations=10)

# Evaluate on test data
results = evaluate_uc_economics(
    system, w_forecast, r_sr_forecast, r_nr_forecast,
    w_actual, tailor=tailor
)

print(f"Total Cost: ${results['total_cost']:,.2f}")
```

## Implementation Details

### Generator Constraints

The UC model includes:
- **Generation limits** (19.2-19.3): Min/max power with reserves
- **Piecewise linear costs** (19.4-19.5): Multi-segment generation curves
- **Reserve capacity** (19.6-19.9): SR and NR limits
- **Startup/shutdown logic** (19.10): Binary variable relationships
- **Minimum up/down time** (19.11-19.12): Technical constraints
- **Ramping limits** (19.13-19.14): Rate-of-change constraints

### System Constraints

- **Power balance** (19.17): Generation = Load
- **Transmission limits** (19.18): DC power flow
- **Reserve requirements** (19.19): SR ≥ requirement, SR+NR ≥ total

### Re-Dispatch Model

The RD model handles:
- **Quick-start units**: Can be committed in RD for additional NR
- **Generation adjustments**: Within SR/NR envelopes from UC
- **Slack variables**: Penalties for load shedding / over-generation
- **Transmission constraints**: Same as UC

### Training Algorithm (C&CG)

The Column-and-Constraint Generation algorithm:

1. **Initialize** tailor parameters (m=1, n=1)
2. **For each iteration**:
   - **SP1**: Solve UC with current tailor → Get UC cost
   - **SP2**: Solve UC+RD optimistically → Get total cost
   - **MP**: Update tailor parameters to minimize total cost
3. **Converge** when parameter change < threshold

## Test System Specifications

### IEEE 14-Bus Equivalent

**Generators** (5 units):
- Gen1: 500 MW Coal (min 100 MW)
- Gen2: 300 MW Gas (min 50 MW)
- Gen3: 250 MW Gas (min 40 MW)
- Gen4: 150 MW Peaker (min 20 MW) - Quick-start
- Gen5: 100 MW Peaker (min 15 MW) - Quick-start

**Total Capacity**: 1,700 MW thermal + 400 MW RES

**Load Profile**: 
- Base: 800 MW
- Pattern: Typical daily cycle (valley: 0.57×base, peak: 1.00×base)

**Reserve Requirements**:
- SR = 50% × Load
- NR = 50% × Load

## Results Interpretation

### Key Metrics

1. **Economics Improvement (EI)**:
   ```
   EI = (Cost_TPO - Cost_CPO) / Cost_TPO × 100%
   ```
   Percentage cost reduction achieved by CPO

2. **Value of Tailoring (VoT)**:
   ```
   VoT = (Cost_TPO - Cost_CPO) / (Cost_TPO - Cost_PPO)
   ```
   Fraction of achievable improvement captured (0 to 1)

3. **Cost Breakdown**:
   - UC Cost: Startup + No-load costs
   - RD Cost: Quick-start + Generation + Slack penalties
   - Total Cost: UC + RD

### Expected Observations

From the paper (Section IV.B):

- **CPO-WR-7** achieves ~2.5% average cost reduction vs TPO
- **Training samples**: More samples (NT=7) generally better than fewer (NT=1-2)
- **Reserve tailoring**: CPO schedules more SR, less NR than TPO's 50-50 split
- **RES predictions**: CPO tends to slightly under-predict (conservative)

## Computational Performance

### Complexity

- **UC Model**: MIP with ~1,000 variables, ~5,000 constraints
- **RD Model**: MIP with ~1,200 variables, ~6,000 constraints
- **Training**: 5-10 iterations for NT=7 samples

### Typical Running Times

(On 3.5 GHz PC, as reported in paper)

- TPO (single day): ~5-10 seconds
- CPO training (NT=7): ~70-200 seconds
- CPO solving (with trained tailor): ~5-10 seconds

## Limitations and Extensions

### Current Limitations

1. **Simplified Training**: Uses grid search instead of full MIP-based master problem
2. **Linear Tailor**: Only affine transformations (could extend to nonlinear)
3. **Single Week**: Tailors trained for one week ahead
4. **DC Power Flow**: Simplified network model

### Possible Extensions

1. **Full C&CG with KKT**: Implement exact MIP reformulation of master problem
2. **Nonlinear Tailors**: Polynomial or neural network transformations
3. **Rolling Training**: Update tailors more frequently (daily)
4. **AC Power Flow**: More accurate network constraints
5. **Stochastic Integration**: Combine with scenario-based methods
6. **Multi-Area Systems**: Coordinate across multiple regions

## Citation

If you use this code, please cite:

```bibtex
@article{chen2024uc_tailor,
  title={Towards Improving Unit Commitment Economics: An Add-On Tailor for Renewable Energy and Reserve Predictions},
  author={Chen, Xianbang and Liu, Yikui and Wu, Lei},
  journal={IEEE Transactions on Sustainable Energy},
  volume={15},
  number={4},
  pages={2547--2566},
  year={2024},
  publisher={IEEE}
}
```

## License

This implementation is for academic and research purposes. Please refer to the original paper for detailed methodology.

## Contact

For questions about the implementation:
- Open an issue on GitHub
- Refer to the original paper: https://doi.org/10.1109/TSTE.2024.3426337

## Acknowledgments

Based on the work by:
- Xianbang Chen (Stevens Institute of Technology)
- Yikui Liu (Sichuan University)
- Lei Wu (Stevens Institute of Technology)

Published in IEEE Transactions on Sustainable Energy, 2024.

---

**Note**: This implementation requires a Gurobi license. Academic licenses are free and can be obtained from Gurobi's website.

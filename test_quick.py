"""
Quick Test Script - Simplified Version
Tests the core functionality without full optimization
"""

import numpy as np
import sys

print("="*70)
print("QUICK TEST: Unit Commitment with Cost-Oriented Tailor")
print("="*70)

# Test imports
print("\n1. Testing imports...")
try:
    from uc_models import GeneratorData, RESData, SystemData
    from data_generation import create_ieee14_system
    print("   ✓ Core modules imported successfully")
except Exception as e:
    print(f"   ❌ Import error: {e}")
    sys.exit(1)

# Test system creation
print("\n2. Creating IEEE 14-bus test system...")
try:
    system = create_ieee14_system(T=24, alpha=0.5)
    print(f"   ✓ System created with {len(system.generators)} generators")
    print(f"   ✓ Total capacity: {sum(g.p_max for g in system.generators):.0f} MW")
    print(f"   ✓ RES capacity: {len(system.res_units) * 80} MW")
    print(f"   ✓ Load range: {system.load_forecast.min():.0f} - {system.load_forecast.max():.0f} MW")
except Exception as e:
    print(f"   ❌ System creation error: {e}")
    sys.exit(1)

# Test UC model build
print("\n3. Testing UC model construction...")
try:
    from uc_models import DeterministicUC
    
    w_pred = np.random.uniform(20, 60, (24, 5))
    r_sr = system.sr_requirement
    r_nr = system.nr_requirement
    
    uc = DeterministicUC(system)
    model = uc.build_model(w_pred, r_sr, r_nr)
    
    print(f"   ✓ UC model built with {model.NumVars} variables")
    print(f"   ✓ Model has {model.NumConstrs} constraints")
    print(f"   ✓ Binary variables: {model.NumBinVars}")
except Exception as e:
    print(f"   ❌ UC model error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Test tailor
print("\n4. Testing RES-Reserve Tailor...")
try:
    from cost_oriented_tailor import RESReserveTailor
    
    tailor = RESReserveTailor(T=24, J=5)
    
    w_raw = np.random.uniform(30, 70, (24, 5))
    r_sr_raw = np.ones(24) * 200
    r_nr_raw = np.ones(24) * 200
    
    # Set example parameters
    tailor.m = np.ones((24, 5)) * 0.95  # Slightly reduce RES predictions
    tailor.n_sr = np.ones(24) * 1.10  # Increase SR
    tailor.n_nr = np.ones(24) * 0.90  # Decrease NR
    
    w_tailored = tailor.tailor_res(w_raw)
    r_sr_tailored, r_nr_tailored = tailor.tailor_reserve(r_sr_raw, r_nr_raw)
    
    print(f"   ✓ RES tailoring: {w_raw.mean():.1f} MW → {w_tailored.mean():.1f} MW")
    print(f"   ✓ SR tailoring: {r_sr_raw.mean():.1f} MW → {r_sr_tailored.mean():.1f} MW")
    print(f"   ✓ NR tailoring: {r_nr_raw.mean():.1f} MW → {r_nr_tailored.mean():.1f} MW")
except Exception as e:
    print(f"   ❌ Tailor error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Test data generation
print("\n5. Testing training data generation...")
try:
    from data_generation import prepare_training_samples
    
    samples = prepare_training_samples(system, num_samples=3)
    
    print(f"   ✓ Generated {len(samples)} training samples")
    print(f"   ✓ Each sample has shape: {samples[0]['w_raw'].shape}")
    print(f"   ✓ RES range: {samples[0]['w_raw'].min():.1f} - {samples[0]['w_raw'].max():.1f} MW")
except Exception as e:
    print(f"   ❌ Data generation error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\n" + "="*70)
print("✓ ALL TESTS PASSED!")
print("="*70)
print("\nThe implementation is ready. To run full case studies:")
print("  python main.py")
print("\nNote: Gurobi license required for optimization.")
print("      Without license, you can still test the model structure.")
print("="*70)

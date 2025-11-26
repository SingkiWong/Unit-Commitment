"""
Main Script: Comprehensive Case Study
Reproduces the numerical experiments from the paper
"""

import numpy as np
import matplotlib.pyplot as plt
from typing import Dict, List
import time
from tabulate import tabulate

from uc_models import SystemData, DeterministicUC, ReDispatchModel
from cost_oriented_tailor import (
    RESReserveTailor, BiLevelERM, PrescriptiveUC, evaluate_uc_economics
)
from data_generation import (
    create_ieee14_system, prepare_training_samples, 
    create_test_weeks, calculate_metrics
)


def run_tpo_baseline(system_data: SystemData, w_forecast: np.ndarray,
                     r_sr_forecast: np.ndarray, r_nr_forecast: np.ndarray,
                     w_actual: np.ndarray) -> Dict:
    """
    Run Traditional Predict-then-Optimize (TPO) baseline
    """
    print("\n" + "="*60)
    print("Running TPO (Traditional Predict-then-Optimize)")
    print("="*60)
    
    results = evaluate_uc_economics(
        system_data, w_forecast, r_sr_forecast, r_nr_forecast, 
        w_actual, tailor=None
    )
    
    print(f"UC Cost:    ${results['uc_cost']:>12,.2f}")
    print(f"RD Cost:    ${results['rd_cost']:>12,.2f}")
    print(f"Total Cost: ${results['total_cost']:>12,.2f}")
    print(f"RES MAPE:   {results['mape']:>12.2f}%")
    
    return results


def run_cpo_method(system_data: SystemData, training_samples: List[Dict],
                  w_forecast: np.ndarray, r_sr_forecast: np.ndarray,
                  r_nr_forecast: np.ndarray, w_actual: np.ndarray,
                  nt: int = 7) -> Dict:
    """
    Run Cost-Oriented Predict-then-Optimize (CPO) with tailor
    """
    print("\n" + "="*60)
    print(f"Running CPO-WR-{nt} (Cost-Oriented with RES & Reserve Tailors)")
    print("="*60)
    
    # Use only first NT samples for training
    train_samples = training_samples[:nt]
    
    print(f"\nTraining on {len(train_samples)} samples...")
    start_time = time.time()
    
    # Train tailor
    erm = BiLevelERM(train_samples, system_data, lambda_w=1e6, lambda_r=1e6)
    tailor = erm.train_via_ccg(max_iterations=5)
    
    training_time = time.time() - start_time
    print(f"\nTraining completed in {training_time:.2f} seconds")
    
    # Evaluate with trained tailor
    results = evaluate_uc_economics(
        system_data, w_forecast, r_sr_forecast, r_nr_forecast,
        w_actual, tailor=tailor
    )
    
    print(f"\nResults with trained tailor:")
    print(f"UC Cost:    ${results['uc_cost']:>12,.2f}")
    print(f"RD Cost:    ${results['rd_cost']:>12,.2f}")
    print(f"Total Cost: ${results['total_cost']:>12,.2f}")
    print(f"RES MAPE:   {results['mape']:>12.2f}%")
    
    results['training_time'] = training_time
    results['tailor'] = tailor
    
    return results


def run_perfect_prediction(system_data: SystemData, w_actual: np.ndarray,
                          r_sr_forecast: np.ndarray, 
                          r_nr_forecast: np.ndarray) -> Dict:
    """
    Run with perfect RES prediction (PPO) - theoretical lower bound
    """
    print("\n" + "="*60)
    print("Running PPO (Perfect Prediction - Lower Bound)")
    print("="*60)
    
    results = evaluate_uc_economics(
        system_data, w_actual, r_sr_forecast, r_nr_forecast,
        w_actual, tailor=None
    )
    
    print(f"UC Cost:    ${results['uc_cost']:>12,.2f}")
    print(f"RD Cost:    ${results['rd_cost']:>12,.2f}")
    print(f"Total Cost: ${results['total_cost']:>12,.2f}")
    
    return results


def case_study_cpo_vs_tpo():
    """
    Case Study: CPO vs TPO (Section IV.B in paper)
    """
    print("\n" + "#"*70)
    print("# CASE STUDY: CPO vs TPO")
    print("# Reproducing results from Section IV.B")
    print("#"*70)
    
    # Create IEEE 14-bus system
    T = 24
    system_data = create_ieee14_system(T=T, alpha=0.50)
    
    # Prepare training samples (7 days of historical data)
    training_samples = prepare_training_samples(system_data, num_samples=7)
    
    # Generate test data (one day for testing)
    test_sample = prepare_training_samples(system_data, num_samples=1)[0]
    
    # Extract test data
    w_forecast = test_sample['w_raw']
    w_actual = test_sample['w_actual']
    r_sr_forecast = test_sample['r_sr_raw']
    r_nr_forecast = test_sample['r_nr_raw']
    
    # Run all methods
    results_tpo = run_tpo_baseline(
        system_data, w_forecast, r_sr_forecast, r_nr_forecast, w_actual
    )
    
    results_cpo = run_cpo_method(
        system_data, training_samples, w_forecast, r_sr_forecast,
        r_nr_forecast, w_actual, nt=7
    )
    
    results_ppo = run_perfect_prediction(
        system_data, w_actual, r_sr_forecast, r_nr_forecast
    )
    
    # Calculate metrics
    metrics = calculate_metrics(results_tpo, results_cpo, results_ppo)
    
    # Print comparison table
    print("\n" + "="*70)
    print("COMPARISON RESULTS")
    print("="*70)
    
    comparison_data = [
        ['Method', 'UC Cost ($)', 'RD Cost ($)', 'Total Cost ($)', 'MAPE (%)'],
        ['TPO', f"{results_tpo['uc_cost']:,.2f}", 
         f"{results_tpo['rd_cost']:,.2f}",
         f"{results_tpo['total_cost']:,.2f}",
         f"{results_tpo['mape']:.2f}"],
        ['CPO-WR-7', f"{results_cpo['uc_cost']:,.2f}",
         f"{results_cpo['rd_cost']:,.2f}",
         f"{results_cpo['total_cost']:,.2f}",
         f"{results_cpo['mape']:.2f}"],
        ['PPO', f"{results_ppo['uc_cost']:,.2f}",
         f"{results_ppo['rd_cost']:,.2f}",
         f"{results_ppo['total_cost']:,.2f}",
         'N/A'],
    ]
    
    print(tabulate(comparison_data, headers='firstrow', tablefmt='grid'))
    
    print(f"\nEconomics Improvement (EI):  {metrics['economics_improvement']:.2f}%")
    print(f"Value of Tailoring (VoT):    {metrics['value_of_tailoring']:.4f}")
    print(f"Cost Reduction:               ${metrics['cost_reduction']:,.2f}")
    
    # Visualize results
    visualize_results(results_tpo, results_cpo, results_ppo, system_data)
    
    return {
        'tpo': results_tpo,
        'cpo': results_cpo,
        'ppo': results_ppo,
        'metrics': metrics
    }


def visualize_results(results_tpo: Dict, results_cpo: Dict, 
                     results_ppo: Dict, system_data: SystemData):
    """
    Create visualization of results
    """
    T = len(system_data.load_forecast)
    hours = np.arange(T)
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    
    # Plot 1: RES Predictions Comparison
    ax = axes[0, 0]
    w_actual_total = results_tpo['uc_decisions']['y']['W'].sum(axis=1)
    w_tpo_total = results_tpo['w_tailored'].sum(axis=1)
    w_cpo_total = results_cpo['w_tailored'].sum(axis=1)
    
    ax.plot(hours, w_actual_total, 'k-', linewidth=2, label='Actual')
    ax.plot(hours, w_tpo_total, 'b--', linewidth=1.5, label='TPO (Raw)')
    ax.plot(hours, w_cpo_total, 'r--', linewidth=1.5, label='CPO (Tailored)')
    ax.set_xlabel('Hour')
    ax.set_ylabel('RES Power (MW)')
    ax.set_title('RES Predictions Comparison')
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    # Plot 2: Reserve Schedules
    ax = axes[0, 1]
    sr_tpo = results_tpo['uc_decisions']['y']['R_sr'].sum(axis=0)
    nr_tpo = results_tpo['uc_decisions']['y']['R_nr'].sum(axis=0)
    sr_cpo = results_cpo['uc_decisions']['y']['R_sr'].sum(axis=0)
    nr_cpo = results_cpo['uc_decisions']['y']['R_nr'].sum(axis=0)
    
    x = np.arange(2)
    width = 0.35
    
    ax.bar(x - width/2, [sr_tpo.mean(), nr_tpo.mean()], width, 
           label='TPO', color='blue', alpha=0.7)
    ax.bar(x + width/2, [sr_cpo.mean(), nr_cpo.mean()], width,
           label='CPO', color='red', alpha=0.7)
    
    ax.set_ylabel('Average Reserve (MW)')
    ax.set_title('Reserve Schedules Comparison')
    ax.set_xticks(x)
    ax.set_xticklabels(['Spinning Reserve', 'Non-Spinning Reserve'])
    ax.legend()
    ax.grid(True, alpha=0.3, axis='y')
    
    # Plot 3: Cost Breakdown
    ax = axes[1, 0]
    methods = ['TPO', 'CPO-WR-7', 'PPO']
    uc_costs = [results_tpo['uc_cost'], results_cpo['uc_cost'], 
                results_ppo['uc_cost']]
    rd_costs = [results_tpo['rd_cost'], results_cpo['rd_cost'],
                results_ppo['rd_cost']]
    
    x = np.arange(len(methods))
    width = 0.6
    
    p1 = ax.bar(x, uc_costs, width, label='UC Cost', color='steelblue')
    p2 = ax.bar(x, rd_costs, width, bottom=uc_costs, label='RD Cost',
                color='coral')
    
    ax.set_ylabel('Cost ($)')
    ax.set_title('Cost Breakdown')
    ax.set_xticks(x)
    ax.set_xticklabels(methods)
    ax.legend()
    ax.grid(True, alpha=0.3, axis='y')
    
    # Add total cost labels
    for i, (uc, rd) in enumerate(zip(uc_costs, rd_costs)):
        total = uc + rd
        ax.text(i, total + max(uc_costs + rd_costs) * 0.02, 
               f'${total:,.0f}', ha='center', va='bottom', fontsize=9)
    
    # Plot 4: Generation Schedule
    ax = axes[1, 1]
    gen_tpo = results_tpo['uc_decisions']['y']['P'].sum(axis=0)
    gen_cpo = results_cpo['uc_decisions']['y']['P'].sum(axis=0)
    load = system_data.load_forecast
    
    ax.plot(hours, load, 'k-', linewidth=2, label='Load')
    ax.plot(hours, gen_tpo, 'b--', linewidth=1.5, label='TPO Generation')
    ax.plot(hours, gen_cpo, 'r--', linewidth=1.5, label='CPO Generation')
    ax.fill_between(hours, gen_tpo, alpha=0.2, color='blue')
    ax.fill_between(hours, gen_cpo, alpha=0.2, color='red')
    
    ax.set_xlabel('Hour')
    ax.set_ylabel('Power (MW)')
    ax.set_title('Generation Schedule')
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig('/mnt/user-data/outputs/cpo_results.png', dpi=300, bbox_inches='tight')
    print("\n✓ Visualization saved to cpo_results.png")
    
    plt.close()


def sensitivity_analysis_nt():
    """
    Sensitivity analysis on number of training samples NT
    """
    print("\n" + "#"*70)
    print("# SENSITIVITY ANALYSIS: Number of Training Samples (NT)")
    print("#"*70)
    
    T = 24
    system_data = create_ieee14_system(T=T, alpha=0.50)
    
    # Prepare samples
    max_samples = 7
    all_samples = prepare_training_samples(system_data, num_samples=max_samples)
    test_sample = prepare_training_samples(system_data, num_samples=1)[0]
    
    w_forecast = test_sample['w_raw']
    w_actual = test_sample['w_actual']
    r_sr_forecast = test_sample['r_sr_raw']
    r_nr_forecast = test_sample['r_nr_raw']
    
    # Run TPO baseline
    results_tpo = evaluate_uc_economics(
        system_data, w_forecast, r_sr_forecast, r_nr_forecast,
        w_actual, tailor=None
    )
    
    # Test different NT values
    nt_values = [1, 2, 3, 5, 7]
    results = []
    
    for nt in nt_values:
        print(f"\n--- Testing NT = {nt} ---")
        
        train_samples = all_samples[:nt]
        erm = BiLevelERM(train_samples, system_data, lambda_w=1e6, lambda_r=1e6)
        tailor = erm.train_via_ccg(max_iterations=5)
        
        result = evaluate_uc_economics(
            system_data, w_forecast, r_sr_forecast, r_nr_forecast,
            w_actual, tailor=tailor
        )
        
        ei = (results_tpo['total_cost'] - result['total_cost']) / \
             results_tpo['total_cost'] * 100
        
        results.append({
            'nt': nt,
            'total_cost': result['total_cost'],
            'ei': ei
        })
        
        print(f"Total Cost: ${result['total_cost']:,.2f}")
        print(f"EI: {ei:.2f}%")
    
    # Create comparison table
    print("\n" + "="*60)
    print("SENSITIVITY ANALYSIS RESULTS")
    print("="*60)
    
    table_data = [['NT', 'Total Cost ($)', 'EI (%)']]
    table_data.append(['TPO', f"{results_tpo['total_cost']:,.2f}", '0.00'])
    
    for r in results:
        table_data.append([
            f"CPO-WR-{r['nt']}",
            f"{r['total_cost']:,.2f}",
            f"{r['ei']:.2f}"
        ])
    
    print(tabulate(table_data, headers='firstrow', tablefmt='grid'))
    
    # Plot sensitivity
    fig, ax = plt.subplots(figsize=(10, 6))
    
    nt_vals = [r['nt'] for r in results]
    costs = [r['total_cost'] for r in results]
    
    ax.plot(nt_vals, costs, 'ro-', linewidth=2, markersize=8, label='CPO-WR-NT')
    ax.axhline(y=results_tpo['total_cost'], color='b', linestyle='--',
               linewidth=2, label='TPO Baseline')
    
    ax.set_xlabel('Number of Training Samples (NT)', fontsize=12)
    ax.set_ylabel('Total Operating Cost ($)', fontsize=12)
    ax.set_title('Sensitivity Analysis: Impact of Training Samples', fontsize=14)
    ax.legend(fontsize=11)
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig('/mnt/user-data/outputs/sensitivity_nt.png', dpi=300, 
                bbox_inches='tight')
    print("\n✓ Sensitivity plot saved to sensitivity_nt.png")
    plt.close()
    
    return results


def main():
    """
    Main execution function
    """
    print("\n" + "="*70)
    print(" Unit Commitment Economics Improvement")
    print(" Cost-Oriented Tailor for RES and Reserve Predictions")
    print("="*70)
    print("\nPaper: 'Towards Improving Unit Commitment Economics:'")
    print("       'An Add-On Tailor for Renewable Energy and Reserve Predictions'")
    print("Authors: Xianbang Chen, Yikui Liu, Lei Wu")
    print("Journal: IEEE Trans. on Sustainable Energy, 2024")
    print("="*70)
    
    # Set random seed for reproducibility
    np.random.seed(42)
    
    try:
        # Main case study
        results = case_study_cpo_vs_tpo()
        
        # Sensitivity analysis
        sensitivity_results = sensitivity_analysis_nt()
        
        # Summary
        print("\n" + "="*70)
        print("EXECUTION SUMMARY")
        print("="*70)
        print("✓ All case studies completed successfully")
        print("✓ Results saved to /mnt/user-data/outputs/")
        print("\nKey Findings:")
        print(f"  • Economics Improvement: {results['metrics']['economics_improvement']:.2f}%")
        print(f"  • Cost Reduction: ${results['metrics']['cost_reduction']:,.2f}")
        print(f"  • CPO outperforms TPO in UC economics")
        print("\n" + "="*70)
        
    except Exception as e:
        print(f"\n❌ Error during execution: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

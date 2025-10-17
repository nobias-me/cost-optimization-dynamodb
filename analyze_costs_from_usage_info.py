#!/usr/bin/env python3
"""
Analyze DynamoDB usage metrics to identify optimization opportunities.
Categorizes tables by billing mode and identifies:
- On-demand tables that might benefit from provisioned capacity
- Provisioned tables with over-provisioning issues
"""

import json
import os
from pathlib import Path
from collections import defaultdict
import statistics

# Configuration
USAGE_DIR = Path("raw_usage_info")
TABLE_INFO_DIR = Path("raw_table_info")
OUTPUT_DIR = Path("output")

# Thresholds for analysis
HIGH_UTILIZATION_THRESHOLD = 0.70  # 70% utilization suggests consistent load
OVER_PROVISION_THRESHOLD = 0.30    # Using less than 30% is over-provisioned
MINIMUM_DAILY_RCU = 1000000       # Minimum daily consumed RCU to consider provisioned (1M units)
MINIMUM_DAILY_WCU = 100000        # Minimum daily consumed WCU to consider provisioned (100K units)

# DynamoDB Pricing (us-east-1)
PROVISIONED_RCU_COST_PER_HOUR = 0.00013  # per RCU per hour
PROVISIONED_WCU_COST_PER_HOUR = 0.00065  # per WCU per hour
ON_DEMAND_RCU_COST = 0.25 / 1_000_000    # per request
ON_DEMAND_WCU_COST = 1.25 / 1_000_000    # per request
HOURS_PER_MONTH = 720  # 30 days

def load_table_info(table_name):
    """Load table configuration from raw_table_info."""
    # Try both regions
    for region in ['us-east-1', 'ap-south-1']:
        table_file = TABLE_INFO_DIR / f"{region}_{table_name}.json"
        if table_file.exists():
            with open(table_file, 'r') as f:
                data = json.load(f)
                return data.get('Table', {})
    return None

def get_billing_mode(table_info):
    """Determine if table uses on-demand or provisioned billing."""
    if not table_info:
        return "UNKNOWN"

    billing_mode = table_info.get('BillingModeSummary', {}).get('BillingMode', 'PROVISIONED')
    return billing_mode

def analyze_usage_data(usage_data):
    """Analyze usage metrics to calculate statistics.

    Note: Consumed metrics are sums over the period (hour or day).
    Provisioned metrics are averages (the capacity setting).
    """
    stats = {}

    for metric_type in ['consumed_rcu', 'consumed_wcu', 'provisioned_rcu', 'provisioned_wcu']:
        values = [entry['value'] for entry in usage_data.get(metric_type, [])]

        if values:
            stats[metric_type] = {
                'min': min(values),
                'max': max(values),
                'avg': statistics.mean(values),
                'median': statistics.median(values),
                'stdev': statistics.stdev(values) if len(values) > 1 else 0,
                'total': sum(values),
                'count': len(values)  # Number of data points (useful to detect hourly vs daily)
            }
        else:
            stats[metric_type] = {
                'min': 0, 'max': 0, 'avg': 0, 'median': 0, 'stdev': 0, 'total': 0, 'count': 0
            }

    # Calculate utilization percentages
    # Consumed values are sums over the period (hour or day)
    # Provisioned values are per-second capacity (average of samples)
    # Detect period: if we have ~720 data points = hourly, ~30 = daily
    period_seconds = 3600 if stats['consumed_rcu']['count'] > 100 else 86400

    if stats['provisioned_rcu']['avg'] > 0:
        # Convert period sum to per-second rate
        avg_consumed_rcu_per_sec = stats['consumed_rcu']['avg'] / period_seconds
        stats['rcu_utilization'] = avg_consumed_rcu_per_sec / stats['provisioned_rcu']['avg']
    else:
        stats['rcu_utilization'] = 0

    if stats['provisioned_wcu']['avg'] > 0:
        avg_consumed_wcu_per_sec = stats['consumed_wcu']['avg'] / period_seconds
        stats['wcu_utilization'] = avg_consumed_wcu_per_sec / stats['provisioned_wcu']['avg']
    else:
        stats['wcu_utilization'] = 0

    stats['period_seconds'] = period_seconds
    return stats

def analyze_on_demand_table(table_name, stats):
    """Analyze on-demand table for potential cost savings with provisioned capacity."""
    analysis = {
        'table_name': table_name,
        'billing_mode': 'PAY_PER_REQUEST',
        'recommendation': 'KEEP_ON_DEMAND',
        'reasons': [],
        'stats': stats
    }

    daily_rcu = stats['consumed_rcu']['avg']
    daily_wcu = stats['consumed_wcu']['avg']

    # Calculate hourly rates (daily / 24 hours / 3600 seconds)
    hourly_rcu_rate = daily_rcu / 86400 if daily_rcu > 0 else 0
    hourly_wcu_rate = daily_wcu / 86400 if daily_wcu > 0 else 0

    # Calculate coefficient of variation (CV) to measure consistency
    cv_rcu = stats['consumed_rcu']['stdev'] / stats['consumed_rcu']['avg'] if stats['consumed_rcu']['avg'] > 0 else 0
    cv_wcu = stats['consumed_wcu']['stdev'] / stats['consumed_wcu']['avg'] if stats['consumed_wcu']['avg'] > 0 else 0

    analysis['hourly_rcu_rate'] = hourly_rcu_rate
    analysis['hourly_wcu_rate'] = hourly_wcu_rate
    analysis['rcu_variability'] = cv_rcu
    analysis['wcu_variability'] = cv_wcu

    # High consistent usage suggests provisioned capacity might be better
    consider_provisioned = False

    if daily_rcu >= MINIMUM_DAILY_RCU:
        if cv_rcu < 0.5:  # Low variability
            consider_provisioned = True
            analysis['reasons'].append(f"High consistent RCU usage (avg {daily_rcu:,.0f}/day, variability {cv_rcu:.2f})")

    if daily_wcu >= MINIMUM_DAILY_WCU:
        if cv_wcu < 0.5:  # Low variability
            consider_provisioned = True
            analysis['reasons'].append(f"High consistent WCU usage (avg {daily_wcu:,.0f}/day, variability {cv_wcu:.2f})")

    if consider_provisioned:
        analysis['recommendation'] = 'CONSIDER_PROVISIONED'

        # Calculate suggested provisioned capacity (based on average + 1 std dev for buffer)
        suggested_rcu = int((hourly_rcu_rate + (stats['consumed_rcu']['stdev'] / 86400)) * 1.2)
        suggested_wcu = int((hourly_wcu_rate + (stats['consumed_wcu']['stdev'] / 86400)) * 1.2)

        analysis['suggested_provisioned_rcu'] = max(1, suggested_rcu)
        analysis['suggested_provisioned_wcu'] = max(1, suggested_wcu)

    return analysis

def analyze_provisioned_table(table_name, stats):
    """Analyze provisioned table for over-provisioning issues."""
    analysis = {
        'table_name': table_name,
        'billing_mode': 'PROVISIONED',
        'recommendation': 'OK',
        'reasons': [],
        'stats': stats
    }

    rcu_util = stats['rcu_utilization']
    wcu_util = stats['wcu_utilization']

    analysis['rcu_utilization'] = rcu_util
    analysis['wcu_utilization'] = wcu_util

    # Check if extremely low usage suggests on-demand might be better (check this first)
    # Low usage = less than 1 RCU/s or 0.1 WCU/s on average over the month
    # Convert consumed units to RCU-months and WCU-months for clearer comparison
    consumed_rcu_months = stats['consumed_rcu']['total'] / (30 * 86400)  # RCU-seconds / seconds-in-month
    consumed_wcu_months = stats['consumed_wcu']['total'] / (30 * 86400)

    provisioned_rcu_months = stats['provisioned_rcu']['avg']  # RCU setting (already per-second capacity)
    provisioned_wcu_months = stats['provisioned_wcu']['avg']

    if (consumed_rcu_months < 1 and consumed_wcu_months < 0.1):
        rcu_util = (consumed_rcu_months / provisioned_rcu_months * 100) if provisioned_rcu_months > 0 else 0
        wcu_util = (consumed_wcu_months / provisioned_wcu_months * 100) if provisioned_wcu_months > 0 else 0

        # Calculate cost savings by switching to on-demand
        current_cost = (provisioned_rcu_months * PROVISIONED_RCU_COST_PER_HOUR * HOURS_PER_MONTH +
                       provisioned_wcu_months * PROVISIONED_WCU_COST_PER_HOUR * HOURS_PER_MONTH)
        ondemand_cost = (stats['consumed_rcu']['total'] * ON_DEMAND_RCU_COST +
                        stats['consumed_wcu']['total'] * ON_DEMAND_WCU_COST)
        savings = current_cost - ondemand_cost

        analysis['reasons'].append(
            f"Very low usage: consumed {consumed_rcu_months:.2f} RCU-months "
            f"({rcu_util:.1f}% of {provisioned_rcu_months:.0f} provisioned), "
            f"{consumed_wcu_months:.2f} WCU-months "
            f"({wcu_util:.1f}% of {provisioned_wcu_months:.0f} provisioned) - on-demand likely more cost-effective"
        )
        analysis['recommendation'] = 'CONSIDER_ON_DEMAND'
        analysis['current_monthly_cost'] = current_cost
        analysis['ondemand_monthly_cost'] = ondemand_cost
        analysis['monthly_savings'] = savings
        return analysis

    # Check for over-provisioning
    over_provisioned = False

    # Convert to RCU-months and WCU-months for clearer comparison
    # consumed values are daily totals, so average them and convert to months
    avg_consumed_rcu_per_day = stats['consumed_rcu']['avg']  # daily total
    avg_consumed_wcu_per_day = stats['consumed_wcu']['avg']

    consumed_rcu_months = (avg_consumed_rcu_per_day * 30) / (30 * 86400)  # Convert to RCU-months
    consumed_wcu_months = (avg_consumed_wcu_per_day * 30) / (30 * 86400)

    provisioned_rcu_months = stats['provisioned_rcu']['avg']  # This is already the RCU setting
    provisioned_wcu_months = stats['provisioned_wcu']['avg']

    wasted_rcu_months = provisioned_rcu_months - consumed_rcu_months
    wasted_wcu_months = provisioned_wcu_months - consumed_wcu_months

    # Calculate peak consumption for better capacity planning
    # Convert max period consumption to per-second rate (actual peak rate)
    period_seconds = stats.get('period_seconds', 86400)
    peak_rcu_period = stats['consumed_rcu']['max']
    peak_wcu_period = stats['consumed_wcu']['max']
    peak_rcu_per_second = peak_rcu_period / period_seconds  # Convert period max to per-second rate
    peak_wcu_per_second = peak_wcu_period / period_seconds

    period_label = "hour" if period_seconds == 3600 else "day"

    if rcu_util < OVER_PROVISION_THRESHOLD and stats['provisioned_rcu']['avg'] > 10:
        over_provisioned = True
        analysis['reasons'].append(
            f"RCU over-provisioned: {rcu_util:.1%} utilization "
            f"(provisioned {provisioned_rcu_months:.0f} RCU, avg rate {consumed_rcu_months:.2f} RCU, "
            f"peak {period_label} rate {peak_rcu_per_second:.2f} RCU, wasting {wasted_rcu_months:.2f} RCU)"
        )

    if wcu_util < OVER_PROVISION_THRESHOLD and stats['provisioned_wcu']['avg'] > 10:
        over_provisioned = True
        analysis['reasons'].append(
            f"WCU over-provisioned: {wcu_util:.1%} utilization "
            f"(provisioned {provisioned_wcu_months:.0f} WCU, avg rate {consumed_wcu_months:.2f} WCU, "
            f"peak {period_label} rate {peak_wcu_per_second:.2f} WCU, wasting {wasted_wcu_months:.2f} WCU)"
        )

    if over_provisioned:
        analysis['recommendation'] = 'REDUCE_CAPACITY'

        # Calculate suggested capacity based on peak usage with safety margin
        # Peak = avg + 1 std dev
        peak_consumed_rcu_per_day = stats['consumed_rcu']['avg'] + stats['consumed_rcu']['stdev']
        peak_consumed_wcu_per_day = stats['consumed_wcu']['avg'] + stats['consumed_wcu']['stdev']

        peak_rcu_months = (peak_consumed_rcu_per_day * 30) / (30 * 86400)
        peak_wcu_months = (peak_consumed_wcu_per_day * 30) / (30 * 86400)

        # Add 20% safety margin
        suggested_rcu = max(
            int(peak_rcu_months * 1.2),
            int(stats['provisioned_rcu']['avg'] * 0.05),
            1
        )
        suggested_wcu = max(
            int(peak_wcu_months * 1.2),
            int(stats['provisioned_wcu']['avg'] * 0.05),
            1
        )

        analysis['suggested_provisioned_rcu'] = suggested_rcu
        analysis['suggested_provisioned_wcu'] = suggested_wcu
        analysis['potential_savings_rcu'] = stats['provisioned_rcu']['avg'] - suggested_rcu
        analysis['potential_savings_wcu'] = stats['provisioned_wcu']['avg'] - suggested_wcu
        analysis['peak_rcu_per_second'] = peak_rcu_per_second
        analysis['peak_wcu_per_second'] = peak_wcu_per_second
        analysis['consumed_rcu_per_second'] = consumed_rcu_months
        analysis['consumed_wcu_per_second'] = consumed_wcu_months

        # Calculate cost savings by reducing capacity
        current_cost = (stats['provisioned_rcu']['avg'] * PROVISIONED_RCU_COST_PER_HOUR * HOURS_PER_MONTH +
                       stats['provisioned_wcu']['avg'] * PROVISIONED_WCU_COST_PER_HOUR * HOURS_PER_MONTH)
        reduced_cost = (suggested_rcu * PROVISIONED_RCU_COST_PER_HOUR * HOURS_PER_MONTH +
                       suggested_wcu * PROVISIONED_WCU_COST_PER_HOUR * HOURS_PER_MONTH)
        savings = current_cost - reduced_cost

        analysis['current_monthly_cost'] = current_cost
        analysis['reduced_monthly_cost'] = reduced_cost
        analysis['monthly_savings'] = savings

        # Also calculate what on-demand would cost for comparison
        ondemand_cost = (stats['consumed_rcu']['total'] * ON_DEMAND_RCU_COST +
                        stats['consumed_wcu']['total'] * ON_DEMAND_WCU_COST)
        ondemand_savings = current_cost - ondemand_cost

        analysis['ondemand_monthly_cost'] = ondemand_cost
        analysis['ondemand_monthly_savings'] = ondemand_savings

    return analysis

def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    print("Analyzing DynamoDB usage metrics...")

    # Collect all usage files
    usage_files = list(USAGE_DIR.glob("*_usage.json"))
    print(f"Found {len(usage_files)} tables with usage data")

    results = {
        'on_demand': {
            'keep_on_demand': [],
            'consider_provisioned': []
        },
        'provisioned': {
            'ok': [],
            'reduce_capacity': [],
            'consider_on_demand': []
        },
        'unknown': []
    }

    for usage_file in usage_files:
        # Extract region and table name from filename
        # e.g., 'us-east-1_IEX_beta_usage_usage.json' -> region='us-east-1', table='IEX_beta_usage'
        # or 'ap-south-1_SpotcheckUsers_usage.json' -> region='ap-south-1', table='SpotcheckUsers'
        filename = usage_file.stem

        # Extract region prefix
        region = None
        table_name = filename
        if filename.startswith('us-east-1_'):
            region = 'us-east-1'
            table_name = filename[10:]  # Remove 'us-east-1_'
        elif filename.startswith('ap-south-1_'):
            region = 'ap-south-1'
            table_name = filename[11:]  # Remove 'ap-south-1_'

        # Remove trailing '_usage' suffix
        if table_name.endswith('_usage'):
            table_name = table_name[:-6]

        # Load usage data
        with open(usage_file, 'r') as f:
            usage_data = json.load(f)

        # Load table info to determine billing mode (try the specific region first)
        table_info = None
        if region:
            table_file = TABLE_INFO_DIR / f"{region}_{table_name}.json"
            if table_file.exists():
                with open(table_file, 'r') as f:
                    data = json.load(f)
                    table_info = data.get('Table', {})

        # Fall back to the generic load function if not found
        if not table_info:
            table_info = load_table_info(table_name)

        billing_mode = get_billing_mode(table_info)

        # Add region to table identifier for display
        table_identifier = f"{table_name} ({region})" if region else table_name

        # Analyze usage statistics
        stats = analyze_usage_data(usage_data)

        # Skip tables with no CloudWatch data
        if (stats['consumed_rcu']['total'] == 0 and stats['consumed_wcu']['total'] == 0 and
            stats['provisioned_rcu']['total'] == 0 and stats['provisioned_wcu']['total'] == 0):
            # Check creation date to see if table existed
            created_date = None
            if table_info:
                created_date = table_info.get('CreationDateTime', '')

            if 'October' in str(created_date) or '2025-10' in str(created_date):
                reason = 'Created after September'
            else:
                reason = 'No CloudWatch metrics for September'

            print(f"\nSkipping {table_identifier} ({billing_mode}) - {reason}")
            results['unknown'].append({
                'table_name': table_identifier,
                'billing_mode': billing_mode,
                'reason': reason
            })
            continue

        print(f"\nAnalyzing {table_identifier} ({billing_mode})...")

        if billing_mode == 'PAY_PER_REQUEST':
            analysis = analyze_on_demand_table(table_identifier, stats)

            if analysis['recommendation'] == 'CONSIDER_PROVISIONED':
                results['on_demand']['consider_provisioned'].append(analysis)
                print(f"  → Consider provisioned capacity")
                for reason in analysis['reasons']:
                    print(f"     - {reason}")
            else:
                results['on_demand']['keep_on_demand'].append(analysis)
                print(f"  → Keep on-demand")

        elif billing_mode == 'PROVISIONED':
            analysis = analyze_provisioned_table(table_identifier, stats)

            if analysis['recommendation'] == 'REDUCE_CAPACITY':
                results['provisioned']['reduce_capacity'].append(analysis)
                print(f"  → Reduce capacity")
                for reason in analysis['reasons']:
                    print(f"     - {reason}")
            elif analysis['recommendation'] == 'CONSIDER_ON_DEMAND':
                results['provisioned']['consider_on_demand'].append(analysis)
                print(f"  → Consider on-demand")
                for reason in analysis['reasons']:
                    print(f"     - {reason}")
            else:
                results['provisioned']['ok'].append(analysis)
                print(f"  → Provisioning looks good")
        else:
            results['unknown'].append({
                'table_name': table_identifier,
                'billing_mode': billing_mode
            })

    # Save detailed results
    output_file = OUTPUT_DIR / "usage_analysis.json"
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)

    # Generate summary report
    summary_file = OUTPUT_DIR / "usage_analysis_summary.txt"
    with open(summary_file, 'w') as f:
        f.write("=" * 80 + "\n")
        f.write("DynamoDB Usage Analysis Summary\n")
        f.write("=" * 80 + "\n\n")

        f.write(f"Total tables analyzed: {len(usage_files)}\n\n")

        f.write("ON-DEMAND TABLES\n")
        f.write("-" * 80 + "\n")
        f.write(f"Keep on-demand: {len(results['on_demand']['keep_on_demand'])}\n")
        f.write(f"Consider provisioned: {len(results['on_demand']['consider_provisioned'])}\n\n")

        if results['on_demand']['consider_provisioned']:
            f.write("Tables that might benefit from provisioned capacity:\n")
            for analysis in results['on_demand']['consider_provisioned']:
                f.write(f"\n  • {analysis['table_name']}\n")
                for reason in analysis['reasons']:
                    f.write(f"    - {reason}\n")
                if 'suggested_provisioned_rcu' in analysis:
                    f.write(f"    Suggested: {analysis['suggested_provisioned_rcu']} RCU, "
                           f"{analysis['suggested_provisioned_wcu']} WCU\n")

        f.write("\n" + "=" * 80 + "\n\n")

        f.write("PROVISIONED TABLES\n")
        f.write("-" * 80 + "\n")
        f.write(f"OK: {len(results['provisioned']['ok'])}\n")
        f.write(f"Reduce capacity: {len(results['provisioned']['reduce_capacity'])}\n")
        f.write(f"Consider on-demand: {len(results['provisioned']['consider_on_demand'])}\n\n")

        if results['provisioned']['reduce_capacity']:
            f.write("Over-provisioned tables:\n")
            total_rcu_savings = 0
            total_wcu_savings = 0
            total_cost_savings = 0
            for analysis in results['provisioned']['reduce_capacity']:
                f.write(f"\n  • {analysis['table_name']}\n")
                for reason in analysis['reasons']:
                    f.write(f"    - {reason}\n")
                if 'suggested_provisioned_rcu' in analysis:
                    f.write(f"    Current: {analysis['stats']['provisioned_rcu']['avg']:.0f} RCU, "
                           f"{analysis['stats']['provisioned_wcu']['avg']:.0f} WCU "
                           f"(${analysis.get('current_monthly_cost', 0):.2f}/month)\n")
                    period_label = "hour" if analysis.get('stats', {}).get('period_seconds') == 3600 else "day"
                    f.write(f"    Avg rate: {analysis.get('consumed_rcu_per_second', 0):.2f} RCU, "
                           f"{analysis.get('consumed_wcu_per_second', 0):.2f} WCU\n")
                    f.write(f"    Peak {period_label} rate: {analysis.get('peak_rcu_per_second', 0):.2f} RCU, "
                           f"{analysis.get('peak_wcu_per_second', 0):.2f} WCU\n")
                    f.write(f"    \n")
                    f.write(f"    Option 1 - Reduce provisioned capacity:\n")
                    f.write(f"      Suggested: {analysis['suggested_provisioned_rcu']} RCU, "
                           f"{analysis['suggested_provisioned_wcu']} WCU "
                           f"(${analysis.get('reduced_monthly_cost', 0):.2f}/month)\n")
                    f.write(f"      💰 Savings: ${analysis.get('monthly_savings', 0):.2f}/month\n")
                    f.write(f"    \n")
                    f.write(f"    Option 2 - Switch to on-demand:\n")
                    f.write(f"      On-demand cost: ${analysis.get('ondemand_monthly_cost', 0):.2f}/month\n")
                    f.write(f"      💰 Savings: ${analysis.get('ondemand_monthly_savings', 0):.2f}/month\n")
                    total_rcu_savings += analysis.get('potential_savings_rcu', 0)
                    total_wcu_savings += analysis.get('potential_savings_wcu', 0)
                    total_cost_savings += analysis.get('monthly_savings', 0)

            f.write(f"\n  Total potential savings (Option 1 - Reduce capacity): {total_rcu_savings:.0f} RCU-months, {total_wcu_savings:.0f} WCU-months\n")
            f.write(f"  💰 Total cost savings: ${total_cost_savings:.2f}/month (${total_cost_savings * 12:.2f}/year)\n")

        if results['provisioned']['consider_on_demand']:
            f.write("\nTables that might benefit from on-demand:\n")
            total_ondemand_savings = 0
            for analysis in results['provisioned']['consider_on_demand']:
                f.write(f"\n  • {analysis['table_name']}\n")
                for reason in analysis['reasons']:
                    f.write(f"    - {reason}\n")
                if 'monthly_savings' in analysis:
                    f.write(f"    Current cost: ${analysis.get('current_monthly_cost', 0):.2f}/month (provisioned)\n")
                    f.write(f"    On-demand cost: ${analysis.get('ondemand_monthly_cost', 0):.2f}/month\n")
                    f.write(f"    💰 Savings: ${analysis.get('monthly_savings', 0):.2f}/month\n")
                    total_ondemand_savings += analysis.get('monthly_savings', 0)

            if total_ondemand_savings > 0:
                f.write(f"\n  💰 Total cost savings from switching to on-demand: ${total_ondemand_savings:.2f}/month (${total_ondemand_savings * 12:.2f}/year)\n")

        f.write("\n" + "=" * 80 + "\n\n")
        f.write("SKIPPED TABLES (No Usage Data)\n")
        f.write("-" * 80 + "\n")
        f.write(f"Total skipped: {len(results['unknown'])}\n\n")

        if results['unknown']:
            # Group by reason
            by_reason = {}
            for table in results['unknown']:
                reason = table.get('reason', 'Unknown reason')
                if reason not in by_reason:
                    by_reason[reason] = []
                by_reason[reason].append(table['table_name'])

            for reason, tables in sorted(by_reason.items()):
                f.write(f"{reason}: {len(tables)} tables\n")
                for table_name in sorted(tables):
                    f.write(f"  - {table_name}\n")
                f.write("\n")

    print(f"\n{'=' * 80}")
    print(f"Analysis complete!")
    print(f"  Detailed results: {output_file}")
    print(f"  Summary report: {summary_file}")
    print(f"{'=' * 80}")

    # Print summary
    print(f"\nSummary:")
    print(f"  On-demand tables: {len(results['on_demand']['keep_on_demand']) + len(results['on_demand']['consider_provisioned'])}")
    print(f"    → {len(results['on_demand']['consider_provisioned'])} might benefit from provisioned capacity")
    print(f"  Provisioned tables: {len(results['provisioned']['ok']) + len(results['provisioned']['reduce_capacity']) + len(results['provisioned']['consider_on_demand'])}")
    print(f"    → {len(results['provisioned']['reduce_capacity'])} are over-provisioned")
    print(f"    → {len(results['provisioned']['consider_on_demand'])} might benefit from on-demand")
    if results['unknown']:
        print(f"  Unknown billing mode: {len(results['unknown'])}")

if __name__ == "__main__":
    main()

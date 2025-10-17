#!/usr/bin/env python3
"""
Complete DynamoDB Cost Analysis from AWS Cost and Usage Report (CUR)
Analyzes September 2025 CUR data for nobias account
"""

import csv
import sys
from collections import defaultdict
from decimal import Decimal

def analyze_overall_costs(filename):
    """Analyze overall AWS costs from CUR"""
    print("=" * 120)
    print("OVERALL AWS COST ANALYSIS - SEPTEMBER 2025")
    print("=" * 120)

    total_cost = Decimal('0')
    service_costs = defaultdict(lambda: Decimal('0'))
    region_costs = defaultdict(lambda: Decimal('0'))
    line_count = 0

    with open(filename, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)

        for row in reader:
            line_count += 1

            try:
                cost = Decimal(row.get('lineItem/UnblendedCost', '0') or '0')
            except:
                cost = Decimal('0')

            if cost == 0:
                continue

            total_cost += cost
            service = row.get('lineItem/ProductCode', 'Unknown')
            service_costs[service] += cost

            region = row.get('product/region', 'Global/Unknown')
            if region:
                region_costs[region] += cost

            if line_count % 100000 == 0:
                print(f"Processed {line_count:,} lines...")

    print(f"\nTotal lines processed: {line_count:,}")
    print(f"\n{'TOTAL AWS COST':^120}")
    print("=" * 120)
    print(f"${total_cost:,.2f}")

    print(f"\n{'TOP 15 SERVICES BY COST':^120}")
    print("=" * 120)
    print(f"{'Service':<50} {'Cost':>20} {'% of Total':>15}")
    print("-" * 120)

    sorted_services = sorted(service_costs.items(), key=lambda x: x[1], reverse=True)
    for service, cost in sorted_services[:15]:
        pct = (cost / total_cost * 100) if total_cost > 0 else 0
        print(f"{service:<50} ${cost:>19,.2f} {pct:>14.2f}%")

    print(f"\n{'TOP 10 REGIONS BY COST':^120}")
    print("=" * 120)
    print(f"{'Region':<50} {'Cost':>20} {'% of Total':>15}")
    print("-" * 120)

    sorted_regions = sorted(region_costs.items(), key=lambda x: x[1], reverse=True)
    for region, cost in sorted_regions[:10]:
        pct = (cost / total_cost * 100) if total_cost > 0 else 0
        print(f"{region:<50} ${cost:>19,.2f} {pct:>14.2f}%")

    return service_costs.get('AmazonDynamoDB', Decimal('0'))


def analyze_dynamodb_detailed(filename):
    """Detailed DynamoDB cost breakdown by usage type"""
    print("\n\n" + "=" * 120)
    print("DETAILED DYNAMODB COST BREAKDOWN BY USAGE TYPE")
    print("=" * 120)

    usage_type_costs = defaultdict(lambda: Decimal('0'))
    region_costs = defaultdict(lambda: Decimal('0'))
    total_dynamodb = Decimal('0')
    line_count = 0

    with open(filename, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)

        for row in reader:
            service = row.get('lineItem/ProductCode', '')
            if service != 'AmazonDynamoDB':
                continue

            line_count += 1

            try:
                cost = Decimal(row.get('lineItem/UnblendedCost', '0') or '0')
            except:
                cost = Decimal('0')

            if cost == 0:
                continue

            total_dynamodb += cost

            usage_type = row.get('lineItem/UsageType', 'Unknown')
            usage_type_costs[usage_type] += cost

            region = row.get('product/region', 'Unknown')
            region_costs[region] += cost

            if line_count % 50000 == 0:
                print(f"Processed {line_count:,} DynamoDB line items...")

    print(f"\nTotal DynamoDB Cost: ${total_dynamodb:,.2f}")
    print(f"\n{'Usage Type':<70} {'Cost':>20} {'% of Total':>15}")
    print("-" * 120)

    sorted_usage = sorted(usage_type_costs.items(), key=lambda x: x[1], reverse=True)
    for usage_type, cost in sorted_usage:
        pct = (cost / total_dynamodb * 100) if total_dynamodb > 0 else 0
        print(f"{usage_type:<70} ${cost:>19,.2f} {pct:>14.2f}%")

    print(f"\n{'DYNAMODB COSTS BY REGION':^120}")
    print("=" * 120)
    print(f"{'Region':<70} {'Cost':>20} {'% of Total':>15}")
    print("-" * 120)

    sorted_regions = sorted(region_costs.items(), key=lambda x: x[1], reverse=True)
    for region, cost in sorted_regions:
        pct = (cost / total_dynamodb * 100) if total_dynamodb > 0 else 0
        print(f"{region:<70} ${cost:>19,.2f} {pct:>14.2f}%")

    return usage_type_costs


def categorize_costs(usage_type_costs):
    """Categorize and analyze DynamoDB costs"""
    print("\n\n" + "=" * 120)
    print("DYNAMODB COST ANALYSIS BY CATEGORY")
    print("=" * 120)

    # Map usage types to categories
    categories = {
        'Storage': [
            'TimedStorage-ByteHrs',
            'APS3-TimedStorage-ByteHrs',
            'IA-TimedStorage-ByteHrs',
        ],
        'Read Capacity (RCU)': [
            'ReadCapacityUnit-Hrs',
            'APS3-ReadCapacityUnit-Hrs',
            'IA-ReadCapacityUnit-Hrs',
        ],
        'Write Capacity (WCU)': [
            'WriteCapacityUnit-Hrs',
            'APS3-WriteCapacityUnit-Hrs',
            'IA-WriteCapacityUnit-Hrs',
        ],
        'Replication (Global Tables)': [
            'ReplWriteCapacityUnit-Hrs',
            'APS3-ReplWriteCapacityUnit-Hrs',
            'IA-ReplWriteCapacityUnit-Hrs',
        ],
        'Backups & Recovery': [
            'USE1-TimedBackupStorage-ByteHrs',
            'USE1-TimedPITRStorage-ByteHrs',
            'APS3-TimedBackupStorage-ByteHrs',
        ],
    }

    total = Decimal('0')
    category_totals = {}

    for category, usage_types in categories.items():
        category_total = Decimal('0')
        print(f"\n{category.upper()}")
        print("-" * 120)

        for usage_type in usage_types:
            cost = usage_type_costs.get(usage_type, Decimal('0'))
            if cost > 0:
                category_total += cost
                total += cost
                print(f"  {usage_type:<68} ${cost:>19,.2f}")

        category_totals[category] = category_total
        if category_total > 0:
            print(f"  {'Subtotal':<68} ${category_total:>19,.2f}")

    print("\n" + "=" * 120)
    print(f"{'CATEGORY SUMMARY':^120}")
    print("=" * 120)
    print(f"{'Category':<70} {'Cost':>20} {'% of Total':>15}")
    print("-" * 120)

    sorted_categories = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
    for category, cost in sorted_categories:
        if cost > 0:
            pct = (cost / total * 100) if total > 0 else 0
            print(f"{category:<70} ${cost:>19,.2f} {pct:>14.2f}%")

    print("-" * 120)
    print(f"{'TOTAL':<70} ${total:>19,.2f} {'100.00%':>15}")

    return category_totals, total


def calculate_capacity_metrics(usage_type_costs):
    """Calculate actual capacity usage from CUR data"""
    print("\n\n" + "=" * 120)
    print("CAPACITY UTILIZATION METRICS")
    print("=" * 120)

    hours_in_sept = 720  # 30 days

    # US-EAST-1
    us_rcu_cost = usage_type_costs.get('ReadCapacityUnit-Hrs', Decimal('0'))
    us_wcu_cost = usage_type_costs.get('WriteCapacityUnit-Hrs', Decimal('0'))
    us_rcu_hours = us_rcu_cost / Decimal('0.00013') if us_rcu_cost > 0 else Decimal('0')
    us_wcu_hours = us_wcu_cost / Decimal('0.00065') if us_wcu_cost > 0 else Decimal('0')
    us_avg_rcu = us_rcu_hours / hours_in_sept if us_rcu_hours > 0 else Decimal('0')
    us_avg_wcu = us_wcu_hours / hours_in_sept if us_wcu_hours > 0 else Decimal('0')

    # AP-SOUTH-1
    ap_rcu_cost = usage_type_costs.get('APS3-ReadCapacityUnit-Hrs', Decimal('0'))
    ap_wcu_cost = usage_type_costs.get('APS3-WriteCapacityUnit-Hrs', Decimal('0'))
    ap_rcu_hours = ap_rcu_cost / Decimal('0.000148') if ap_rcu_cost > 0 else Decimal('0')
    ap_wcu_hours = ap_wcu_cost / Decimal('0.00074') if ap_wcu_cost > 0 else Decimal('0')
    ap_avg_rcu = ap_rcu_hours / hours_in_sept if ap_rcu_hours > 0 else Decimal('0')
    ap_avg_wcu = ap_wcu_hours / hours_in_sept if ap_wcu_hours > 0 else Decimal('0')

    # Replication
    us_repl_cost = usage_type_costs.get('ReplWriteCapacityUnit-Hrs', Decimal('0'))
    ap_repl_cost = usage_type_costs.get('APS3-ReplWriteCapacityUnit-Hrs', Decimal('0'))
    us_repl_wcu_hours = us_repl_cost / Decimal('0.00065') if us_repl_cost > 0 else Decimal('0')
    ap_repl_wcu_hours = ap_repl_cost / Decimal('0.00074') if ap_repl_cost > 0 else Decimal('0')
    us_avg_repl_wcu = us_repl_wcu_hours / hours_in_sept if us_repl_wcu_hours > 0 else Decimal('0')
    ap_avg_repl_wcu = ap_repl_wcu_hours / hours_in_sept if ap_repl_wcu_hours > 0 else Decimal('0')

    print(f"\n{'US-EAST-1':^120}")
    print("-" * 120)
    print(f"  Average RCU: {us_avg_rcu:>15,.0f} units")
    print(f"  Average WCU: {us_avg_wcu:>15,.0f} units")
    print(f"  Average Replication WCU: {us_avg_repl_wcu:>10,.0f} units")

    print(f"\n{'AP-SOUTH-1 (Mumbai)':^120}")
    print("-" * 120)
    print(f"  Average RCU: {ap_avg_rcu:>15,.0f} units")
    print(f"  Average WCU: {ap_avg_wcu:>15,.0f} units")
    print(f"  Average Replication WCU: {ap_avg_repl_wcu:>10,.0f} units")

    # Storage
    storage_cost = usage_type_costs.get('TimedStorage-ByteHrs', Decimal('0'))
    storage_gb = storage_cost / Decimal('0.25') if storage_cost > 0 else Decimal('0')

    backup_cost = usage_type_costs.get('USE1-TimedBackupStorage-ByteHrs', Decimal('0'))
    backup_gb = backup_cost / Decimal('0.10') if backup_cost > 0 else Decimal('0')

    print(f"\n{'STORAGE':^120}")
    print("-" * 120)
    print(f"  Estimated Data Storage: {storage_gb:>10,.0f} GB (after 25GB free tier per table)")
    print(f"  Estimated Backup Storage: {backup_gb:>8,.0f} GB")


def print_optimization_recommendations(category_totals, total_cost):
    """Print cost optimization recommendations"""
    print("\n\n" + "=" * 120)
    print("COST OPTIMIZATION RECOMMENDATIONS")
    print("=" * 120)

    sorted_categories = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)

    for category, cost in sorted_categories:
        if cost == 0:
            continue

        pct = (cost / total_cost * 100) if total_cost > 0 else 0

        print(f"\n{category.upper()} - ${cost:,.2f}/month ({pct:.1f}% of total)")
        print("-" * 120)

        if category == 'Storage':
            print("  • Review table retention policies - archive old data to S3 (~97% cheaper)")
            print("  • Consider DynamoDB Infrequent Access class for rarely-accessed data")
            print("  • Evaluate if all historical data is needed in tables")

        elif category == 'Read Capacity (RCU)' or category == 'Write Capacity (WCU)':
            print("  • Enable Auto Scaling if not already active")
            print("  • Review CloudWatch metrics to identify over-provisioned tables")
            print("  • Consider On-Demand billing for low/unpredictable traffic tables")
            print("  • Check if any high-capacity tables can be optimized")

        elif category == 'Replication (Global Tables)':
            print("  • Review which tables truly need cross-region replication")
            print("  • Consider application-level replication for less critical tables")
            print("  • Evaluate if multi-region availability is required for all replicated tables")

        elif category == 'Backups & Recovery':
            print("  • Review backup retention policies")
            print("  • Use Point-in-Time Recovery (PITR) only for critical tables")
            print("  • Consider AWS Backup lifecycle policies for long-term backup storage")


def main():
    cur_file = 'raw_cur/combined_cur.csv'

    # 1. Overall AWS costs
    dynamodb_total = analyze_overall_costs(cur_file)

    # 2. Detailed DynamoDB breakdown
    usage_type_costs = analyze_dynamodb_detailed(cur_file)

    # 3. Categorize costs
    category_totals, total_cost = categorize_costs(usage_type_costs)

    # 4. Calculate capacity metrics
    calculate_capacity_metrics(usage_type_costs)

    # 5. Optimization recommendations
    print_optimization_recommendations(category_totals, total_cost)

    print("\n" + "=" * 120)
    print("Analysis complete!")
    print("=" * 120)


if __name__ == '__main__':
    main()

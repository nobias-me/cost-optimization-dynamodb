#!/usr/bin/env python3
"""
DynamoDB Cost Estimation from Table Inventory
Analyzes current table configurations and estimates monthly costs
"""

import json
from pathlib import Path
from decimal import Decimal

# Pricing constants (per hour)
PRICING = {
    'us-east-1': {
        'RCU': Decimal('0.00013'),
        'WCU': Decimal('0.00065'),
        'storage': Decimal('0.25'),  # per GB-month
    },
    'ap-south-1': {
        'RCU': Decimal('0.000148'),  # Mumbai pricing
        'WCU': Decimal('0.00074'),
        'storage': Decimal('0.25'),
    }
}

HOURS_PER_MONTH = 730


def parse_table_file(filepath):
    """Parse a single table JSON file from raw_table_info/"""
    with open(filepath, 'r') as f:
        data = json.load(f)

    table = data.get('Table', {})

    # Extract basic info
    table_name = table.get('TableName', 'Unknown')

    # Determine region from filename
    filename = filepath.name
    if filename.startswith('ap-south-1_'):
        region = 'ap-south-1'
    elif filename.startswith('us-east-1_'):
        region = 'us-east-1'
    else:
        region = 'us-east-1'  # default

    # Billing mode
    billing_summary = table.get('BillingModeSummary', {})
    billing_mode = billing_summary.get('BillingMode', 'PROVISIONED')

    # Table size
    size_bytes = table.get('TableSizeBytes', 0)
    size_gb = Decimal(str(size_bytes)) / Decimal('1073741824')

    item_count = table.get('ItemCount', 0)

    # Provisioned throughput
    provisioned = table.get('ProvisionedThroughput', {})
    table_rcu = provisioned.get('ReadCapacityUnits', 0)
    table_wcu = provisioned.get('WriteCapacityUnits', 0)

    # GSI throughput
    gsi_rcu_total = 0
    gsi_wcu_total = 0
    gsi_count = 0
    gsi_details = []

    for gsi in table.get('GlobalSecondaryIndexes', []):
        gsi_count += 1
        gsi_name = gsi.get('IndexName', 'Unknown')
        gsi_prov = gsi.get('ProvisionedThroughput', {})
        gsi_rcu = gsi_prov.get('ReadCapacityUnits', 0)
        gsi_wcu = gsi_prov.get('WriteCapacityUnits', 0)
        gsi_rcu_total += gsi_rcu
        gsi_wcu_total += gsi_wcu

        gsi_details.append({
            'name': gsi_name,
            'rcu': gsi_rcu,
            'wcu': gsi_wcu,
        })

    # LSI count
    lsi_count = len(table.get('LocalSecondaryIndexes', []))

    # Check for replicas (Global Tables)
    replicas = table.get('Replicas', [])
    has_replication = len(replicas) > 0

    # Table class (Standard or Infrequent Access)
    table_class = table.get('TableClassSummary', {}).get('TableClass', 'STANDARD')

    return {
        'table_name': table_name,
        'region': region,
        'billing_mode': billing_mode,
        'table_class': table_class,
        'size_gb': size_gb,
        'item_count': item_count,
        'table_rcu': table_rcu,
        'table_wcu': table_wcu,
        'gsi_count': gsi_count,
        'gsi_rcu': gsi_rcu_total,
        'gsi_wcu': gsi_wcu_total,
        'gsi_details': gsi_details,
        'lsi_count': lsi_count,
        'has_replication': has_replication,
        'replica_count': len(replicas),
    }


def estimate_table_cost(table_info):
    """Estimate monthly cost for a table"""

    region = table_info['region']
    billing_mode = table_info['billing_mode']

    if billing_mode == 'PAY_PER_REQUEST':
        # On-demand - we can't estimate without request metrics
        return {
            'rcu_cost': Decimal('0'),
            'wcu_cost': Decimal('0'),
            'capacity_cost': Decimal('0'),
            'storage_cost': Decimal('0'),
            'total': Decimal('0'),
            'note': 'On-Demand'
        }

    # Provisioned mode
    pricing = PRICING[region]

    # Capacity cost
    total_rcu = table_info['table_rcu'] + table_info['gsi_rcu']
    total_wcu = table_info['table_wcu'] + table_info['gsi_wcu']

    rcu_cost = Decimal(str(total_rcu)) * pricing['RCU'] * HOURS_PER_MONTH
    wcu_cost = Decimal(str(total_wcu)) * pricing['WCU'] * HOURS_PER_MONTH
    capacity_cost = rcu_cost + wcu_cost

    # Storage cost (first 25GB free per table)
    storage_gb_charged = max(Decimal('0'), table_info['size_gb'] - Decimal('25'))
    storage_cost = storage_gb_charged * pricing['storage']

    total_cost = capacity_cost + storage_cost

    return {
        'rcu_cost': rcu_cost,
        'wcu_cost': wcu_cost,
        'capacity_cost': capacity_cost,
        'storage_cost': storage_cost,
        'total': total_cost,
        'note': 'Provisioned'
    }


def main():
    print("=" * 140)
    print("DYNAMODB COST ESTIMATION FROM TABLE INVENTORY")
    print("=" * 140)

    # Load all table files
    table_info_dir = Path('raw_table_info')
    table_files = list(table_info_dir.glob('*.json'))

    print(f"\nFound {len(table_files)} table files in raw_table_info/")
    print("Processing...\n")

    # Parse all tables
    tables = []
    for filepath in table_files:
        try:
            info = parse_table_file(filepath)
            tables.append(info)
        except Exception as e:
            print(f"Error parsing {filepath.name}: {e}")

    # Calculate costs
    table_costs = []
    total_estimated_cost = Decimal('0')

    provisioned_count = 0
    on_demand_count = 0

    # Aggregate by region
    region_totals = {
        'us-east-1': {
            'tables': 0,
            'rcu': 0,
            'wcu': 0,
            'gsi_rcu': 0,
            'gsi_wcu': 0,
            'storage_gb': Decimal('0'),
            'cost': Decimal('0'),
            'capacity_cost': Decimal('0'),
            'storage_cost': Decimal('0')
        },
        'ap-south-1': {
            'tables': 0,
            'rcu': 0,
            'wcu': 0,
            'gsi_rcu': 0,
            'gsi_wcu': 0,
            'storage_gb': Decimal('0'),
            'cost': Decimal('0'),
            'capacity_cost': Decimal('0'),
            'storage_cost': Decimal('0')
        },
    }

    total_capacity_cost = Decimal('0')
    total_storage_cost = Decimal('0')

    for table in tables:
        cost_breakdown = estimate_table_cost(table)

        region = table['region']
        region_totals[region]['tables'] += 1

        if table['billing_mode'] == 'PROVISIONED':
            provisioned_count += 1
            total_estimated_cost += cost_breakdown['total']
            total_capacity_cost += cost_breakdown.get('capacity_cost', Decimal('0'))
            total_storage_cost += cost_breakdown.get('storage_cost', Decimal('0'))

            # Aggregate region stats
            region_totals[region]['rcu'] += table['table_rcu']
            region_totals[region]['wcu'] += table['table_wcu']
            region_totals[region]['gsi_rcu'] += table['gsi_rcu']
            region_totals[region]['gsi_wcu'] += table['gsi_wcu']
            region_totals[region]['storage_gb'] += table['size_gb']
            region_totals[region]['cost'] += cost_breakdown['total']
            region_totals[region]['capacity_cost'] += cost_breakdown.get('capacity_cost', Decimal('0'))
            region_totals[region]['storage_cost'] += cost_breakdown.get('storage_cost', Decimal('0'))
        else:
            on_demand_count += 1
            region_totals[region]['storage_gb'] += table['size_gb']

        table_costs.append({
            'table': table,
            'cost_breakdown': cost_breakdown
        })

    # Sort by cost
    table_costs.sort(key=lambda x: x['cost_breakdown']['total'], reverse=True)

    # Print top tables
    print("=" * 140)
    print("TOP 25 TABLES BY ESTIMATED COST")
    print("=" * 140)
    print(f"{'Table Name':<45} {'Region':<12} {'Mode':<12} {'RCU':>6} {'WCU':>6} {'Size(GB)':>10} {'Est.Cost':>15}")
    print("-" * 140)

    for item in table_costs[:25]:
        table = item['table']
        cost = item['cost_breakdown']

        total_rcu = table['table_rcu'] + table['gsi_rcu']
        total_wcu = table['table_wcu'] + table['gsi_wcu']

        mode = 'On-Demand' if table['billing_mode'] == 'PAY_PER_REQUEST' else 'Provisioned'

        print(f"{table['table_name']:<45} {table['region']:<12} {mode:<12} "
              f"{total_rcu:>6} {total_wcu:>6} {table['size_gb']:>10.2f} ${cost['total']:>14.2f}")

    # High capacity tables
    print("\n" + "=" * 140)
    print("HIGH CAPACITY TABLES (>100 RCU or WCU)")
    print("=" * 140)
    print(f"{'Table Name':<45} {'Region':<12} {'Table RCU':>10} {'Table WCU':>10} {'GSI RCU':>10} {'GSI WCU':>10} {'Total Cost':>15}")
    print("-" * 140)

    high_capacity_tables = [
        item for item in table_costs
        if (item['table']['table_rcu'] + item['table']['gsi_rcu'] > 100 or
            item['table']['table_wcu'] + item['table']['gsi_wcu'] > 100) and
        item['table']['billing_mode'] == 'PROVISIONED'
    ]

    for item in high_capacity_tables:
        table = item['table']
        cost = item['cost_breakdown']

        print(f"{table['table_name']:<45} {table['region']:<12} "
              f"{table['table_rcu']:>10} {table['table_wcu']:>10} "
              f"{table['gsi_rcu']:>10} {table['gsi_wcu']:>10} ${cost['total']:>14.2f}")

    # Large tables
    print("\n" + "=" * 140)
    print("LARGE TABLES BY STORAGE (>10 GB)")
    print("=" * 140)
    print(f"{'Table Name':<45} {'Region':<12} {'Mode':<12} {'Size (GB)':>12} {'Items':>15} {'Storage Cost':>15}")
    print("-" * 140)

    large_tables = sorted(
        [item for item in table_costs if item['table']['size_gb'] > 10],
        key=lambda x: x['table']['size_gb'],
        reverse=True
    )

    for item in large_tables:
        table = item['table']
        cost = item['cost_breakdown']
        mode = 'On-Demand' if table['billing_mode'] == 'PAY_PER_REQUEST' else 'Provisioned'

        print(f"{table['table_name']:<45} {table['region']:<12} {mode:<12} "
              f"{table['size_gb']:>12.2f} {table['item_count']:>15,} ${cost['storage_cost']:>14.2f}")

    # Regional summary
    print("\n" + "=" * 140)
    print("ESTIMATED COSTS BY REGION")
    print("=" * 140)

    for region, totals in region_totals.items():
        if totals['tables'] == 0:
            continue

        print(f"\n{region.upper()}:")
        print(f"  Tables: {totals['tables']}")
        print(f"  Total RCU (Table): {totals['rcu']}")
        print(f"  Total WCU (Table): {totals['wcu']}")
        print(f"  Total RCU (GSI): {totals['gsi_rcu']}")
        print(f"  Total WCU (GSI): {totals['gsi_wcu']}")
        print(f"  Total Storage: {totals['storage_gb']:.2f} GB")
        print(f"  Capacity Cost: ${totals['capacity_cost']:.2f}/month")
        print(f"  Storage Cost: ${totals['storage_cost']:.2f}/month")
        print(f"  Total Cost: ${totals['cost']:.2f}/month")

    # Overall summary
    print("\n" + "=" * 140)
    print("OVERALL SUMMARY")
    print("=" * 140)
    print(f"Total Tables: {len(tables)}")
    print(f"  - Provisioned: {provisioned_count}")
    print(f"  - On-Demand: {on_demand_count}")
    print(f"\nEstimated Monthly Costs (Provisioned Tables Only):")
    print(f"  - Capacity (RCU + WCU): ${total_capacity_cost:,.2f}")
    print(f"  - Storage: ${total_storage_cost:,.2f}")
    print(f"  - TOTAL: ${total_estimated_cost:,.2f}")

    print("\n" + "=" * 140)
    print("KEY INSIGHTS & OPTIMIZATION OPPORTUNITIES")
    print("=" * 140)

    # Find inefficient tables
    print("\n1. POTENTIALLY OVER-PROVISIONED TABLES")
    print("   Tables with very high capacity relative to data size:")
    print("-" * 140)

    for item in table_costs:
        table = item['table']
        if table['billing_mode'] != 'PROVISIONED':
            continue

        total_capacity = table['table_rcu'] + table['table_wcu'] + table['gsi_rcu'] + table['gsi_wcu']
        size_gb = table['size_gb']

        # Flag tables with >100 capacity units but <1GB of data
        if total_capacity > 100 and size_gb < 1:
            cost = item['cost_breakdown']['total']
            print(f"   • {table['table_name']} ({table['region']}): "
                  f"{total_capacity} total capacity units, {size_gb:.2f} GB → ${cost:.2f}/month")

    print("\n2. CONSIDER ON-DEMAND MODE FOR:")
    print("   Small provisioned tables with low capacity:")
    print("-" * 140)

    small_provisioned = [
        item for item in table_costs
        if item['table']['billing_mode'] == 'PROVISIONED' and
        (item['table']['table_rcu'] + item['table']['table_wcu'] +
         item['table']['gsi_rcu'] + item['table']['gsi_wcu']) < 20
    ]

    for item in small_provisioned[:10]:
        table = item['table']
        total_capacity = table['table_rcu'] + table['table_wcu'] + table['gsi_rcu'] + table['gsi_wcu']
        cost = item['cost_breakdown']['total']
        print(f"   • {table['table_name']} ({table['region']}): "
              f"{total_capacity} capacity units → ${cost:.2f}/month")

    print("\n" + "=" * 140)
    print("NOTES:")
    print("=" * 140)
    print("• This estimate includes ONLY storage and provisioned capacity costs")
    print("• Does NOT include: replication, backups, on-demand requests, streams, exports")
    print("• Storage costs assume current table sizes (actual costs depend on September average)")
    print("• On-demand tables show $0.00 (requires request metrics to estimate)")
    print(f"• {on_demand_count} on-demand tables found - actual costs depend on request volume")
    print("• Compare with CUR data analysis for complete picture including replication & backups")

    print("\n" + "=" * 140)


if __name__ == '__main__':
    main()

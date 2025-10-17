#!/usr/bin/env python3
"""
DynamoDB Backup Cost Analysis
Analyzes backup configurations and costs from raw_backup_info/
"""

import json
from pathlib import Path
from datetime import datetime
from decimal import Decimal

# Pricing constants
BACKUP_STORAGE_COST_PER_GB = Decimal('0.10')  # On-demand backups: $0.10 per GB-month
PITR_STORAGE_COST_PER_GB = Decimal('0.20')    # PITR: $0.20 per GB-month

def parse_backup_list(region):
    """Parse the backup list JSON for a region"""
    backup_info_dir = Path('raw_backup_info')
    backup_file = backup_info_dir / f'{region}_backups_list.json'

    if not backup_file.exists():
        return []

    with open(backup_file, 'r') as f:
        data = json.load(f)

    backups = []
    for backup in data.get('BackupSummaries', []):
        table_name = backup.get('TableName', 'Unknown')
        backup_arn = backup.get('BackupArn', '')
        backup_name = backup.get('BackupName', '')
        creation_date = backup.get('BackupCreationDateTime', '')
        size_bytes = backup.get('BackupSizeBytes', 0)
        size_gb = Decimal(str(size_bytes)) / Decimal('1073741824')
        status = backup.get('BackupStatus', 'UNKNOWN')

        # Calculate monthly cost
        monthly_cost = size_gb * BACKUP_STORAGE_COST_PER_GB

        backups.append({
            'region': region,
            'table_name': table_name,
            'backup_name': backup_name,
            'backup_arn': backup_arn,
            'creation_date': creation_date,
            'size_gb': size_gb,
            'size_bytes': size_bytes,
            'status': status,
            'monthly_cost': monthly_cost
        })

    return backups


def parse_pitr_status(region):
    """Parse PITR status for all tables in a region"""
    backup_info_dir = Path('raw_backup_info')
    pitr_files = list(backup_info_dir.glob(f'{region}_*_pitr.json'))

    pitr_enabled = []

    for pitr_file in pitr_files:
        # Extract table name from filename
        filename = pitr_file.name
        table_name = filename.replace(f'{region}_', '').replace('_pitr.json', '')

        with open(pitr_file, 'r') as f:
            data = json.load(f)

        pitr_desc = data.get('ContinuousBackupsDescription', {}).get('PointInTimeRecoveryDescription', {})
        pitr_status = pitr_desc.get('PointInTimeRecoveryStatus', 'DISABLED')

        if pitr_status == 'ENABLED':
            earliest_time = pitr_desc.get('EarliestRestorableDateTime', 'Unknown')
            latest_time = pitr_desc.get('LatestRestorableDateTime', 'Unknown')

            pitr_enabled.append({
                'region': region,
                'table_name': table_name,
                'earliest_restorable': earliest_time,
                'latest_restorable': latest_time
            })

    return pitr_enabled


def main():
    print("=" * 140)
    print("DYNAMODB BACKUP COST ANALYSIS")
    print("=" * 140)

    regions = ['us-east-1', 'ap-south-1']

    # Collect all backups
    all_backups = []
    for region in regions:
        backups = parse_backup_list(region)
        all_backups.extend(backups)

    # Sort by creation date (newest first)
    all_backups.sort(key=lambda x: x['creation_date'], reverse=True)

    # Calculate totals
    total_size_gb = sum(b['size_gb'] for b in all_backups)
    total_cost = sum(b['monthly_cost'] for b in all_backups)

    # Print on-demand backups
    print("\nON-DEMAND BACKUPS")
    print("=" * 140)
    print(f"{'Table Name':<35} {'Creation Date':<30} {'Size (GB)':>12} {'Monthly Cost':>15} {'Region':<15}")
    print("-" * 140)

    for backup in all_backups:
        # Parse and format date
        try:
            dt = datetime.fromisoformat(backup['creation_date'].replace('Z', '+00:00'))
            date_str = dt.strftime('%Y-%m-%d %H:%M')
        except:
            date_str = backup['creation_date'][:19]

        print(f"{backup['table_name']:<35} {date_str:<30} {backup['size_gb']:>12,.2f} "
              f"${backup['monthly_cost']:>14,.2f} {backup['region']:<15}")

    print("-" * 140)
    print(f"{'TOTAL (' + str(len(all_backups)) + ' backups)':<35} {'':<30} {total_size_gb:>12,.2f} "
          f"${total_cost:>14,.2f}")

    # Breakdown by table
    print("\n" + "=" * 140)
    print("BACKUP COSTS BY TABLE")
    print("=" * 140)
    print(f"{'Table Name':<45} {'# Backups':>12} {'Total Size (GB)':>18} {'Monthly Cost':>15}")
    print("-" * 140)

    table_summary = {}
    for backup in all_backups:
        table_name = backup['table_name']
        if table_name not in table_summary:
            table_summary[table_name] = {
                'count': 0,
                'size_gb': Decimal('0'),
                'cost': Decimal('0')
            }
        table_summary[table_name]['count'] += 1
        table_summary[table_name]['size_gb'] += backup['size_gb']
        table_summary[table_name]['cost'] += backup['monthly_cost']

    sorted_tables = sorted(table_summary.items(), key=lambda x: x[1]['cost'], reverse=True)
    for table_name, stats in sorted_tables:
        print(f"{table_name:<45} {stats['count']:>12} {stats['size_gb']:>18,.2f} ${stats['cost']:>14,.2f}")

    # Old backups analysis
    print("\n" + "=" * 140)
    print("BACKUP AGE ANALYSIS")
    print("=" * 140)

    now = datetime.now()
    age_buckets = {
        '< 30 days': [],
        '30-90 days': [],
        '90-180 days': [],
        '180-365 days': [],
        '1-2 years': [],
        '2+ years': []
    }

    for backup in all_backups:
        try:
            dt = datetime.fromisoformat(backup['creation_date'].replace('Z', '+00:00'))
            # Make dt timezone-naive for comparison
            dt = dt.replace(tzinfo=None)
            age_days = (now - dt).days

            if age_days < 30:
                age_buckets['< 30 days'].append(backup)
            elif age_days < 90:
                age_buckets['30-90 days'].append(backup)
            elif age_days < 180:
                age_buckets['90-180 days'].append(backup)
            elif age_days < 365:
                age_buckets['180-365 days'].append(backup)
            elif age_days < 730:
                age_buckets['1-2 years'].append(backup)
            else:
                age_buckets['2+ years'].append(backup)
        except:
            age_buckets['2+ years'].append(backup)

    print(f"{'Age':<20} {'# Backups':>12} {'Total Size (GB)':>18} {'Monthly Cost':>15}")
    print("-" * 140)

    for age_range, backups in age_buckets.items():
        if backups:
            count = len(backups)
            size = sum(b['size_gb'] for b in backups)
            cost = sum(b['monthly_cost'] for b in backups)
            print(f"{age_range:<20} {count:>12} {size:>18,.2f} ${cost:>14,.2f}")

    # PITR analysis
    print("\n" + "=" * 140)
    print("POINT-IN-TIME RECOVERY (PITR) STATUS")
    print("=" * 140)

    all_pitr = []
    for region in regions:
        pitr_tables = parse_pitr_status(region)
        all_pitr.extend(pitr_tables)

    if all_pitr:
        print(f"{'Table Name':<45} {'Region':<15} {'Earliest Restore':<30}")
        print("-" * 140)

        for pitr in sorted(all_pitr, key=lambda x: x['table_name']):
            # Format date if possible
            try:
                dt = datetime.fromisoformat(pitr['earliest_restorable'].replace('Z', '+00:00'))
                earliest_str = dt.strftime('%Y-%m-%d %H:%M')
            except:
                earliest_str = str(pitr['earliest_restorable'])[:19]

            print(f"{pitr['table_name']:<45} {pitr['region']:<15} {earliest_str:<30}")

        print(f"\nTotal tables with PITR enabled: {len(all_pitr)}")
        print(f"PITR cost: ~$0.20/GB-month (depends on table size and change rate)")
    else:
        print("No tables have PITR enabled")

    # Summary and recommendations
    print("\n" + "=" * 140)
    print("SUMMARY & RECOMMENDATIONS")
    print("=" * 140)

    print(f"\nTotal on-demand backup cost: ${total_cost:,.2f}/month")
    print(f"Total backup storage: {total_size_gb:,.2f} GB")
    print(f"Number of backups: {len(all_backups)}")

    old_backups = age_buckets['1-2 years'] + age_buckets['2+ years']
    if old_backups:
        old_cost = sum(b['monthly_cost'] for b in old_backups)
        old_size = sum(b['size_gb'] for b in old_backups)
        print(f"\nOld backups (>1 year): {len(old_backups)} backups, {old_size:,.2f} GB, ${old_cost:,.2f}/month")
        print(f"Potential savings by deleting old backups: ${old_cost:,.2f}/month")

    if len(all_backups) > 0:
        print("\nRecommendations:")
        print("1. Review backup retention policy - do you need backups from 2020-2022?")
        print("2. Delete old backups that are no longer needed")
        print("3. Set up AWS Backup with lifecycle policies to auto-delete old backups")
        print("4. Consider using PITR instead of on-demand backups for active tables")

        print("\nTo delete a backup:")
        print("  aws dynamodb delete-backup --backup-arn <backup-arn> --region <region>")

    print("\n" + "=" * 140)


if __name__ == '__main__':
    main()

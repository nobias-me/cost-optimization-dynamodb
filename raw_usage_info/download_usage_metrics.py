#!/usr/bin/env python3
"""
Download hourly RCU/WCU usage metrics for DynamoDB tables from CloudWatch.
This script fetches consumed and provisioned capacity metrics for September.
"""

import boto3
import json
from datetime import datetime, timedelta
from pathlib import Path

# Configuration
OUTPUT_DIR = Path(".")
START_DATE = datetime(2024, 9, 1)
END_DATE = datetime(2024, 9, 30, 23, 59, 59)
PERIOD = 3600  # 1 hour in seconds (changed from 86400 for daily)

def get_all_table_names(region):
    """Get list of all DynamoDB tables in the specified region."""
    dynamodb = boto3.client('dynamodb', region_name=region)
    tables = []
    paginator = dynamodb.get_paginator('list_tables')

    for page in paginator.paginate():
        tables.extend(page['TableNames'])

    return tables

def download_table_metrics(table_name, region):
    """Download RCU/WCU metrics for a specific table in the specified region."""
    cloudwatch = boto3.client('cloudwatch', region_name=region)

    metrics_to_fetch = [
        {
            'name': 'ConsumedReadCapacityUnits',
            'stat': 'Sum',
            'file_suffix': 'consumed_rcu'
        },
        {
            'name': 'ConsumedWriteCapacityUnits',
            'stat': 'Sum',
            'file_suffix': 'consumed_wcu'
        },
        {
            'name': 'ProvisionedReadCapacityUnits',
            'stat': 'Average',
            'file_suffix': 'provisioned_rcu'
        },
        {
            'name': 'ProvisionedWriteCapacityUnits',
            'stat': 'Average',
            'file_suffix': 'provisioned_wcu'
        }
    ]

    results = {}

    for metric_info in metrics_to_fetch:
        print(f"  Fetching {metric_info['name']} for {table_name}...")

        response = cloudwatch.get_metric_statistics(
            Namespace='AWS/DynamoDB',
            MetricName=metric_info['name'],
            Dimensions=[
                {
                    'Name': 'TableName',
                    'Value': table_name
                }
            ],
            StartTime=START_DATE,
            EndTime=END_DATE,
            Period=PERIOD,
            Statistics=[metric_info['stat']]
        )

        # Sort datapoints by timestamp
        datapoints = sorted(response['Datapoints'], key=lambda x: x['Timestamp'])

        # Format for easier analysis
        formatted_data = [
            {
                'timestamp': dp['Timestamp'].isoformat(),
                'value': dp[metric_info['stat']]
            }
            for dp in datapoints
        ]

        results[metric_info['file_suffix']] = formatted_data

        # Save individual metric file with region prefix
        output_file = OUTPUT_DIR / f"{region}_{table_name}_{metric_info['file_suffix']}.json"
        with open(output_file, 'w') as f:
            json.dump(formatted_data, f, indent=2)

    # Save combined file for the table with region prefix
    combined_file = OUTPUT_DIR / f"{region}_{table_name}_usage.json"
    with open(combined_file, 'w') as f:
        json.dump(results, f, indent=2)

    return results

def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    print(f"Downloading DynamoDB usage metrics from {START_DATE.date()} to {END_DATE.date()}...")

    regions = ['us-east-1', 'ap-south-1']
    all_summary = {}

    for region in regions:
        print(f"\n{'=' * 80}")
        print(f"Processing region: {region}")
        print(f"{'=' * 80}")

        # Get all tables in this region
        print(f"\nFetching list of DynamoDB tables in {region}...")
        tables = get_all_table_names(region)
        print(f"Found {len(tables)} tables in {region}")

        # Download metrics for each table
        for i, table_name in enumerate(tables, 1):
            print(f"\n[{i}/{len(tables)}] Processing {table_name} in {region}...")
            try:
                metrics = download_table_metrics(table_name, region)
                all_summary[f"{region}_{table_name}"] = {
                    'region': region,
                    'table': table_name,
                    'status': 'success',
                    'metrics_count': {k: len(v) for k, v in metrics.items()}
                }
            except Exception as e:
                print(f"  Error: {e}")
                all_summary[f"{region}_{table_name}"] = {
                    'region': region,
                    'table': table_name,
                    'status': 'error',
                    'error': str(e)
                }

    # Save summary
    summary_file = OUTPUT_DIR / "download_summary.json"
    with open(summary_file, 'w') as f:
        json.dump(all_summary, f, indent=2)

    print(f"\n{'=' * 80}")
    print(f"✓ Download complete. Results saved to {OUTPUT_DIR}/")
    print(f"  Summary: {summary_file}")

    # Print quick stats
    success_count = sum(1 for s in all_summary.values() if s['status'] == 'success')
    print(f"\nSuccessfully downloaded metrics for {success_count}/{len(all_summary)} tables across all regions")

    for region in regions:
        region_tables = [k for k in all_summary.keys() if k.startswith(f"{region}_")]
        region_success = sum(1 for k in region_tables if all_summary[k]['status'] == 'success')
        print(f"  {region}: {region_success}/{len(region_tables)} tables")

if __name__ == "__main__":
    main()

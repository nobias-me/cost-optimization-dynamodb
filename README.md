# DynamoDB Cost Optimization Analysis

This directory contains tools for analyzing AWS DynamoDB costs and identifying optimization opportunities.

## Directory Structure

```
.
├── analyze_costs_from_cur.py          # Analyzes actual costs from AWS Cost and Usage Report
├── analyze_costs_from_inventory.py    # Estimates costs from current table configurations
├── raw_cur/                           # AWS Cost and Usage Report data
│   ├── ner-*.csv.gz                   # Raw CUR files from S3
│   ├── combined_cur.csv               # Combined CUR data
│   └── sample_header.csv              # CSV header reference
├── raw_table_info/                    # DynamoDB table configurations
│   ├── collect_table_info.sh          # Script to fetch table details via AWS CLI
│   └── *.json                         # describe-table output for each table
├── raw_inventory/                     # DynamoDB inventory data
│   ├── get_table_details.sh           # Script to generate inventory JSON
│   ├── parse_dynamodb_raw.py          # Clean up inventory JSON
│   └── dynamodb_inventory*.json       # Table inventory files
├── raw_costs/                         # Additional cost data
│   └── costs.csv                      # Cost summary data
├── raw_backup_info/                   # DynamoDB backup configurations
│   ├── collect_backup_info.sh         # Script to fetch backup and PITR info
│   ├── *_pitr.json                    # Point-in-time recovery status per table
│   └── *_backups_list.json            # List of on-demand backups per region
├── raw_usage_info/                    # DynamoDB usage metrics from CloudWatch
│   ├── download_usage_metrics.py      # Script to fetch hourly RCU/WCU metrics
│   └── *_usage.json                   # Combined usage data per table
└── output/                            # Analysis results
    ├── costs_from_cur.txt             # Actual cost analysis from billing data
    ├── costs_from_inventory.txt       # Cost estimates from current configuration
    ├── usage_analysis.json            # Detailed usage analysis per table
    └── usage_analysis_summary.txt     # Usage optimization recommendations
```

## Usage

### Analyze Actual Costs (from billing data)

```bash
python3 analyze_costs_from_cur.py > output/costs_from_cur.txt
```

Analyzes the September 2025 CUR data to show:
- Total AWS costs by service and region
- Detailed DynamoDB cost breakdown by usage type
- Cost categorization (storage, capacity, replication, backups)
- Actual capacity utilization metrics
- Optimization recommendations

### Estimate Current Costs (from table configuration)

```bash
python3 analyze_costs_from_inventory.py > output/costs_from_inventory.txt
```

Analyzes current table configurations to show:
- Cost estimates based on provisioned capacity
- Top tables by estimated cost
- High-capacity and large tables
- Regional cost breakdown
- Over-provisioned tables and optimization opportunities

### Analyze Usage Patterns (from CloudWatch metrics)

```bash
python3 analyze_costs_from_usage_info.py
```

Analyzes actual usage metrics from CloudWatch to identify:
- **On-demand tables** that might benefit from provisioned capacity (high consistent usage)
- **Provisioned tables** that are over-provisioned (low utilization)
- **Provisioned tables** with very low usage that should switch to on-demand
- Detailed utilization percentages and cost savings opportunities
- Recommended capacity adjustments with monthly savings estimates

This analysis compares provisioned capacity against actual consumption patterns to find optimization opportunities that aren't visible from configuration data alone.

## Collecting Raw Data

### Refresh CUR Data

1. Download latest CUR files from S3 to `raw_cur/`
2. Combine if needed: `cat ner-*.csv > combined_cur.csv`

### Refresh Table Inventory

```bash
cd raw_table_info
./collect_table_info.sh
```

This fetches current table configurations using `aws dynamodb describe-table` for all tables in us-east-1 and ap-south-1.

### Generate Inventory JSON

```bash
cd raw_inventory
./get_table_details.sh
python3 parse_dynamodb_raw.py
```

### Refresh Backup Information

```bash
cd raw_backup_info
./collect_backup_info.sh
```

This fetches:
- Point-in-time recovery (PITR) status for each table
- List of all on-demand backups with creation dates and sizes

### Download Usage Metrics

```bash
cd raw_usage_info
python3 download_usage_metrics.py
```

This downloads hourly CloudWatch metrics for September 2024:
- Consumed Read/Write Capacity Units (RCU/WCU)
- Provisioned Read/Write Capacity Units
- Data from both us-east-1 and ap-south-1 regions
- Creates individual metric files and combined usage files per table

## Key Insights

The analysis scripts help identify:

- **Over-provisioned tables**: High capacity relative to data size or actual usage patterns
- **Storage optimization**: Large tables that could benefit from archival to S3
- **On-demand candidates**: Low-traffic tables better suited for pay-per-request billing
- **Provisioned capacity candidates**: On-demand tables with consistent high usage
- **Utilization patterns**: Actual RCU/WCU consumption vs. provisioned capacity
- **Replication costs**: Tables with global replication that may not need it
- **Backup costs**: Expensive backup storage that could be optimized

## Optimization Actions Taken

### October 2024 - Billing Mode Optimization

**Migrated 80 tables to on-demand billing** using the `switch_to_ondemand.sh` script:
- 63 provisioned tables with very low usage
- 7 over-provisioned tables where on-demand is more cost-effective
- 10 unused tables (no CloudWatch metrics) with wasted provisioned capacity

**Excluded from migration:**
- RawFinanceArticlesIndiaTest - kept provisioned (157 WCU) due to high burst usage (428 WCU peak)
  - On-demand would cost $45.49/month MORE due to 95.5M writes/month

**Results:**
- ✅ **Monthly savings: $384.90**
- ✅ **Annual savings: $4,618.74**

### October 2024 - Backup Cleanup

**Deleted 27 old backups** using the `delete_old_backups.sh` script:
- Removed all backups from 2020-2022 (2+ years old)
- Kept only the most recent FinanceArticles backup (2021-06-17, 73.54 GB)

**Results:**
- ✅ **Storage freed: 480.98 GB**
- ✅ **Monthly savings: $48.10**
- ✅ **Annual savings: $577.17**
- Reduced backup cost from $55.45/month to $7.35/month

### Total Cost Savings

- **Combined monthly savings: $433.00**
- **Combined annual savings: $5,195.91**

## Notes

- CUR analysis shows actual historical costs (September 2025)
- Inventory analysis shows estimated costs based on current provisioning
- Inventory estimates exclude replication, backups, on-demand requests, and streams
- Usage analysis provides detailed utilization metrics from CloudWatch (September 2024)
- Compare all three analyses to get a complete picture:
  - **CUR**: What you actually paid
  - **Inventory**: What you're configured to pay based on current settings
  - **Usage**: How efficiently you're using your provisioned capacity

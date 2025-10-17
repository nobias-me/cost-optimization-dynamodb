#!/bin/bash

# Script to collect DynamoDB backup information
# Creates JSON files for PITR status and lists all on-demand backups

OUTPUT_DIR="$(dirname "$0")"
REGIONS=("us-east-1" "ap-south-1")

echo "Collecting DynamoDB backup information..."
echo ""

# Collect PITR status for each table
for region in "${REGIONS[@]}"; do
    echo "=== Processing $region ==="

    # Get list of tables
    tables=$(aws dynamodb list-tables --region "$region" --output text --query 'TableNames[]')

    for table in $tables; do
        echo "  Fetching PITR status: $table"

        # Get continuous backup description
        aws dynamodb describe-continuous-backups \
            --table-name "$table" \
            --region "$region" \
            --output json > "$OUTPUT_DIR/${region}_${table}_pitr.json" 2>/dev/null

        if [ $? -ne 0 ]; then
            echo "    ✗ Failed to fetch PITR status for $table"
            rm -f "$OUTPUT_DIR/${region}_${table}_pitr.json"
        fi
    done

    echo ""
done

# Collect all on-demand backups
echo "=== Collecting On-Demand Backups ==="
for region in "${REGIONS[@]}"; do
    echo "  Listing backups in $region..."

    aws dynamodb list-backups \
        --region "$region" \
        --output json > "$OUTPUT_DIR/${region}_backups_list.json" 2>/dev/null

    if [ $? -eq 0 ]; then
        count=$(jq '.BackupSummaries | length' "$OUTPUT_DIR/${region}_backups_list.json")
        echo "    ✓ Found $count backups"
    else
        echo "    ✗ Failed to list backups"
        rm -f "$OUTPUT_DIR/${region}_backups_list.json"
    fi
done

echo ""
echo "=========================================="
echo "Backup information collection complete!"
echo "=========================================="
echo "Files saved in: $OUTPUT_DIR/"
echo ""

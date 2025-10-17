#!/bin/bash

# Script to collect DynamoDB table information
# Creates one JSON file per table in the table_info directory

OUTPUT_DIR="table_info"
mkdir -p "$OUTPUT_DIR"

echo "Collecting DynamoDB table information..."
echo ""

# Function to get and save table details
get_table_details() {
    local table=$1
    local region=$2
    local output_file="$OUTPUT_DIR/${region}_${table}.json"

    echo "Fetching: $region / $table"

    aws dynamodb describe-table \
        --table-name "$table" \
        --region "$region" \
        --output json > "$output_file" 2>/dev/null

    if [ $? -eq 0 ]; then
        echo "  ✓ Saved to $output_file"
        return 0
    else
        echo "  ✗ Failed to fetch $table"
        rm -f "$output_file"
        return 1
    fi
}

# Process us-east-1 tables
echo "=== Processing us-east-1 tables ==="
us_east_count=0
us_east_success=0

for table in $(aws dynamodb list-tables --region us-east-1 --output text --query 'TableNames[]'); do
    ((us_east_count++))
    if get_table_details "$table" "us-east-1"; then
        ((us_east_success++))
    fi
done

echo ""
echo "us-east-1: $us_east_success / $us_east_count tables collected"
echo ""

# Process ap-south-1 tables
echo "=== Processing ap-south-1 tables ==="
ap_south_count=0
ap_south_success=0

for table in $(aws dynamodb list-tables --region ap-south-1 --output text --query 'TableNames[]'); do
    ((ap_south_count++))
    if get_table_details "$table" "ap-south-1"; then
        ((ap_south_success++))
    fi
done

echo ""
echo "ap-south-1: $ap_south_success / $ap_south_count tables collected"
echo ""

# Summary
total_count=$((us_east_count + ap_south_count))
total_success=$((us_east_success + ap_south_success))

echo "=========================================="
echo "SUMMARY"
echo "=========================================="
echo "Total tables found: $total_count"
echo "Successfully collected: $total_success"
echo "Failed: $((total_count - total_success))"
echo ""
echo "Files saved in: $OUTPUT_DIR/"

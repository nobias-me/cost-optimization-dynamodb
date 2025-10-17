#!/bin/bash

echo "Fetching DynamoDB table details..."
echo ""

# Function to get table details
get_table_info() {
    local table=$1
    local region=$2

    aws dynamodb describe-table --table-name "$table" --region "$region" \
        --query 'Table.{TableName:TableName,BillingMode:BillingModeSummary.BillingMode,SizeBytes:TableSizeBytes,ItemCount:ItemCount,RCU:ProvisionedThroughput.ReadCapacityUnits,WCU:ProvisionedThroughput.WriteCapacityUnits,GSICount:length(GlobalSecondaryIndexes)}' \
        --output json 2>/dev/null
}

# Get all tables from us-east-1
echo "=== US-EAST-1 TABLES ===" > dynamodb_inventory.json
echo "[" >> dynamodb_inventory.json

first=true
for table in $(aws dynamodb list-tables --region us-east-1 --output text --query 'TableNames[]'); do
    if [ "$first" = false ]; then
        echo "," >> dynamodb_inventory.json
    fi
    first=false
    echo "Processing us-east-1: $table" >&2
    info=$(get_table_info "$table" "us-east-1")
    echo "$info" | jq -c ". + {Region: \"us-east-1\"}" >> dynamodb_inventory.json
done

# Get all tables from ap-south-1
echo "Processing ap-south-1 tables..." >&2
for table in $(aws dynamodb list-tables --region ap-south-1 --output text --query 'TableNames[]'); do
    echo "," >> dynamodb_inventory.json
    echo "Processing ap-south-1: $table" >&2
    info=$(get_table_info "$table" "ap-south-1")
    echo "$info" | jq -c ". + {Region: \"ap-south-1\"}" >> dynamodb_inventory.json
done

echo "]" >> dynamodb_inventory.json

echo "Complete! Saved to dynamodb_inventory.json"

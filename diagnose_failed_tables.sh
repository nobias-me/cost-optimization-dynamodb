#!/bin/bash
#
# Diagnose why tables failed to switch to on-demand
#

FAILED_TABLES=(
    "FinanceArticlesIndia:ap-south-1"
    "IEX_CacheIndia:ap-south-1"
    "SpotcheckAPIVarsIndia:ap-south-1"
    "SpotcheckUsersIndia:us-east-1"
    "FinanceArticleSummaryIndia:ap-south-1"
    "SpotcheckAPIUsersIndia:us-east-1"
    "FinanceStocksMetaIndia:us-east-1"
    "FinanceAuthorsMetaIndia:ap-south-1"
    "StockOHLCVDataIndia:ap-south-1"
)

echo "================================================================================"
echo "Diagnosing Failed DynamoDB Table Migrations"
echo "================================================================================"
echo ""

for table_info in "${FAILED_TABLES[@]}"; do
    IFS=':' read -r TABLE_NAME REGION <<< "$table_info"

    echo "───────────────────────────────────────────────────────────────────────────────"
    echo "Table: $TABLE_NAME (Region: $REGION)"
    echo "───────────────────────────────────────────────────────────────────────────────"

    # 1. Check if table exists
    echo "1. Checking if table exists..."
    if aws dynamodb describe-table \
        --table-name "$TABLE_NAME" \
        --region "$REGION" \
        --output json > /dev/null 2>&1; then
        echo "   ✓ Table exists"
    else
        echo "   ✗ Table does not exist or no permissions to describe"
        echo ""
        continue
    fi

    # 2. Get current status
    echo "2. Getting current billing mode..."
    BILLING_MODE=$(aws dynamodb describe-table \
        --table-name "$TABLE_NAME" \
        --region "$REGION" \
        --query 'Table.BillingModeSummary.BillingMode' \
        --output text 2>/dev/null || echo "ERROR")
    echo "   Current mode: $BILLING_MODE"

    # 3. Check table status
    echo "3. Getting table status..."
    TABLE_STATUS=$(aws dynamodb describe-table \
        --table-name "$TABLE_NAME" \
        --region "$REGION" \
        --query 'Table.TableStatus' \
        --output text 2>/dev/null || echo "ERROR")
    echo "   Table status: $TABLE_STATUS"

    # 4. Check for GSIs
    echo "4. Checking for Global Secondary Indexes..."
    GSI_COUNT=$(aws dynamodb describe-table \
        --table-name "$TABLE_NAME" \
        --region "$REGION" \
        --query 'length(Table.GlobalSecondaryIndexes)' \
        --output text 2>/dev/null || echo "0")
    echo "   GSI count: $GSI_COUNT"

    if [ "$GSI_COUNT" != "0" ] && [ "$GSI_COUNT" != "None" ]; then
        echo "   GSI details:"
        aws dynamodb describe-table \
            --table-name "$TABLE_NAME" \
            --region "$REGION" \
            --query 'Table.GlobalSecondaryIndexes[*].[IndexName,IndexStatus]' \
            --output table 2>/dev/null || echo "   Failed to get GSI details"
    fi

    # 5. Try to update and capture the actual error
    echo "5. Attempting to switch to on-demand (capturing error)..."
    ERROR_OUTPUT=$(aws dynamodb update-table \
        --table-name "$TABLE_NAME" \
        --region "$REGION" \
        --billing-mode PAY_PER_REQUEST 2>&1)

    if [ $? -eq 0 ]; then
        echo "   ✓ SUCCESS! Table switched to on-demand"
    else
        echo "   ✗ FAILED with error:"
        echo "   $ERROR_OUTPUT" | sed 's/^/     /'
    fi

    echo ""
done

echo "================================================================================"
echo "Diagnosis Complete"
echo "================================================================================"

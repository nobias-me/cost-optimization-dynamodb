#!/bin/bash
#
# Script to switch DynamoDB tables from provisioned to on-demand billing
# This will switch 80 tables and save approximately $384.90/month ($4618.74/year)
#
# IMPORTANT: This script makes actual changes to your AWS infrastructure.
# Review the list of tables carefully before running.
#
# Usage:
#   ./switch_to_ondemand.sh          # Dry run - shows what would be changed
#   ./switch_to_ondemand.sh --apply  # Actually apply the changes
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TABLES_FILE="$SCRIPT_DIR/output/tables_to_switch_ondemand.json"
DRY_RUN=true

# Check for --apply flag
if [ "$1" == "--apply" ]; then
    DRY_RUN=false
    echo "⚠️  APPLY MODE: Changes will be made to AWS"
else
    echo "🔍 DRY RUN MODE: No changes will be made"
    echo "   Run with --apply to actually make changes"
fi

echo ""
echo "================================================================================"
echo "DynamoDB On-Demand Migration Script"
echo "================================================================================"
echo ""

# Check if jq is installed
if ! command -v jq &> /dev/null; then
    echo "❌ Error: jq is required but not installed."
    echo "   Install with: brew install jq (macOS) or apt-get install jq (Linux)"
    exit 1
fi

# Check if AWS CLI is installed
if ! command -v aws &> /dev/null; then
    echo "❌ Error: AWS CLI is required but not installed."
    exit 1
fi

# Check if tables file exists
if [ ! -f "$TABLES_FILE" ]; then
    echo "❌ Error: Tables list file not found: $TABLES_FILE"
    echo "   Run analyze_costs_from_usage_info.py first to generate the list"
    exit 1
fi

# Read tables from JSON
TOTAL_TABLES=$(jq length "$TABLES_FILE")
TOTAL_SAVINGS=$(jq '[.[].savings] | add' "$TABLES_FILE")

echo "Total tables to switch: $TOTAL_TABLES"
echo "Total monthly savings: \$$(printf "%.2f" $TOTAL_SAVINGS)"
echo "Total yearly savings: \$$(printf "%.2f" $(echo "$TOTAL_SAVINGS * 12" | bc))"
echo ""

if [ "$DRY_RUN" = true ]; then
    echo "═══════════════════════════════════════════════════════════════════════════════"
    echo "DRY RUN - The following changes would be made:"
    echo "═══════════════════════════════════════════════════════════════════════════════"
else
    echo "═══════════════════════════════════════════════════════════════════════════════"
    echo "⚠️  WARNING: About to modify $TOTAL_TABLES tables!"
    echo "═══════════════════════════════════════════════════════════════════════════════"
    echo ""
    read -p "Are you sure you want to continue? (type 'yes' to confirm): " CONFIRM
    if [ "$CONFIRM" != "yes" ]; then
        echo "❌ Aborted"
        exit 1
    fi
fi

echo ""

# Counters
SUCCESS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0

# Process each table
for i in $(seq 0 $(($TOTAL_TABLES - 1))); do
    TABLE_NAME=$(jq -r ".[$i].name" "$TABLES_FILE")
    REGION=$(jq -r ".[$i].region" "$TABLES_FILE")
    REASON=$(jq -r ".[$i].reason" "$TABLES_FILE")
    CURRENT_COST=$(jq -r ".[$i].current_cost" "$TABLES_FILE")
    ONDEMAND_COST=$(jq -r ".[$i].ondemand_cost" "$TABLES_FILE")
    SAVINGS=$(jq -r ".[$i].savings" "$TABLES_FILE")

    echo "───────────────────────────────────────────────────────────────────────────────"
    echo "[$((i+1))/$TOTAL_TABLES] $TABLE_NAME ($REGION)"
    echo "  Reason: $REASON"
    echo "  Current cost: \$$(printf "%.2f" $CURRENT_COST)/month"
    echo "  On-demand cost: \$$(printf "%.2f" $ONDEMAND_COST)/month"
    echo "  💰 Savings: \$$(printf "%.2f" $SAVINGS)/month"

    if [ "$DRY_RUN" = true ]; then
        echo "  ✓ Would switch to on-demand"
        SUCCESS_COUNT=$((SUCCESS_COUNT + 1))
    else
        # Check current billing mode first
        CURRENT_MODE=$(aws dynamodb describe-table \
            --table-name "$TABLE_NAME" \
            --region "$REGION" \
            --query 'Table.BillingModeSummary.BillingMode' \
            --output text 2>/dev/null || echo "ERROR")

        if [ "$CURRENT_MODE" == "ERROR" ]; then
            echo "  ❌ Error: Could not describe table (may not exist or no permissions)"
            FAIL_COUNT=$((FAIL_COUNT + 1))
            continue
        fi

        if [ "$CURRENT_MODE" == "PAY_PER_REQUEST" ]; then
            echo "  ⏭️  Already on-demand, skipping"
            SKIP_COUNT=$((SKIP_COUNT + 1))
            continue
        fi

        # Switch to on-demand
        echo "  🔄 Switching to on-demand..."
        if aws dynamodb update-table \
            --table-name "$TABLE_NAME" \
            --region "$REGION" \
            --billing-mode PAY_PER_REQUEST \
            --output json > /dev/null 2>&1; then
            echo "  ✅ Successfully switched to on-demand"
            SUCCESS_COUNT=$((SUCCESS_COUNT + 1))
        else
            echo "  ❌ Failed to switch (check AWS CLI permissions)"
            FAIL_COUNT=$((FAIL_COUNT + 1))
        fi
    fi
    echo ""
done

echo "================================================================================"
echo "Summary"
echo "================================================================================"
echo "✅ Success: $SUCCESS_COUNT tables"
if [ $SKIP_COUNT -gt 0 ]; then
    echo "⏭️  Skipped: $SKIP_COUNT tables (already on-demand)"
fi
if [ $FAIL_COUNT -gt 0 ]; then
    echo "❌ Failed: $FAIL_COUNT tables"
fi
echo ""

if [ "$DRY_RUN" = true ]; then
    echo "This was a DRY RUN - no changes were made"
    echo "Run with --apply to actually switch the tables to on-demand billing"
else
    if [ $SUCCESS_COUNT -gt 0 ]; then
        echo "🎉 Successfully switched $SUCCESS_COUNT tables to on-demand billing!"
        echo "💰 Estimated monthly savings: \$$(printf "%.2f" $(echo "$SAVINGS * $SUCCESS_COUNT / $TOTAL_TABLES" | bc -l))"
    fi
    if [ $FAIL_COUNT -gt 0 ]; then
        echo "⚠️  $FAIL_COUNT tables failed - review errors above"
    fi
fi

echo "================================================================================"

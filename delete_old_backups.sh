#!/bin/bash
#
# Script to delete old DynamoDB backups
# Keeps only the most recent FinanceArticles backup (2021-06-17)
# Deletes 27 backups, saving $48.10/month ($577.17/year)
#
# IMPORTANT: This permanently deletes backups and cannot be undone!
#
# Usage:
#   ./delete_old_backups.sh          # Dry run - shows what would be deleted
#   ./delete_old_backups.sh --apply  # Actually delete the backups
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUPS_FILE="$SCRIPT_DIR/output/backups_to_delete.json"
DRY_RUN=true

# Check for --apply flag
if [ "$1" == "--apply" ]; then
    DRY_RUN=false
    echo "⚠️  APPLY MODE: Backups will be PERMANENTLY deleted"
else
    echo "🔍 DRY RUN MODE: No backups will be deleted"
    echo "   Run with --apply to actually delete backups"
fi

echo ""
echo "================================================================================"
echo "DynamoDB Backup Deletion Script"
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

# Check if backups file exists
if [ ! -f "$BACKUPS_FILE" ]; then
    echo "❌ Error: Backups list file not found: $BACKUPS_FILE"
    echo "   Run the analysis script first to generate the list"
    exit 1
fi

# Read backup info
TOTAL_BACKUPS=$(jq length "$BACKUPS_FILE")
TOTAL_SIZE=$(jq '[.[].size_gb] | add' "$BACKUPS_FILE")
MONTHLY_SAVINGS=$(echo "$TOTAL_SIZE * 0.10" | bc)
YEARLY_SAVINGS=$(echo "$MONTHLY_SAVINGS * 12" | bc)

echo "Backups to delete: $TOTAL_BACKUPS"
echo "Storage to free: $(printf "%.2f" $TOTAL_SIZE) GB"
echo "Monthly savings: \$$(printf "%.2f" $MONTHLY_SAVINGS)"
echo "Yearly savings: \$$(printf "%.2f" $YEARLY_SAVINGS)"
echo ""
echo "Will keep: Most recent FinanceArticles backup (2021-06-17, 73.54 GB)"
echo ""

if [ "$DRY_RUN" = true ]; then
    echo "═══════════════════════════════════════════════════════════════════════════════"
    echo "DRY RUN - The following backups would be deleted:"
    echo "═══════════════════════════════════════════════════════════════════════════════"
else
    echo "═══════════════════════════════════════════════════════════════════════════════"
    echo "⚠️  WARNING: About to PERMANENTLY delete $TOTAL_BACKUPS backups!"
    echo "⚠️  THIS CANNOT BE UNDONE!"
    echo "═══════════════════════════════════════════════════════════════════════════════"
    echo ""
    read -p "Are you ABSOLUTELY SURE you want to continue? (type 'DELETE' to confirm): " CONFIRM
    if [ "$CONFIRM" != "DELETE" ]; then
        echo "❌ Aborted"
        exit 1
    fi
fi

echo ""

# Counters
SUCCESS_COUNT=0
FAIL_COUNT=0
FREED_SIZE=0

# Process each backup
for i in $(seq 0 $(($TOTAL_BACKUPS - 1))); do
    TABLE_NAME=$(jq -r ".[$i].table_name" "$BACKUPS_FILE")
    BACKUP_ARN=$(jq -r ".[$i].backup_arn" "$BACKUPS_FILE")
    CREATION_DATE=$(jq -r ".[$i].creation_date" "$BACKUPS_FILE")
    SIZE_GB=$(jq -r ".[$i].size_gb" "$BACKUPS_FILE")
    REGION=$(jq -r ".[$i].region" "$BACKUPS_FILE")

    echo "───────────────────────────────────────────────────────────────────────────────"
    echo "[$((i+1))/$TOTAL_BACKUPS] $TABLE_NAME"
    echo "  Created: $CREATION_DATE"
    echo "  Size: $(printf "%.2f" $SIZE_GB) GB"
    echo "  Region: $REGION"

    if [ "$DRY_RUN" = true ]; then
        echo "  ✓ Would delete this backup"
        SUCCESS_COUNT=$((SUCCESS_COUNT + 1))
        FREED_SIZE=$(echo "$FREED_SIZE + $SIZE_GB" | bc)
    else
        # Delete the backup
        echo "  🗑️  Deleting backup..."
        if aws dynamodb delete-backup \
            --backup-arn "$BACKUP_ARN" \
            --region "$REGION" \
            --output json > /dev/null 2>&1; then
            echo "  ✅ Successfully deleted"
            SUCCESS_COUNT=$((SUCCESS_COUNT + 1))
            FREED_SIZE=$(echo "$FREED_SIZE + $SIZE_GB" | bc)
        else
            echo "  ❌ Failed to delete (check AWS CLI permissions or backup may not exist)"
            FAIL_COUNT=$((FAIL_COUNT + 1))
        fi
    fi
    echo ""
done

echo "================================================================================"
echo "Summary"
echo "================================================================================"
echo "✅ Success: $SUCCESS_COUNT backups"
if [ $FAIL_COUNT -gt 0 ]; then
    echo "❌ Failed: $FAIL_COUNT backups"
fi
echo "Storage freed: $(printf "%.2f" $FREED_SIZE) GB"
echo "Monthly savings: \$$(echo "$FREED_SIZE * 0.10" | bc)"
echo "Yearly savings: \$$(echo "$FREED_SIZE * 1.20" | bc)"
echo ""

if [ "$DRY_RUN" = true ]; then
    echo "This was a DRY RUN - no backups were deleted"
    echo "Run with --apply to actually delete the backups"
    echo ""
    echo "⚠️  WARNING: Backup deletion is PERMANENT and CANNOT be undone!"
else
    if [ $SUCCESS_COUNT -gt 0 ]; then
        echo "🎉 Successfully deleted $SUCCESS_COUNT backups!"
        echo "💰 Freed $(printf "%.2f" $FREED_SIZE) GB of storage"
    fi
    if [ $FAIL_COUNT -gt 0 ]; then
        echo "⚠️  $FAIL_COUNT backups failed - review errors above"
    fi
fi

echo "================================================================================"

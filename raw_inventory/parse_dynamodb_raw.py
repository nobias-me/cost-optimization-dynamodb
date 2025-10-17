#!/usr/bin/env python3
"""Parse the raw dynamodb inventory file"""

import json

tables = []

with open('dynamodb_inventory.json', 'r') as f:
    for line in f:
        line = line.strip()
        if line.startswith('{"TableName"'):
            try:
                table = json.loads(line.rstrip(','))
                tables.append(table)
            except json.JSONDecodeError as e:
                print(f"Error parsing: {line[:50]}... - {e}")

print(f"Parsed {len(tables)} tables")

# Save cleaned version
with open('dynamodb_inventory_clean.json', 'w') as f:
    json.dump(tables, f, indent=2)

print("Saved to dynamodb_inventory_clean.json")

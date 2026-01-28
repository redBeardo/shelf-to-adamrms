#!/usr/bin/env python3
"""
Shelf export → Adam RMS Asset Import CSV converter.

Reads a semicolon-delimited Shelf assets export, applies category mapping,
and writes: (1) adam_import.csv for the Asset Import UI, (2) location_updates.csv
for the location batch-update script.

Usage:
  python3 shelf_to_adamrms.py SHELF_EXPORT.csv [--output-dir=./output] [--default-location=Melbourne]

Output:
  output/adam_import.csv   - upload via Adam RMS Server → Import (Asset Import)
  output/location_updates.csv - run apply_location_updates.php after import
"""

import argparse
import csv
import json
import os
from typing import List, Optional, Tuple, Union

# Adam RMS Asset Import expects this exact header (comma-delimited).
# assetImport.php compares the first row to this; order matters.
ADAM_HEADERS = [
    "assetTypes_name", "assetTypes_description", "assetTypes_productLink",
    "assetTypes_mass", "assetTypes_dayRate", "assetTypes_weekRate", "assetTypes_value",
    "assetCategories_id", "manufacturers_name", "assets_tag", "assets_notes",
    "assets_storageLocation", "assets_dayRate", "assets_WeekRate", "assets_value", "assets_mass",
    "assetType_definableFieldsName_1", "assetType_definableFieldsName_2", "assetType_definableFieldsName_3",
    "assetType_definableFieldsName_4", "assetType_definableFieldsName_5", "assetType_definableFieldsName_6",
    "assetType_definableFieldsName_7", "assetType_definableFieldsName_8", "assetType_definableFieldsName_9",
    "assetType_definableFieldsName_10",
    "asset_definableFields_1", "asset_definableFields_2", "asset_definableFields_3",
    "asset_definableFields_4", "asset_definableFields_5", "asset_definableFields_6",
    "asset_definableFields_7", "asset_definableFields_8", "asset_definableFields_9",
    "asset_definableFields_10",
]


def load_mapping(script_dir: str) -> dict:
    path = os.path.join(script_dir, "category_mapping.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data


def safe_int(s, default=0):
    if s is None or (isinstance(s, str) and not s.strip()):
        return default
    try:
        return int(float(s))
    except (ValueError, TypeError):
        return default


def sanitize(s):
    if s is None:
        return ""
    return str(s).strip()


def parse_json_field(raw) -> Optional[Union[dict, list]]:
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip()
    if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            pass
    return None


def get_category_id(name: Optional[str], mapping: dict, default: int) -> int:
    if not name or not str(name).strip():
        return mapping.get("__default__", default)
    return mapping.get(str(name).strip(), mapping.get("__default__", default))


def get_custom_fields(custom_fields_json) -> dict:
    """Extract custom field name -> value from Shelf customFields JSON array."""
    out = {}
    obj = parse_json_field(custom_fields_json)
    if not isinstance(obj, list):
        return out
    for item in obj:
        if not isinstance(item, dict):
            continue
        cf = item.get("customField") or {}
        name = (cf.get("name") or "").strip()
        val = item.get("value")
        if not name:
            continue
        if isinstance(val, dict):
            v = val.get("valueOption") or val.get("raw") or val.get("value")
        else:
            v = val
        out[name] = sanitize(v) if v is not None else ""
    return out


def get_location_info(location_json, default_location: str) -> Tuple[str, str]:
    """Returns (location_name, location_address)."""
    obj = parse_json_field(location_json)
    if isinstance(obj, dict):
        name = sanitize(obj.get("name"))
        addr = sanitize(obj.get("address"))
        if name:
            return (name, addr or "")
    return (default_location or "Unknown", "")


def convert_row(
    row: dict,
    mapping: dict,
    default_cat: int,
    default_location: str,
) -> Tuple[Optional[List[str]], Optional[Tuple[str, str, str]]]:
    """
    Convert one Shelf row to Adam import row and location update.
    Returns (adam_row_list, (assets_tag, location_name, location_address) or None).
    """
    # Required: assets_tag
    tag = sanitize(row.get("sequentialId") or row.get("id") or "")
    if not tag:
        return (None, None)

    # Category
    cat_obj = parse_json_field(row.get("category"))
    cat_name = (cat_obj.get("name") or "").strip() if isinstance(cat_obj, dict) else None
    asset_cat_id = get_category_id(cat_name, mapping, default_cat)

    # Custom fields: brand, Model
    custom = get_custom_fields(row.get("customFields") or "")
    brand = custom.get("brand") or custom.get("Brand") or ""
    model = custom.get("Model") or custom.get("model") or ""

    # Asset type name: "Brand Model" if both, else description, else title, else placeholder
    desc = sanitize(row.get("description") or "")
    title = sanitize(row.get("title") or "")
    if brand and model:
        asset_type_name = f"{brand} {model}"
    elif desc:
        asset_type_name = desc
    elif title:
        asset_type_name = title
    else:
        asset_type_name = "Imported from Shelf"

    # Manufacturer
    manufacturers_name = brand or "Unknown/Generic"

    # Value / rates
    val_raw = sanitize(row.get("valuation") or "")
    val = safe_int(val_raw) if val_raw else 0
    # Adam requires dayRate, weekRate, value at type level
    day_rate = week_rate = 0

    # Location for batch update
    loc_name, loc_addr = get_location_info(row.get("location") or "", default_location)

    # Build Adam row (exact 36 columns in ADAM_HEADERS order)
    adam = [
        asset_type_name,       # 0  assetTypes_name
        desc,                  # 1  assetTypes_description
        "",                   # 2  assetTypes_productLink
        "",                   # 3  assetTypes_mass
        str(day_rate),        # 4  assetTypes_dayRate
        str(week_rate),       # 5  assetTypes_weekRate
        str(val),             # 6  assetTypes_value
        str(asset_cat_id),    # 7  assetCategories_id
        manufacturers_name,   # 8  manufacturers_name
        tag,                  # 9  assets_tag
        "",                  # 10 assets_notes
        "",                  # 11 assets_storageLocation (handled by batch)
        "",                  # 12 assets_dayRate
        "",                  # 13 assets_WeekRate
        "",                  # 14 assets_value
        "",                  # 15 assets_mass
    ]
    # Definable 1–10 names and values (empty)
    for _ in range(20):
        adam.append("")

    loc_row = (tag, loc_name, loc_addr)
    return (adam, loc_row)


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Convert Shelf assets export to Adam RMS import CSVs.")
    ap.add_argument("shelf_csv", help="Path to Shelf export CSV (semicolon-delimited)")
    ap.add_argument("--output-dir", "-o", default=None,
                    help="Output directory (default: ./output next to this script)")
    ap.add_argument("--default-location", "-l", default="Unknown",
                    help="Default location name when Shelf location is empty (e.g. Melbourne)")
    args = ap.parse_args()

    out_dir = args.output_dir or os.path.join(script_dir, "output")
    os.makedirs(out_dir, exist_ok=True)

    mapping = load_mapping(script_dir)
    default_cat = int(mapping.get("__default__", 999))

    adam_path = os.path.join(out_dir, "adam_import.csv")
    loc_path = os.path.join(out_dir, "location_updates.csv")

    with open(args.shelf_csv, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        rows = list(reader)

    adam_rows = []
    loc_rows = []
    for r in rows:
        adam, loc = convert_row(r, mapping, default_cat, args.default_location)
        if adam is not None:
            adam_rows.append(adam)
        if loc is not None:
            loc_rows.append(loc)

    with open(adam_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        w.writerow(ADAM_HEADERS)
        w.writerows(adam_rows)

    with open(loc_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        w.writerow(["assets_tag", "location_name", "location_address"])
        w.writerows(loc_rows)

    print(f"Wrote {len(adam_rows)} rows to {adam_path}")
    print(f"Wrote {len(loc_rows)} location rows to {loc_path}")
    print("Next: 1) Upload adam_import.csv via Adam RMS Server → Import. 2) Run apply_location_updates.php with location_updates.csv.")


if __name__ == "__main__":
    main()

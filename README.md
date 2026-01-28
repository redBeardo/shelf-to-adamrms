# Shelf → Adam RMS import

Convert a **Shelf** assets export into **Adam RMS** import CSVs and apply **storage location** in a batch, so you don’t lose location data.

**Standalone use:** Run `shelf_to_adamrms.py` from this repo. For the location batch, copy `apply_location_updates.php` into your Adam RMS at `scripts/shelf-import/` (create the folder if needed) and run it from the app container—the PHP must live inside the Adam RMS tree.

---

## Steps to run (quick reference)

1. **Run the Python converter** (on your machine, in this folder):
   ```bash
   python3 shelf_to_adamrms.py /path/to/Shelf_export_assets-....csv --output-dir=./output --default-location=Melbourne
   ```

2. **Upload assets in Adam RMS:**  
   **Server** → **Import** → choose business → upload `output/adam_import.csv`.

3. **Run the location batch** (in the Adam app container, after step 2).  
   Copy `apply_location_updates.php` into `adam-rms/scripts/shelf-import/` first, then:
   ```bash
   cd /path/to/adam-rms
   docker compose -f .devcontainer/docker-compose.yml exec -T app \
     php /workspace/scripts/shelf-import/apply_location_updates.php \
     --instance=1 --csv=/path/to/location_updates.csv
   ```
   Replace `1` with your instance ID. Use `--dry-run` to preview.

---

## What you get

| Step | Output | Purpose |
|------|--------|---------|
| **A** | `category_mapping.json` | Shelf category name → Adam `assetCategories_id`. Editable. |
| **B** | `shelf_to_adamrms.py` | Reads Shelf CSV → writes `adam_import.csv` and `location_updates.csv`. |
| **C** | `apply_location_updates.php` | Reads `location_updates.csv` → creates missing locations, sets `assets.assets_storageLocation` for each `assets_tag`. |

After **A + B + C** you still need to **upload `adam_import.csv`** via Adam RMS **Server → Import (Asset Import)**. The PHP script is run *after* that upload.

---

## 1. Run the Python converter (on your machine)

You need Python 3 and the Shelf export CSV (semicolon-delimited).

```bash
python3 shelf_to_adamrms.py /path/to/Shelf_export_assets-YYYY-MM-DD-??????.csv --output-dir=./output
```

**Optional:**

- `--default-location=Melbourne`  
  Use when most assets have no location in Shelf; they’ll get this name in `location_updates.csv` so the batch script can create “Melbourne” and assign them.

- `--output-dir=...`  
  Default is `./output` next to the script.

**Output:**

- `output/adam_import.csv` – for Adam Asset Import (comma-delimited, exact headers).
- `output/location_updates.csv` – `assets_tag, location_name, location_address` for the location batch.

---

## 2. Upload assets in Adam RMS

1. In Adam RMS go to **Server** (you need `INSTANCES:IMPORT:ASSETS`) → **Import** (or the Asset Import page).
2. Choose the **business (instance)** to import into.
3. Upload `output/adam_import.csv`.
4. Resolve any reported errors (e.g. duplicate tags, missing category).  
   See [Asset Import | AdamRMS](https://adam-rms.com/docs/v1/user-guide/business/asset-import).

---

## 3. Run the location batch (in the app container)

Copy `apply_location_updates.php` into `adam-rms/scripts/shelf-import/`. After the Asset Import has created the assets, run:

```bash
cd /path/to/adam-rms
docker compose -f .devcontainer/docker-compose.yml exec -T app php /workspace/scripts/shelf-import/apply_location_updates.php --instance=INSTANCE_ID --csv=/workspace/scripts/shelf-import/output/location_updates.csv
```

- Replace `INSTANCE_ID` with the same instance you imported into (e.g. `1`).
- The CSV path must be reachable inside the container. If `output/` is under `adam-rms/scripts/shelf-import/`, `/workspace/scripts/shelf-import/output/location_updates.csv` is correct when the repo is at `/workspace`. If you ran the Python from this standalone repo, copy `output/location_updates.csv` into `adam-rms/scripts/shelf-import/output/` or point `--csv` to wherever it’s mounted.

**`--dry-run`**  
Prints what would be done; does not create locations or update `assets_storageLocation`.

The script will:

- Create any missing `locations` (name, address, `instances_id`, `locations_deleted=0`, `locations_archived=0`).
- Set `assets.assets_storageLocation` for each row in the CSV where `assets_tag` and `instances_id` match.

---

## Category mapping (A)

`category_mapping.json` maps **Shelf category `name`** (from the `category` JSON) to **Adam `assetCategories_id`** (from `AssetCategorySeeder` and migrations).

Examples:

| Shelf category | Adam `assetCategories_id` | Adam category |
|----------------|---------------------------|---------------|
| Audio | 9 | Microphones & DI |
| Camera | 31 | Cameras |
| Computer, Laptop, NUC, Server, Rackmount PC | 16 | Computers |
| Monitor, TV Stand | 25 | Displays, Panels & Projectors |
| Network | 28 | Networking |
| Speaker | 11 | Speakers |
| Tablet | 33 | Tablets & Mobile Phones |
| Converter, Encoder, Extender, Switcher | 19 | Video Accessories |
| Barcode, Charger, Mouse, Printer, Tripod, UPS, … | 999 | Miscellaneous |

`__default__` is used when the Shelf category is missing or not in the map. You can edit `category_mapping.json` and re-run the Python script to change behaviour.

---

## Field mapping (from Shelf to Adam)

| Adam field | Source in Shelf |
|------------|------------------|
| `assetTypes_name` | `description`, or `"Brand Model"` from `customFields` if both exist |
| `assetTypes_description` | `description` |
| `assetTypes_dayRate`, `assetTypes_weekRate` | `0` (Shelf has no rates) |
| `assetTypes_value` | `valuation` if numeric, else `0` |
| `assetCategories_id` | `category.name` → `category_mapping.json` |
| `manufacturers_name` | `customFields["brand"]` or `"Unknown/Generic"` |
| `assets_tag` | `sequentialId`, or `id` if empty |
| `assets_notes` | *(empty)* |
| `assets_storageLocation` | *(left empty in CSV; applied by `apply_location_updates.php` from `location_updates.csv`)* |

---

## License

MIT.

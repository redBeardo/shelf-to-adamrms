#!/usr/bin/env php
<?php
/**
 * Apply location updates to assets after a Shelf → Adam RMS import.
 *
 * Reads location_updates.csv (assets_tag, location_name, location_address),
 * ensures each location exists (creates if not), and sets assets.assets_storageLocation
 * for each asset by assets_tag in the given instance.
 *
 * Run from the app container (so DB env is available):
 *   docker compose -f .devcontainer/docker-compose.yml exec -T app \
 *     php /workspace/scripts/shelf-import/apply_location_updates.php --instance=1 --csv=/workspace/scripts/shelf-import/output/location_updates.csv
 *
 * Options:
 *   --instance=ID   Instance (business) ID (required).
 *   --csv=PATH      Path to location_updates.csv (required).
 *   --dry-run       Only print what would be done; do not change DB.
 *
 * This script must live inside your Adam RMS tree at scripts/shelf-import/
 * (it needs adam-rms/vendor and .env). Copy it from this repo if you use the
 * standalone.
 */

// Minimal bootstrap: DB only (no auth, no Twig).
$base = dirname(__DIR__, 2);
if (!is_file($base . '/vendor/autoload.php')) {
    fwrite(STDERR, "Run from adam-rms/scripts/shelf-import/ or ensure adam-rms/vendor exists.\n");
    exit(1);
}
require_once $base . '/vendor/autoload.php';

// Load .env into getenv if DB_* not already set (e.g. when run on host)
if (!getenv('DB_HOSTNAME') && is_file($base . '/.env')) {
    foreach (file($base . '/.env', FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) as $line) {
        $line = trim($line);
        if ($line === '' || $line[0] === '#') continue;
        if (strpos($line, '=') !== false) {
            [$k, $v] = explode('=', $line, 2);
            $v = trim($v, " \t\"'");
            if (getenv(trim($k)) === false) putenv(trim($k) . '=' . $v);
        }
    }
}

try {
    $DBLIB = new MysqliDb([
        'host'     => getenv('DB_HOSTNAME'),
        'username' => getenv('DB_USERNAME'),
        'password' => getenv('DB_PASSWORD'),
        'db'       => getenv('DB_DATABASE'),
        'port'     => getenv('DB_PORT') ?: 3306,
        'charset'  => 'utf8',
    ]);
} catch (Throwable $e) {
    fwrite(STDERR, "Database connection failed: " . $e->getMessage() . "\n");
    exit(1);
}

$instanceId = null;
$csvPath = null;
$dryRun = false;
foreach (array_slice($argv, 1) as $arg) {
    if (strpos($arg, '--instance=') === 0) {
        $instanceId = (int) substr($arg, strlen('--instance='));
    } elseif (strpos($arg, '--csv=') === 0) {
        $csvPath = substr($arg, strlen('--csv='));
    } elseif ($arg === '--dry-run') {
        $dryRun = true;
    }
}

if (!$instanceId || !$csvPath) {
    fwrite(STDERR, "Usage: php " . basename(__FILE__) . " --instance=ID --csv=PATH [--dry-run]\n");
    exit(1);
}
if (!is_readable($csvPath)) {
    fwrite(STDERR, "Cannot read CSV: " . $csvPath . "\n");
    exit(1);
}

// Verify instance exists
$DBLIB->where('instances_id', $instanceId);
$DBLIB->where('instances_deleted', 0);
$inst = $DBLIB->getOne('instances', ['instances_id']);
if (!$inst) {
    fwrite(STDERR, "Instance $instanceId not found or deleted.\n");
    exit(1);
}

$fp = fopen($csvPath, 'r');
if (!$fp) {
    fwrite(STDERR, "Failed to open CSV.\n");
    exit(1);
}
$header = fgetcsv($fp);
if ($header === false || (implode(',', $header) !== 'assets_tag,location_name,location_address' && ($header[0] ?? '') !== 'assets_tag')) {
    fwrite(STDERR, "CSV must have header: assets_tag,location_name,location_address\n");
    fclose($fp);
    exit(1);
}

// Build list: for each assets_tag we need location_name (and address for create)
$updates = [];
while (($row = fgetcsv($fp)) !== false) {
    if (count($row) < 2) continue;
    $tag = trim($row[0] ?? '');
    $locName = trim($row[1] ?? '');
    $locAddr = trim($row[2] ?? '');
    if ($tag === '' || $locName === '') continue;
    $updates[] = ['tag' => $tag, 'location_name' => $locName, 'location_address' => $locAddr];
}
fclose($fp);

// Unique locations: name -> first address seen
$locations = [];
foreach ($updates as $u) {
    $n = $u['location_name'];
    if (!isset($locations[$n])) {
        $locations[$n] = $u['location_address'];
    }
}

$resolved = [];
foreach ($locations as $name => $address) {
    $DBLIB->where('locations_name', $name);
    $DBLIB->where('instances_id', $instanceId);
    $DBLIB->where('locations_deleted', 0);
    $loc = $DBLIB->getOne('locations', ['locations_id', 'locations_name']);
    if ($loc) {
        $resolved[$name] = (int) $loc['locations_id'];
    } else {
        if (!$dryRun) {
            $ins = [
                'locations_name'    => $name,
                'instances_id'     => $instanceId,
                'locations_address'=> $address ?: null,
                'locations_deleted'=> 0,
                'locations_archived'=> 0,
            ];
            $id = $DBLIB->insert('locations', $ins);
            if ($id) {
                $resolved[$name] = (int) $id;
            }
        } else {
            $resolved[$name] = -1; // placeholder for dry-run
        }
    }
}

$ok = 0;
$miss = 0;
foreach ($updates as $u) {
    $lid = $resolved[$u['location_name']] ?? null;
    if ($lid === null || $lid < 1) continue;
    if ($dryRun) {
        $ok++;
        echo "Would set assets_storageLocation=$lid for tag " . $u['tag'] . "\n";
        continue;
    }
    $DBLIB->where('assets_tag', $u['tag']);
    $DBLIB->where('instances_id', $instanceId);
    $n = $DBLIB->update('assets', ['assets_storageLocation' => $lid]);
    if ($n) $ok++; else $miss++;
}

echo "Done. Updated: $ok; not found (tag/instance): $miss.\n";
if ($dryRun && $ok) {
    echo "(Dry run; no changes written.)\n";
}

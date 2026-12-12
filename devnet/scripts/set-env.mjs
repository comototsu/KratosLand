// Publishes (or clears) the Yaci devnet connection details in the project's
// shared ../.env, so off-chain/devnet consumers find them at the standard
// keys defined by the cardano-init interface contract.
//
//   node scripts/set-env.mjs            # write the devnet connection details
//   node scripts/set-env.mjs --clear    # blank them out again (used by `clean`)
//
// The write is idempotent: existing keys are replaced in place (no duplicate
// lines accumulate across repeated `just dev` runs); every other line in the
// .env — CARDANO_NETWORK, comments, blanks — is preserved untouched.
import { existsSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

// This script lives at devnet/scripts/; the project root is two levels up.
const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const envPath = resolve(projectRoot, ".env");
const ownerPath = resolve(projectRoot, "devnet", ".yaci-env-owner");

const clear = process.argv.includes("--clear");

// Standard local Yaci DevKit endpoints (see ./README.md and the devkit docs).
// INDEXER_URL / INDEXER_PORT are the contract's connection keys; YACI_ADMIN_URL
// is an extra key Yaci adds for its faucet/topup admin API.
const SET = {
  INDEXER_URL: "http://localhost:8080/api/v1/",
  INDEXER_PORT: "8080",
  YACI_ADMIN_URL: "http://localhost:10000",
};

const original = existsSync(envPath) ? readFileSync(envPath, "utf-8") : "";
const lines = original.length > 0 ? original.split("\n") : [];
const current = new Map();
for (const line of lines) {
  const match = /^([A-Za-z_][A-Za-z0-9_]*)=(.*)$/.exec(line);
  if (match) current.set(match[1], match[2]);
}
const ownsEnv = existsSync(ownerPath);

if (clear && !ownsEnv) {
  console.log("No Yaci-owned connection settings to clear.");
  process.exit(0);
}

if (!clear) {
  for (const [key, value] of Object.entries(SET)) {
    const existing = current.get(key);
    if (existing && (!ownsEnv || existing !== value)) {
      throw new Error(`Refusing to overwrite an unowned ${key}; clear or change it first.`);
    }
  }
}

const updates = clear
  ? Object.fromEntries(
      Object.entries(SET)
        .filter(([key, value]) => current.get(key) === value && key !== "YACI_ADMIN_URL")
        .map(([key]) => [key, ""]),
    )
  : SET;
const removeAdmin = clear && current.get("YACI_ADMIN_URL") === SET.YACI_ADMIN_URL;

const pending = new Set(Object.keys(updates));
const written = new Set();
const out = [];
for (const line of lines) {
  const match = /^([A-Za-z_][A-Za-z0-9_]*)=/.exec(line);
  const key = match?.[1];
  if (key === "YACI_ADMIN_URL" && removeAdmin) continue;
  if (key && pending.has(key)) {
    if (!written.has(key)) {
      out.push(`${key}=${updates[key]}`);
      written.add(key);
    }
  } else {
    out.push(line);
  }
}
// Append any keys that weren't already present.
for (const key of pending) out.push(`${key}=${updates[key]}`);

// Normalize to a single trailing newline (LF).
let text = out.join("\n").replace(/\n+$/, "");
if (text.length > 0) text += "\n";
if (!clear) {
  writeFileSync(ownerPath, "Yaci DevKit owns the connection values in ../.env.\n", { mode: 0o600 });
}
writeFileSync(envPath, text, { mode: 0o600 });

if (clear) {
  if (existsSync(ownerPath)) unlinkSync(ownerPath);
  console.log(`Cleared Yaci-managed connection values from ${envPath}`);
} else {
  console.log(`Wrote Yaci connection details to ${envPath}:`);
  for (const [k, v] of Object.entries(SET)) console.log(`  ${k}=${v}`);
}

# Devnet — Yaci DevKit

[Yaci DevKit](https://devkit.yaci.xyz) runs a private Cardano **devnet** on your
machine: a local node plus the **Yaci Store** indexer, which exposes a
**Blockfrost-compatible API** (`http://localhost:8080/api/v1/`). You deploy and
exercise your contracts against it end-to-end — no public testnet, no real
funds. A built-in faucet tops up test wallets on demand.

It is a development/testing tool, never deployed, which is why it fills the
**devnet** role rather than infrastructure.

## Tasks

| Command | What it does |
|---|---|
| `just test` | **Self-contained.** Spins up a throwaway devnet, runs the local smoke test, then tears it down. If `yaci-devkit` isn't installed, it skips without probing a configured provider. |
| `just dev` | Start an isolated **persistent** devnet, wait for the indexer, then write its connection details into `../.env`. Long-running — Ctrl-C to stop. |
| `just clean` | Stop only the process group recorded by this component and clear matching Yaci-managed connection values from `../.env`. |
| `just build` | No-op (a devnet has nothing to build). |

`just test` drives the devnet lifecycle in `scripts/devnet-test.sh` (start →
wait until the chain is advancing and the faucet can fund an address → run
`integration.test.mjs` → always tear down). It refuses ports already in use
and leaves Yaci's global PID file untouched. `just dev` is for interactive work
where you want a devnet to stay up.

## How off-chain connects to it

`just dev` writes the standard connection keys into the shared `../.env`:

```
INDEXER_URL=http://localhost:8080/api/v1/
INDEXER_PORT=8080
YACI_ADMIN_URL=http://localhost:10000
```

The off-chain PyCardano component reads `INDEXER_URL` and uses this local
Blockfrost-compatible endpoint when it is set; otherwise it can use the
configured Demeter Blockfrost endpoint. It also reads `YACI_ADMIN_URL` only for
the local devnet faucet. This is the shared connection seam: consumers react to
the configured values rather than importing Yaci-specific code.

## Installing Yaci DevKit

`just dev` uses the npm-distributed CLI:

```bash
npm install -g @bloxbean/yaci-devkit
```

The project scripts expect the npm-distributed `yaci-devkit` command and an
isolated process group (`setsid` on Linux). See the [DevKit docs](https://devkit.yaci.xyz/introduction)
for other installation options; adapting the lifecycle scripts may be needed.

## Funding test wallets

Inside the running devnet shell you can top up any address:

```
devnet:default> topup addr_test1... 1000
```

or fund programmatically from off-chain via the admin API at `YACI_ADMIN_URL`.

## Extending the test

`integration.test.mjs` is dependency-free (Node's built-in `fetch`) and refuses
non-loopback endpoints. It checks that the devnet serves a latest block and
that the on-chain blueprint (if built) loads. The off-chain transaction
round-trip is run only when the blueprint is available.

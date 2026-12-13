# AgroToken — Preprod MVP

## Purpose and limits

AgroToken is a one-shot, fungible Cardano native asset for an AgroFi project demonstration. It is not the GiftCard example, a title to land, a legal security, an escrow, a revenue claim enforceable by the token itself, or a promise of return. The user-configured economic-right description, fundraising target, reference price, intended use and milestones are campaign metadata/configuration; their legal effect remains pending separate contracts and counsel. No funds are collected by this mint flow.

## Minting policy

`on-chain/validators/agro_token.ak` receives the token asset name, exact integer supply in ledger base units, and a wallet UTxO reference as parameters. It permits a single `Issue` mint only when the transaction consumes that reference, mints exactly the configured positive supply, and uses exactly the configured asset name. Since the seed UTxO cannot be consumed twice, the policy cannot mint the same asset again. It allows no burns. The policy does not constrain the output recipient; the off-chain builder places the minted asset at the connected wallet's change/receive address, and that transaction body must be approved by the wallet.

The off-chain builder reads `agro_token.mint` from the generated CIP-57 `blueprint/plutus.json`, applies the three parameters, and does not embed a mnemonic or signing key. The integer amount minted is `whole-token supply × 10^decimals`; decimals are display metadata and do not alter Cardano's integer ledger quantity or enforce fractional transfers.

## Fungible-token metadata and funding parameters

The mint transaction does not attach CIP-25 label `721`, which Cardano documents for NFT metadata. The asset name and policy ID are on-chain; ticker and decimals are not ledger-enforced fields. Once the mint is confirmed, the application can download a CIP-26 draft with `subject` (policy ID + asset-name bytes, hex) and versioned property objects for name, description, ticker, and decimals. Each draft property starts at sequence 0 with an empty `signatures` list: it is not an attested or registry-approved entry. Publishing it to the [Preprod testnet metadata registry](https://github.com/input-output-hk/metadata-registry-testnet) requires separate verification/attestation and a manual PR/review; no registration or explorer display is claimed by this app. Metadata does not determine legal rights or token value.

The configured funding target must equal `token price × whole-token supply` before preparing a mint. The selected simple-simulator scenario is linked to the local campaign configuration and its current modeled revenue, OPEX, EBITDA and NPV are shown as estimates; those outputs do not set token value. Funding target and modeled investment need are compared, not silently equated. Each setting remains editable and is saved locally only on request.

## Wallet and confirmation lifecycle

1. Build the on-chain blueprint with `just build` from the repository root.
2. Set `CARDANO_NETWORK=preprod` and configure the Blockfrost-compatible Preprod endpoint/key in ignored local environment files. The read-only status endpoint checks the configured provider without loading a mnemonic.
3. Connect a CIP-30 wallet on testnet and fund it with enough Preprod ADA in at least two distinct ADA-only UTxOs: one for the one-shot policy seed and one for Plutus collateral, plus fees and the token output's minimum ADA. The browser asks the wallet for a receive address; it never asks for a recovery phrase.
4. The backend builds an unsigned transaction from current wallet UTxOs. The wallet reviews and signs it; the backend merges only the returned vkey witnesses after checking the transaction-body hash did not change.
5. The wallet's `submitTx` returns a transaction ID. The UI labels this `Enviada`, not confirmed.
6. Blockfrost confirmation must show a block, consumption of the configured seed UTxO, and an output containing the expected policy/asset ID and exact supply before the UI labels the mint `Confirmada`, shows Explorer links, and enables the CIP-26 mapping download.

The application does not persist unsigned/signed transaction CBOR, mnemonics, private keys or API keys. The local issuance history stores configuration, transaction-body hash, seed reference, expected asset/supply, transaction ID, and confirmation evidence only. A transaction that was signed but whose submission response was lost must be checked manually in Explorer; retrying uses current UTxOs and the one-shot seed prevents a second successful mint of that policy.

## Not included

There is no contribution purchase flow, stablecoin payment, Funding Escrow, token distribution to multiple investors, transfer restriction, redemption, revenue/oracle feed, revenue distribution, wallet balance index, CIP-68 metadata, automatic CIP-26 registry submission, or legal documentation. The only claimed chain operation is the mint transaction described above, and it is considered successful only after the configured Preprod indexer verifies it.
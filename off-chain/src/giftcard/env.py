"""Configuration from the environment, and the provider + wallet it describes."""

import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import requests
from blockfrost import BlockFrostApi
from dotenv import dotenv_values, load_dotenv
from pycardano import (
    Address,
    BlockFrostChainContext,
    ChainContext,
    ExtendedSigningKey,
    HDWallet,
    Network,
)

NETWORKS = ("preview", "preprod", "mainnet")


def demeter_url(network: str) -> str:
    """Demeter's Blockfrost-compatible API endpoint for a Cardano network."""
    return f"https://cardano-{network}.blockfrost-m1.dmtr.host/api/v0"

_COMPONENT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILES = (
    _COMPONENT_DIR.parent / ".env",
    _COMPONENT_DIR / ".env.local",
    _COMPONENT_DIR / ".env",
)


class ConfigError(Exception):
    def __init__(self, missing: list[str]):
        super().__init__(f"Missing configuration: {', '.join(missing)}")
        self.missing = missing


class ProviderNetworkError(ValueError):
    """The selected network conflicts with an identifiable provider endpoint."""


def _validate_indexer_network(url: str, network: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ProviderNetworkError("INDEXER_URL must be an absolute HTTP(S) URL.")

    endpoint_networks = {
        label.removeprefix("cardano-")
        for label in parsed.hostname.lower().split(".")
        if label.startswith("cardano-") and label.removeprefix("cardano-") in NETWORKS
    }
    if len(endpoint_networks) > 1:
        raise ProviderNetworkError("INDEXER_URL identifies more than one Cardano network.")
    if endpoint_networks:
        endpoint_network = endpoint_networks.pop()
        if endpoint_network != network:
            raise ProviderNetworkError(
                f"INDEXER_URL targets {endpoint_network}, but CARDANO_NETWORK is {network}."
            )


@dataclass(frozen=True)
class GiftCardEnv:
    """How to reach the chain, decided by the shared ../.env connection seam.

    `indexer_url` set means use that Blockfrost-compatible endpoint; otherwise
    construct Demeter's endpoint from `demeter_api_key`.
    `yaci_admin_url` set means that API is a Yaci devnet with a faucet.
    """

    network: str
    mnemonic: str = field(default="", repr=False)
    indexer_url: str = field(default="", repr=False)
    yaci_admin_url: str = field(default="", repr=False)
    demeter_api_key: str = field(default="", repr=False)

    @property
    def cardano_network(self) -> Network:
        return Network.MAINNET if self.network == "mainnet" else Network.TESTNET


def load_env(
    files: Iterable[Path] = DEFAULT_ENV_FILES,
    *,
    require_mnemonic: bool = True,
    include_mnemonic: bool = True,
) -> GiftCardEnv:
    """Read the dotenv files without overriding what is already set.

    Raises `ConfigError`, listing what is missing, if the result is incomplete.
    """
    file_values: dict[str, str] = {}
    if include_mnemonic:
        for path in files:
            load_dotenv(path, override=False)
    else:
        for path in files:
            values = dotenv_values(path)
            for key in ("CARDANO_NETWORK", "INDEXER_URL", "DEMETER_API_KEY", "YACI_ADMIN_URL"):
                value = values.get(key)
                if key not in file_values and value is not None:
                    file_values[key] = value

    def read(key: str) -> str:
        if key == "MNEMONIC" and not include_mnemonic:
            return ""
        return os.environ.get(key, file_values.get(key, "")).strip()

    network = read("CARDANO_NETWORK") or "preview"
    indexer_url = read("INDEXER_URL").rstrip("/")
    api_key = read("DEMETER_API_KEY")
    mnemonic = read("MNEMONIC")

    missing = []
    if network not in NETWORKS:
        missing.append("CARDANO_NETWORK (one of preview|preprod|mainnet)")
    if not indexer_url and not api_key:
        missing.append("DEMETER_API_KEY (or start a local devnet: INDEXER_URL)")
    if require_mnemonic and not mnemonic:
        missing.append("MNEMONIC")
    if missing:
        raise ConfigError(missing)
    if indexer_url and network in NETWORKS:
        _validate_indexer_network(indexer_url, network)

    return GiftCardEnv(
        network=network,
        mnemonic=mnemonic,
        indexer_url=indexer_url,
        yaci_admin_url=read("YACI_ADMIN_URL").rstrip("/"),
        demeter_api_key=api_key,
    )


class LocalBlockfrostContext(BlockFrostChainContext):
    """A Blockfrost context for any Blockfrost-compatible base URL.

    The stock context always appends the `/v0` API version, but a local
    INDEXER_URL such as Yaci Store's `/api/v1` (or Demeter's `/api/v0`) is
    already complete. It also lists
    UTxOs without a page size, and the client stops gathering pages at the first
    one shorter than 100, so a server whose default page is smaller (Yaci Store's
    is 10) would hide the rest.
    """

    def __init__(
        self,
        base_url: str,
        network: Network = Network.TESTNET,
        project_id: str = "local",
    ):
        self._network = network
        self._project_id = project_id
        self._base_url = base_url
        self.api = BlockFrostApi(project_id=project_id, base_url=base_url)
        self.api.api_version = None
        self.api.address_utxos = partial(self.api.address_utxos, count=100)
        self._epoch_info = self.api.epoch_latest()
        self._epoch = None
        self._genesis_param = None
        self._protocol_param = None


def create_context(env: GiftCardEnv) -> ChainContext:
    if env.indexer_url:
        url = env.indexer_url
        project_id = "local"
    else:
        url = demeter_url(env.network)
        project_id = env.demeter_api_key
    try:
        return LocalBlockfrostContext(url, env.cardano_network, project_id)
    except Exception as error:
        message = str(error)
        for secret in (url, env.demeter_api_key):
            if secret:
                message = message.replace(secret, "[REDACTED]")
        raise RuntimeError(f"Could not initialize the Cardano provider: {message}") from None


@dataclass(frozen=True)
class Wallet:
    signing_key: ExtendedSigningKey = field(repr=False)
    address: Address


def wallet_from_mnemonic(mnemonic: str, network: Network) -> Wallet:
    """Derive the first CIP-1852 account's base address and payment key."""
    root = HDWallet.from_mnemonic(mnemonic)
    payment = ExtendedSigningKey.from_hdwallet(root.derive_from_path("m/1852'/1815'/0'/0/0"))
    stake = ExtendedSigningKey.from_hdwallet(root.derive_from_path("m/1852'/1815'/0'/2/0"))
    address = Address(
        payment.to_verification_key().hash(),
        stake.to_verification_key().hash(),
        network=network,
    )
    return Wallet(payment, address)


def topup_on_devnet(env: GiftCardEnv, address: Address, ada: int) -> bool:
    """Fund an address from a Yaci devnet's faucet. `ada` is in ADA, not lovelace.

    Returns False, doing nothing, on any other provider.
    """
    if not env.yaci_admin_url:
        return False
    response = requests.post(
        f"{env.yaci_admin_url}/local-cluster/api/addresses/topup",
        json={"address": str(address), "adaAmount": ada},
        timeout=30,
    )
    response.raise_for_status()
    return True

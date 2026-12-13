import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from pycardano import Address, Network

from giftcard.env import (
    ConfigError,
    GiftCardEnv,
    LocalBlockfrostContext,
    create_context,
    demeter_url,
    load_env,
    wallet_from_mnemonic,
)


def test_env_requires_a_mnemonic(monkeypatch):
    for key in ("MNEMONIC", "INDEXER_URL", "CARDANO_NETWORK", "DEMETER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ConfigError) as error:
        load_env(files=[])
    assert "MNEMONIC" in error.value.missing
    assert any(key.startswith("DEMETER_API_KEY") for key in error.value.missing)
    assert "MNEMONIC" in str(error.value)


def test_local_endpoint_needs_no_demeter_key(monkeypatch, mnemonic):
    monkeypatch.setenv("MNEMONIC", mnemonic)
    monkeypatch.setenv("INDEXER_URL", "http://localhost:8080/api/v1/")
    monkeypatch.delenv("DEMETER_API_KEY", raising=False)
    assert load_env(files=[]).indexer_url == "http://localhost:8080/api/v1"


def test_provider_only_configuration_does_not_load_wallet_mnemonic(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env.local"
    dotenv.write_text(
        "CARDANO_NETWORK=preprod\nINDEXER_URL=https://cardano-preprod.example/api/v0\nMNEMONIC=do not load this\n",
        encoding="utf-8",
    )
    for key in ("MNEMONIC", "INDEXER_URL", "CARDANO_NETWORK", "DEMETER_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    env = load_env(files=[dotenv], require_mnemonic=False, include_mnemonic=False)

    assert env.network == "preprod"
    assert env.indexer_url == "https://cardano-preprod.example/api/v0"
    assert env.mnemonic == ""
    assert "MNEMONIC" not in os.environ


def test_demeter_url_uses_the_documented_preprod_endpoint():
    assert demeter_url("preprod") == "https://cardano-preprod.blockfrost-m1.dmtr.host/api/v0"


def test_demeter_context_sends_the_key_as_project_id(monkeypatch, mnemonic):
    calls = {}

    class FakeBlockFrostApi:
        def __init__(self, project_id, base_url):
            calls["project_id"] = project_id
            calls["base_url"] = base_url

        def epoch_latest(self):
            return {"epoch": 1}

        def address_utxos(self, *args, **kwargs):
            return []

    monkeypatch.setattr("giftcard.env.BlockFrostApi", FakeBlockFrostApi)
    env = GiftCardEnv(network="preprod", mnemonic=mnemonic, demeter_api_key="demeter-key")

    create_context(env)

    assert calls == {
        "project_id": "demeter-key",
        "base_url": "https://cardano-preprod.blockfrost-m1.dmtr.host/api/v0",
    }


def test_secret_values_are_omitted_from_representations(mnemonic):
    secret_key = "demeter-secret-key"
    env = GiftCardEnv(
        network="preprod",
        mnemonic=mnemonic,
        indexer_url=f"https://{secret_key}.cardano-preprod.example/api",
        demeter_api_key=secret_key,
    )
    wallet = wallet_from_mnemonic(mnemonic, Network.TESTNET)

    assert mnemonic not in repr(env)
    assert secret_key not in repr(env)
    assert mnemonic not in repr(wallet)
    assert "ExtendedSigningKey" not in repr(wallet)


def test_demeter_endpoint_network_must_match_configuration(monkeypatch, mnemonic):
    monkeypatch.setenv("MNEMONIC", mnemonic)
    monkeypatch.setenv("CARDANO_NETWORK", "preview")
    monkeypatch.setenv(
        "INDEXER_URL", "https://cardano-preprod.blockfrost-m1.dmtr.host/api/v0"
    )
    monkeypatch.delenv("DEMETER_API_KEY", raising=False)

    with pytest.raises(ValueError, match="preprod.*preview"):
        load_env(files=[])


@pytest.fixture
def yaci_like_server():
    """Serves /api/v1 only, and pages UTxOs with a default page size of 10."""
    total_utxos = 17

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path == "/api/v1/epochs/latest":
                body = {"epoch": 1, "end_time": 4102444800}
            elif url.path.startswith("/api/v1/addresses/") and url.path.endswith("/utxos"):
                count = int(query.get("count", ["10"])[0])
                page = int(query.get("page", ["1"])[0])
                indexes = range(total_utxos)[(page - 1) * count : page * count]
                body = [
                    {
                        "tx_hash": "00" * 32,
                        "output_index": index,
                        "amount": [{"unit": "lovelace", "quantity": "2000000"}],
                        "data_hash": None,
                        "inline_datum": None,
                        "reference_script_hash": None,
                    }
                    for index in indexes
                ]
            else:
                self.send_error(404)
                return
            payload = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/api/v1"
    server.shutdown()
    thread.join()


def test_local_context_uses_the_url_as_given_and_sees_every_utxo(yaci_like_server, wallet):
    context = LocalBlockfrostContext(yaci_like_server)
    assert len(context.utxos(wallet.address)) == 17


def test_wallet_address_matches_network(mnemonic):
    testnet = wallet_from_mnemonic(mnemonic, Network.TESTNET).address
    mainnet = wallet_from_mnemonic(mnemonic, Network.MAINNET).address
    assert isinstance(testnet, Address)
    assert str(testnet).startswith("addr_test")
    assert str(mainnet).startswith("addr1")

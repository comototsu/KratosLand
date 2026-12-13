use aiken/collection/dict
use aiken/collection/list
use cardano/assets.{PolicyId, from_asset}
use cardano/transaction.{OutputReference, Transaction, placeholder}
use helpers.{mock_input, mock_output_reference, test_policy_id, test_token_name}

/// A campaign participation asset can be issued once with a fixed total supply.
pub type Issue {
  Issue
}

validator agro_token(token_name: ByteArray, total_supply: Int, seed_ref: OutputReference) {
  mint(action: Issue, policy_id: PolicyId, tx: Transaction) {
    let Transaction { inputs, mint, .. } = tx
    expect [Pair(asset_name, amount)] =
      mint
        |> assets.tokens(policy_id)
        |> dict.to_pairs()
    let seed_is_spent =
      list.any(inputs, fn(input) { input.output_reference == seed_ref })
    action == Issue && seed_is_spent && asset_name == token_name && amount == total_supply && total_supply > 0
  }

  else(_) {
    fail
  }
}

test issue_fixed_supply_once() {
  let seed_ref = mock_output_reference(0)
  let tx =
    Transaction {
      ..placeholder,
      inputs: [mock_input(seed_ref)],
      mint: from_asset(test_policy_id, test_token_name, 1_000_000),
    }
  agro_token.mint(test_token_name, 1_000_000, seed_ref, Issue, test_policy_id, tx)
}

test fail_issue_without_seed() fail {
  let seed_ref = mock_output_reference(0)
  let tx =
    Transaction {
      ..placeholder,
      inputs: [mock_input(mock_output_reference(1))],
      mint: from_asset(test_policy_id, test_token_name, 1_000_000),
    }
  agro_token.mint(test_token_name, 1_000_000, seed_ref, Issue, test_policy_id, tx)
}

test fail_issue_with_wrong_asset_name() fail {
  let seed_ref = mock_output_reference(0)
  let wrong_name = #"01"
  let tx =
    Transaction {
      ..placeholder,
      inputs: [mock_input(seed_ref)],
      mint: from_asset(test_policy_id, wrong_name, 1_000_000),
    }
  agro_token.mint(test_token_name, 1_000_000, seed_ref, Issue, test_policy_id, tx)
}

test fail_issue_with_zero_supply() fail {
  let seed_ref = mock_output_reference(0)
  let tx =
    Transaction {
      ..placeholder,
      inputs: [mock_input(seed_ref)],
      mint: from_asset(test_policy_id, test_token_name, 0),
    }
  agro_token.mint(test_token_name, 1_000_000, seed_ref, Issue, test_policy_id, tx)
}

test fail_issue_with_wrong_supply() fail {
  let seed_ref = mock_output_reference(0)
  let tx =
    Transaction {
      ..placeholder,
      inputs: [mock_input(seed_ref)],
      mint: from_asset(test_policy_id, test_token_name, 999_999),
    }
  agro_token.mint(test_token_name, 1_000_000, seed_ref, Issue, test_policy_id, tx)
}
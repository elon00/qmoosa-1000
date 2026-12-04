-- Grounded in qmoosa-1000 (tests/test_account_security.py, tests/test_asset_scope.py, tests/test_ci_evidence.py, tests/test_provision_security.py)
namespace LeanVerify
def qmoosa_1000QuotaCap : Nat := 10000
def qmoosa_1000EpochUnit : Nat := 100000
inductive Qmoosa1000Status where
  | verified | missingSignature | replayRejected | quotaExceeded
  deriving Repr, DecidableEq
end LeanVerify

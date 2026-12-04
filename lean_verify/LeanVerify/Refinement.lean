import LeanVerify.Correctness
namespace LeanVerify
def qmoosa_1000InitNode : NodeGuardState := { paused := false, spent := 0, usedNonces := [] }
example : (qmoosa_1000Execute qmoosa_1000InitNode 101 5 true).isSome = true := by decide
example : qmoosa_1000Execute qmoosa_1000InitNode 101 5 false = none := by decide
example : qmoosa_1000Execute { qmoosa_1000InitNode with usedNonces := [101] } 101 5 true = none := by decide
end LeanVerify

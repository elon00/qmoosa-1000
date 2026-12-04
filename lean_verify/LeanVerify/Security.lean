import LeanVerify.Invariants
namespace LeanVerify
theorem qmoosa_1000_paused_fail_closed (st : NodeGuardState) (n c : Nat) (sig : Bool)
    (hP : st.paused = true) : qmoosa_1000Execute st n c sig = none := by
  simp [qmoosa_1000Execute, hP]

theorem qmoosa_1000_bad_sig_fail_closed (st : NodeGuardState) (n c : Nat) :
    qmoosa_1000Execute st n c false = none := by
  simp [qmoosa_1000Execute]

theorem qmoosa_1000_replay_rejected (st : NodeGuardState) (n c : Nat) (sig : Bool)
    (hSeen : st.usedNonces.contains n = true) : qmoosa_1000Execute st n c sig = none := by
  unfold qmoosa_1000Execute
  rw [hSeen]
  simp
end LeanVerify

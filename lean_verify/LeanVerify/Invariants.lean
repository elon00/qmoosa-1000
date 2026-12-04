import LeanVerify.Transitions
namespace LeanVerify
def qmoosa_1000WithinQuota (st : NodeGuardState) : Prop :=
  st.spent <= qmoosa_1000QuotaCap
end LeanVerify

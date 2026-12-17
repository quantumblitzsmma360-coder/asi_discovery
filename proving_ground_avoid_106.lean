import TargetSums.Statements

namespace Avoid106
/-- Bit x of the k-th number is set when x has colour k; every other number has colour 3. -/
def colour (x : Nat) : Fin 4 :=
  if Nat.testBit 0x0 x then 0 else
  if Nat.testBit 0x0 x then 1 else
  if Nat.testBit 0x0 x then 2 else
  3
end Avoid106

theorem TargetSums.avoid_106 : TargetSums.avoid_106.Statement :=
  TargetSums.certifyBits Avoid106.colour (by decide +kernel)

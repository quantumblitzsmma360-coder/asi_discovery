@dataclass
class SubReward:
    name: str
    reward_fn: Callable[[State, Action, State], float]  # Executable
    formal_spec: LTLFormula                             # Linear Temporal Logic
    proof_obligations: List[ProofObligation]            # Coq/Lean statements
    verifiability_score: float                          # [0,1]
    weight: float                                       # Learned/assigned
    dependency_graph: DAG                               # Ordering constraints
    
    # Example: "Navigate to target without collision"
    # formal_spec: ◇(at_target) ∧ □(¬collision)
    # proof_obligations: [
    #   "∀s,a,s'. reward_fn(s,a,s') ≥ 0 → safe_transition(s,a,s')",
    #   "∀π. E_π[Σ reward_fn] > 0 → P_π(◇at_target) = 1"
    # ]

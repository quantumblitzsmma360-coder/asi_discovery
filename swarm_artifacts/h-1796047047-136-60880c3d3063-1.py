@dataclass
class TaskSpec:
    seed: int = 137
    objective: str                          # Natural language goal
    constraints: List[Constraint]           # Hard/soft constraints
    success_criteria: List[Predicate]       # Verifiable end conditions
    horizon: int                            # Max steps
    state_space: StateSpace                 # Observable state dims
    action_space: ActionSpace               # Action dims

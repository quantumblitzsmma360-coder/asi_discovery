@dataclass
class AgentState:
    agent_id: int
    capabilities: np.ndarray          # c_i ∈ ℝ^d
    role: Optional[Role] = None
    role_confidence: float = 0.0
    neighbor_views: Dict[int, NeighborView] = field(default_factory=dict)
    task_estimates: Dict[int, TaskEstimate] = field(default_factory=dict)
    pheromone_map: Dict[RoleType, float] = field(default_factory=dict)
    exploration_rate: float = 0.3
    convergence_counter: int = 0

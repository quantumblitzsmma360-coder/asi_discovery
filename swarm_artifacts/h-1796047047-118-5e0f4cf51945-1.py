@dataclass(frozen=True)
class Role:
    role_id: str
    required_caps: CapabilityVector
    soft_caps: Dict[CapabilityType, float]  # preference weights
    responsibilities: Set[str]  # task primitives
    authority_level: int  # 0=leaf, 1=coordinator, 2=supervisor
    max_holders: int
    tenure_min: float  # minimum hold time (seconds)
    tenure_max: float  # maximum before re-election
    
    def fitness(self, agent: AgentProfile, context: 'SwarmContext') -> float:
        """Multi-objective fitness for role assignment"""
        cap_match = 1.0 - agent.capabilities.distance(self.required_caps)
        energy_factor = agent.state.get('battery', 1.0)
        load_factor = 1.0 - agent.state.get('load', 0.0)
        stability_bonus = 0.1 if agent.current_role == self else 0.0
        neighbor_synergy = self._compute_synergy(agent, context)
        return 0.4*cap_match + 0.2*energy_factor + 0.2*load_factor + 0.1*stability_bonus + 0.1*neighbor_synergy
    
    def _compute_synergy(self, agent: AgentProfile, context: 'SwarmContext') -> float:
        # Prefer role distributions that maximize coverage diversity
        held_roles = {n.current_role for n in context.agents.values() 
                     if n.agent_id in agent.neighbors and n.current_role}
        diversity = 1.0 - len(held_roles) / max(1, len(context.active_roles))
        return diversity

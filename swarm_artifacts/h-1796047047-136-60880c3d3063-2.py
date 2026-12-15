class RewardDecomposer(nn.Module):
    """Maps task spec → verifiable sub-rewards with proofs"""
    
    def __init__(self, d_model=512, n_heads=8, n_layers=6):
        super().__init__()
        self.encoder = TransformerEncoder(d_model, n_heads, n_layers)
        self.sub_reward_heads = nn.ModuleList([
            SubRewardHead(d_model) for _ in range(MAX_SUB_REWARDS)
        ])
        self.verifiability_scorer = VerifiabilityScorer(d_model)
        
    def forward(self, task: TaskSpec) -> DecompositionResult:
        # Encode task into latent representation
        z = self.encoder(embed_task(task))
        
        # Generate candidate sub-rewards with formal specs
        candidates = []
        for head in self.sub_reward_heads:
            r_i, spec_i, proof_sketch = head(z)
            v_score = self.verifiability_scorer(spec_i)
            if v_score > VERIFIABILITY_THRESHOLD:
                candidates.append(SubReward(r_i, spec_i, proof_sketch, v_score))
        
        # Select minimal covering set via ILP
        selected = self._minimal_cover(candidates, task.success_criteria)
        return DecompositionResult(selected, coverage_proof=verify_coverage(selected, task))

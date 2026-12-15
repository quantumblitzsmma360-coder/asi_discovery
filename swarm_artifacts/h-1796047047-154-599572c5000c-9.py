def compute_role_gradients(agents, tasks, reward_fn):
    # Estimate marginal contribution of each agent to each task
    marginal = np.zeros((len(agents), len(tasks)))
    for i, agent in enumerate(agents):
        for j, task in enumerate(tasks):
            with_agent = reward_fn(agents, tasks)
            without_agent = reward_fn([a for k,a in enumerate(agents) if k!=i], tasks)
            marginal[i,j] = with_agent - without_agent
    return marginal  # Agents specialize where marginal contribution highest

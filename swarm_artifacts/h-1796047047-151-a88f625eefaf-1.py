def verify_decomposition(R, components, weights, trajectories, delta=1e-4):
    """
    Verifies R = sum w_k R_k + epsilon with ||epsilon||_inf <= delta
    """
    max_residual = 0
    for traj in trajectories:
        for (s,a,s_) in traj:
            reconstructed = sum(w * c(s,a,s_) for w,c in zip(weights, components))
            residual = abs(R(s,a,s_) - reconstructed)
            max_residual = max(max_residual, residual)
    return max_residual <= delta, {"max_residual": max_residual}

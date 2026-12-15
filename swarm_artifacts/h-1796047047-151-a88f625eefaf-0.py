def verify_component(R_k, spec_k, trajectories, delta=1e-6):
    """
    Verifies R_k matches its formal specification.
    Returns (bool, evidence_dict)
    """
    violations = []
    for traj in trajectories:
        for (s,a,s_) in traj:
            expected = spec_k.eval(s,a,s_)
            actual = R_k(s,a,s_)
            if abs(expected - actual) > delta:
                violations.append((s,a,s_, expected, actual))
    return len(violations) == 0, {"violations": violations}

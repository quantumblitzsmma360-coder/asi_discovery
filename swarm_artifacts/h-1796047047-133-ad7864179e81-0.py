def drnp_round(agent_i, neighbors, roles, max_iters=3):
    bids = {k: compute_bid(agent_i, k) for k in roles}
    
    for _ in range(max_iters):
        # Broadcast bids to neighbors
        recv = broadcast_receive(bids, neighbors)
        
        # Max-consensus per role
        for k in roles:
            max_bid = max([bids[k]] + [r[k] for r in recv])
            if bids[k] < max_bid - 1e-6:
                bids[k] = 0  # Withdraw
        
        # Recompute with updated competition
        bids = {k: compute_bid(agent_i, k) if bids[k] > 0 else 0 for k in roles}
    
    # Assign highest non-zero bid
    assigned = max(bids, key=bids.get) if max(bids.values()) > 0 else None
    return assigned

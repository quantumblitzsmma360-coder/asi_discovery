class ATR_Agent:
    def __init__(self, n_tasks, theta_0=1.0, alpha=0.01, beta=0.1, n=2):
        self.theta = np.full(n_tasks, theta_0)
        self.alpha, self.beta, self.n = alpha, beta, n
    
    def select_task(self, stimuli):
        probs = stimuli**self.n / (self.theta**self.n + stimuli**self.n)
        probs /= probs.sum()
        return np.random.choice(len(stimuli), p=probs)
    
    def update(self, task_idx):
        self.theta[task_idx] -= self.beta
        self.theta += self.alpha * (self.theta_0 - self.theta)

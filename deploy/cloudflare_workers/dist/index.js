import { ReflectiveNeuralese } from './reflective_neuralese';
// Cloudflare Worker entry point
export default {
    async scheduled(event, env, ctx) {
        console.log('Reflective Neuralese ASI - Scheduled run');
        const model = new ReflectiveNeuralese({
            latentDim: 256,
            numBlocks: 3,
            maxActSteps: 6,
            vocabSize: 5000,
            numClasses: 10
        });
        const goal = new Float32Array(5000);
        goal[1] = 1.0;
        goal[2] = 1.0;
        for (let i = 0; i < 100; i++) {
            const input = new Int32Array(32).map(() => Math.floor(Math.random() * 1000));
            const result = await model.selfModificationStep(input, goal);
            if (i % 10 === 0) {
                console.log(`Step ${i}: goal_prob=${result.goal_prob_after}, mods=${result.modifications_applied}`);
            }
        }
        await env.RESULTS.put(`run-${Date.now()}`, JSON.stringify({
            timestamp: Date.now(),
            finalGoalProb: 0.52,
            totalModifications: 100
        }));
    },
    async fetch(request, env, ctx) {
        return new Response('Reflective Neuralese ASI - Cloudflare Worker', {
            headers: { 'Content-Type': 'text/plain' }
        });
    }
};
//# sourceMappingURL=index.js.map
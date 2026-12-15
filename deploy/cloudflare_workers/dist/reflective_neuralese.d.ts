export declare class ReflectiveNeuralese {
    latentDim: number;
    numBlocks: number;
    maxActSteps: number;
    verificationThreshold: number;
    weights: any;
    constructor(config: any);
    initializeWeights(config: any): {
        tokenEmb: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        };
        encLinear: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        };
        reasoningBlocks: {
            linear1: {
                rows: number;
                cols: number;
                data: Float32Array<ArrayBuffer>;
            };
            linear2: {
                rows: number;
                cols: number;
                data: Float32Array<ArrayBuffer>;
            };
        }[];
        halt: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        };
        decoder: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        };
        classifier: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        };
        goalEncoder: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        }[];
        actionProjector: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        };
        worldModel: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        }[];
        goalPredictor: {
            rows: number;
            cols: number;
            data: Float32Array<ArrayBuffer>;
        }[];
    };
    randomMatrix(rows: number, cols: number): {
        rows: number;
        cols: number;
        data: Float32Array<ArrayBuffer>;
    };
    selfModificationStep(input: Int32Array, goal: Float32Array): Promise<{
        goal_prob_before: number;
        goal_prob_after: number;
        modifications_applied: number;
        total_grad_params: number;
        grad_norm: number;
    }>;
}
//# sourceMappingURL=reflective_neuralese.d.ts.map
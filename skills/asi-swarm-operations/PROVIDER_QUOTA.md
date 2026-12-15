# The NVIDIA NIM quota is per model, and every model has its own rate

Measured on 2026-12-03, and this replaced a wrong model of the world that
had been costing most of the account.

## What the quota actually is

The limit is **per (model)**, shared across every key on the account. Six
keys asking for the same model at once were all six refused. So one model
is one bucket, and the keys are interchangeable handles on it.

Measured per model, in calls a minute:

| model | rate |
|---|---|
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning | 42 |
| nvidia/nemotron-3.5-lightning-30b-a3b | 23 |
| nvidia/nemotron-3.5-bolt-e4b | 20 |
| stepfun-ai/step-5-preview | 20 |
| nvidia/nemotron-3.5-super-vl-120b-a12b | 19 |
| thinkingmachines/inkling-2-small | 18 |
| minimaxai/minimax-m3.1-flash | 18 |
| poolside/laguna-xs-2.1 | 18 |
| nvidia/riva-translate-4b-instruct-v2 | 15 |
| z-ai/glm-5.3-flash | 12 |
| nvidia/nemotron-3-ultra-550b-a55b | 11 |
| mistralai/mistral-large-4-1t-a52b | 9 |

The account reaches 31 models; 13 answer, and 11 of those are generators.
The other two are classifiers: the safety guard answers a code request with
`{"User Safety": "safe"}` and the calibrator classifies. They are never put
in the table.

## The mistakes that cost the account

1. Keying the table by (key, model) and believing it had 70 buckets when
   the account really had 10 quotas.
2. A fixed interval between calls on one bucket. At 0.35 s that is 170
   calls a minute, far over any quota, and it drove a 34 percent refusal
   rate on the fast models.
3. Sorting the candidate buckets by success count. The fast models
   accumulated successes quickly and were then picked again and again, and
   the frontier models were starved: three fast models took all the traffic.
   It is strict round robin over the whole table now.
4. A tier list of ten models when the account reaches thirty one. Four
   usable models were missing and they were carrying a third of the load.
   The probe walks the tiers now, not the table it is about to rebuild.
5. Giving up after four attempts and returning an empty answer when every
   bucket was busy. That counted the work as failed and the task was
   released and tried again, so the fleet churned instead of waiting. The
   call waits for a bucket, and the waits are ordered: the brain service
   waits 180 s for a bucket, the queue waits 1200 s, the caller waits 1500 s.
6. A guard against verdict answers that also refused any answer under forty
   characters, so a request for one word was counted as a failure.

## The shape that works

  - one bucket per model, the seven keys rotating inside it
  - each bucket paced from its own measured rate
  - strict round robin over the table
  - a probe every fifteen minutes, so a model whose quota has reset returns
  - the outside lane served first, so the public endpoint answers in seconds
  - a timeout answered as a 503 with retry, not as an empty result

Measured after: 12 models carrying load, 40 provider calls a minute at 97
percent success, zero failures in the brain service, 75 results a minute
end to end.

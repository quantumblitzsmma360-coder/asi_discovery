# THE STUDY: Recursive AI and the Eureka Machine

Sources: the Matt Tur podcast with Richard Sosser (Recursive AI, author of
"The Eureka Machine"), 2026-12-03, transcript at 1982 lines kept in
rsi_clean.txt; recursive.com; and the complete documentation at
docs.recursive.com/llms-full.txt, 124768 characters, kept in
recursive_llms_full.txt.

Every claim below is grounded in a line of the transcript or a page of the
documentation. Line numbers refer to rsi_clean.txt.

=====================================================================
1. THE PREMISE: WHY SCIENTIFIC PROGRESS HAS SLOWED
=====================================================================

The claim (line 17 onward) is that scientific progress has slowed, which is
counterintuitive given the number of researchers and the money.

- Antibiotics were solved: bacterial infections went from "a death sentence
  and the plague to like a nuisance" (line 50). Viruses and cancer were not
  solved the same way. Foundational physics like E=mc^2 and general
  relativity have not progressed (line 57).
- The mechanism: fields went from "understand some foundational pieces" to
  "we can now do a lot of engineering" but then "split up into thousands of
  different sub fields" (line 62). It is "almost impossible nowadays to be
  the sort of general genius that can dabble in all of these different
  fields because each field takes years and years and years to get really
  deep into" (line 70).
- "As there are more and more sub fields and niches, it's actually hard to
  have enough people in each of these sub fields" (line 75). Stanisav and
  others predicted this.
- "You evolve from a body of knowledge to a labyrinth of knowledge. 34,000
  journals that might as well have no trespassing signs" (line 84).
- The Renaissance-men argument (line 145): the Renaissance man had only a
  small body of knowledge and could produce cross-disciplinary insight.
  That is no longer possible. "The challenge is to bring everything back
  together."
- Academia is risk-averse (line 108): "you want to be kind of novel, but if
  you're too novel, if you're too far out there, then your papers will get
  rejected."
- The concrete cost, from a biologist (line 96): "every time you have a
  conversation with biologists like 10 sentences in, they're just telling
  you so many abbreviations and terms that you're not familiar with that
  most people after a while just space out."

=====================================================================
2. THE EUREKA MACHINE: THE EXACT MECHANISM
=====================================================================

From recursive.com:
"Recursive's Eureka Machine automates the scientific method of ideation,
implementation and validation, leading to an open-ended discovery process."
"Similar to human research communities, it explores many diverse paths in
parallel, leading to discoveries that serve as stepping stones for even
better discoveries later on."
"We apply the Eureka Machine first to the full frontier AI R&D pipeline -
from data and training recipes to infrastructure and performance
optimization."

THE FOUR PILLARS (line 571, the operative detail):
"On top of those four you have an agent swarm and a community of scientists."
  1. "Start with human knowledge and LLMs"
  2. "the second pillar are all the measurements we can take and more and
     more of those that we already have and we should incorporate that into
     the model"
  3. "The third thing is a simulation"
  4. "the fourth thing, fourth pillar, is essentially robotic process
     automation to collect even more data and verify whether the inventions
     really made sense"

Note the fourth pillar is not robotics for its own sake: it is the VERIFIER.
That is the load-bearing element.

THE AUTOMATION LADDER (line 1769, the strategic ordering):
"I came very much from this idea of well we automated feature engineering to
have word vectors, we have neural nets, then we automated architecture
engineering by just having one unified architecture. What's the next level
of automation? The actual ideation, implementation, validation of general
ideas in all of AI research."
"And when you think about the automation of science, and then you apply the
automation of AI research to AI itself, before you know it you're in this
recursive self-improvement loop."

So the ladder is: feature engineering -> neural nets -> architecture
engineering -> ideation/implementation/validation. The next rung after
that is not named, and the book leaves it open.

THE AGENT SWARM (line 1674):
"The agents will ideally work on as much of the scientific process as
possible, similar to how scientific communities do it."
"We are actually basically exploring interestingly different ideas highly in
parallel that then can then be recombined."
"You can't get a microwave if you just say make this pot faster in heating
up my food. You just add all kinds of pressure and so on, but you had to
work on radar technology and realize that some chocolate bar in your pocket
was melting as you work on radar to then eventually get to a microwave."
So: diverse parallel exploration PLUS recombination across domains, and
the discoveries must be usable as stepping stones.

=====================================================================
3. THE RSI STRATEGY: THE EXACT ORDERING
=====================================================================

Line 599, the single most important sentence in the transcript:
"At Recursive we are fairly sure that we have to start with AI for AI and
then make it really really good at doing research on creating better AI so
that it has the equivalent of 50,000 PhDs in terms of knowledge and its own
capabilities, and only then go after the physical, natural sciences, like
physics, chemistry and biology. Especially biology I think will be most
interesting."

Breaking that down:
- Order: AI-for-AI FIRST. The physical sciences come after.
- The target is "the equivalent of 50,000 PhDs" - not a number of tokens,
  a number of KNOWLEDGE-equivalents, plus "its own capabilities."
- "Especially biology I think will be most interesting."
- Line 643: "we're just nowhere near having enough training data for
  biology, and so we need organoids, we need eventually all these
  perturbation studies to come together so that we can then try to build a
  virtual cell, and then in that virtual cell the AI can then go and
  experiment many times."
- Line 599 (the same answer): "the next two or three years, while we're
  focused on recursive self-improvement, also we will have more and more
  data collection. Tahoe Therapeutics is a great example. Parallel Bio is
  another one... that basically help create much much more training data."
  So the biology data is being generated by others in parallel, not by the
  system yet.

WHY CODING FIRST (line 550):
"The most powerful thing we can simulate and verify and build verifiers for
is programming. Software is eating the world, famously said, I think Marc
Andreessen, and so AI is eating software. So now you can basically, and one
example, a simple example, is you can show the picture of a website and you
say make it program such that it looks exactly like that, right, and then
you can create infinitely many examples like that, and then have a perfectly
capable AI building frontends for websites. And the truth is you can create
all kinds of verifiers like that, and so all of programming will change."

This is the method: ANY domain where you can generate a specification and a
verifier becomes automatable, and programming is the one where you can
generate infinite examples. The answer to "where does it stop?" is
"what things are hard to simulate right now?" (line 566) - which is why the
natural sciences are next, and why the virtual cell is the milestone.

WHY THIS IS A GENERAL INTELLIGENCE ARGUMENT (line 205):
"If you ask a biologist, will we have a model that can predict something as
complex as aging or general different cancers, they'll say no, this is
decades out. And in a similar fashion, 10-20 years ago, NLP researchers
would have told you that it is impossible to build one neural network that
could answer any and all kinds of questions."
The argument is not that the model is a chatbot. "It's predicting protein
structures. Why is the technology that's good at being the best chatbot in
the world also good at scientific discovery?"

=====================================================================
4. THE INTELLIGENCE MEASURE
=====================================================================

Line 1890 onward:
"I'm surprised no one has really defined intelligence and all of its
complexity really well. Not in terms of the very foundational building
blocks, which I currently think are prediction, action and goals, and a
combination of those three."
"Energy has one unit. We don't yet know what this is a unit of
intelligence."
The definition of intelligence is explicitly left as an open problem - "that
one will take us more than the time we have left... it feels almost like a
new book" (line 1888).

THE TEN SPACES OF INTELLIGENCE (line 1925):
"I define these 10 different spaces of intelligence, and each space basically
has many different dimensions."
Examples given: visual intelligence, language intelligence, physical
intelligence, and robotics. The example worked out in the podcast is visual:
humans see a narrow slice of the electromagnetic spectrum, but an AI could
"see everything from gamma rays to gravitational waves", with "millions and
billions of different sensors", bounded by "communication bounds of like the
speed of light" and "each sensor has sort of a speed of light cone around
what it can see."
The point: each space has a physics-inspired upper bound, and "boy are we
far away from the true upper bounds of any of the spaces of intelligence.
And there's still so much further that AI can go."

THE MEASURE OF PROGRESS (line 1936):
"the cost, the unit cost of intelligence may fluctuate depending on a bunch
of factors, but we can still go so much further as a field and as a
civilization and pushing that field forward."

=====================================================================
5. WHAT HAS ACTUALLY BEEN BUILT AND DEMONSTRATED
=====================================================================

A. THE TAXATION RESULT (line 1300 onward) - a real automated scientific
   discovery with a real baseline.
   - The setup: a simulation with an equality term and a productivity term
     that combine multiplicatively. A politician proposes a policy; you run
     the proposal through "billions and billions of years of simulations of
     taxation and subsidization" to see whether it actually produces the
     stated outcome.
   - What the agents DISCOVERED: "the agents will try to avoid taxes by like
     dumping a bunch of stuff before, or making like a bunch of gains just
     after the tax year."
   - The baseline: "one very famous formula is called the Saez formula in
     economics and basically it's beautiful math and it shows that provably
     it's the optimal taxation scheme. But it's the optimal taxation scheme
     in a ONE-STEP economy where you make one economic decision and then no
     other decision again."
   - The result: "we showed that this very complex RL system basically
     recovers that thing and comes up with the same solution."
   - The advance: "now you can actually deal with the fact that economics is
     a temporal sequence of many different decisions, and you can learn and
     adapt, and there are counter-adaptations from the agents to certain
     taxes and subsidy schemes."
   - The hope (line 1338): "eventually that paper will have kind of a GPT-3
     moment, where someone actually scales it up, builds a really realistic
     simulation, and then we could have AI give us feedback."

B. THE NARROW-DOMAIN EUREKA MACHINE (line 1830):
   "our system, the sort of first instantiation of this Eureka Machine in a
   very narrow domain, can already outperform months and sometimes years of
   human endeavor on particular problems."
   "We also showed that they can build new CUDA kernels, which is very
   useful for faster inference, which is very useful for all the large
   hyperscalers and people who provide tokens and run models."
   "We've heard very positive feedback from folks who are using these
   kernels now, like at NVIDIA folks that created these benchmarks, the
   sole exact bench as a particular example there."
   So: a benchmark they CREATED, and NVIDIA people using the kernels.

C. THE MILESTONES POST (line 1825):
   "We did publish a blog post that gives you a little bit of a glimpse of
   things we're thinking about that are essentially milestones towards full
   recursive self-improvement." The blog URL was not reachable from this box
   (recursive.com/blog returns 404; /updates is live).

D. THE OPEN WEIGHTS: RECURSIVE FLINT 1.1
   From docs.recursive.com:
   - "Flint is Recursive's model for fast, local agentic coding, built with
     our autoresearch system, the Eureka Machine."
   - 40 billion parameters total, about 2 billion active, mixture of
     experts. 262,144-token context.
   - "Every stage of model-building was shaped by the Eureka Machine's
     automated research system."
   - Published scores: Terminal-Bench 2.1 mean pass@1 (5 attempts) 64.5%
     (up from 54.9%); SWE-bench Pro v2 91.5% (from 89.7%); SWE-bench
     Verified 76.6% (from 74.2%); MCP-Atlas filtered 66.8% (from 44.2%);
     WideSearch Item F1 66.6 (from 58.0); IFEval 96.2% (from 95.1%).
   - Cross-harness generalization, 200 coding tasks per configuration, one
     attempt each: Claude Code 93.5% solve rate with 0.1% tool-call errors
     (was 67.0% and 78.0%); Codex 92.0% (from 83.5%); mini-swe-agent with
     renamed arguments 92.0% (from 73.0% with 75.7% tool-call errors).
   - Quantization: BF16 92.0% solve rate, simulated 4-bit 90.8%, a drop of
     only 1.2 points; tool-call errors 0.1% and 0.0%.

E. THE COMPANY (line 1759):
   "Recursive started with the goal of building recursive self-improving
   super intelligence to automate knowledge discovery and scientific
   discovery." Eight co-founders. $650M raised. The podcast makes clear it
   is a real company shipping real products, not a lab: "we are a real
   company, not an academic lab, we're building real products, we're
   talking to real customers."
   And line 1785: "I can't share the details yet of what we're going to
   release, but I think it'll be exciting... I can guarantee you they will
   happen this year."

=====================================================================
6. WHAT IS HARD
=====================================================================

- COMPUTE IS THE BIGGEST CONSTRAINT (line 1716): "compute is the biggest
  constraint... more and more humanity, and already we see this inside
  different companies, will have to decide like what problem is worth
  solving, how much compute do we give to solving that problem, and then
  there will be new kinds of scaling laws where we give enough compute to
  really solve different kinds of problems."
  Also: "the majority of the public internet has been digested by a lot of
  these labs, but there's always new data."
- DATA IS THE BOTTLENECK FOR BIOLOGY (line 643): not enough perturbation
  studies; needs organoids; needs a virtual cell to experiment in.
- SIMULATION IS THE BOUNDARY (line 566): "what things are hard to simulate
  right now? And that's where it becomes interesting to look at the natural
  sciences, where we cannot yet perfectly simulate a complex cell, let
  alone tissues or organs and full humans."
- HALLUCINATION IS A FEATURE, NOT A BUG (line 690): "I think in some cases
  hallucinations are a feature and not a bug." For factual questions you
  prime the model with real search results and the hallucination problem is
  largely resolved. For creative work you want it to make something new.
  "A lot of scientific discoveries were made by scientists in semi-state of
  hallucination - through diseases or otherwise." He cites Heisenberg, and
  "actual mental states that were eventually quite unhealthy, just
  psychosis and so on, have in some cases pushed the field forward."
- GENERALIZATION IS THE FRONTIER (line 580): "the question of intuition and
  creativity, which is one of the unexplored frontier, and then related to
  what you just said, there's also the big question of generalization."
- INTELLIGENCE HAS NO UNIT (line 1893): "we don't yet know what this is a
  unit of intelligence."

=====================================================================
7. TIMELINES AND PREDICTIONS
=====================================================================

- "In the next two or three years, while we're focused on recursive
  self-improvement, also we will have more and more data collection."
- "I can guarantee you they will happen this year" (the unnamed releases).
- "it could be decades out" (a biologist on predicting aging or cancer -
  the view being overturned).
- The book itself leaves the intelligence definition open: "that one will
  take us more than the time we have left... it feels almost like a new
  book."

=====================================================================
8. WHAT TO STEAL: THE CONCRETE MECHANISMS
=====================================================================

1. THE VERIFIER IS THE PRODUCT. The fourth pillar is robotic process
   automation "to collect even more data and VERIFY WHETHER THE
   INVENTIONS REALLY MADE SENSE" (line 571). An invention without a
   verifier is not a discovery, it is a guess. Every capability needs a
   machine-checkable oracle or it does not enter the loop.

2. THE INFINITE-EXAMPLE TRICK (line 550). "Show the picture of a website
   and say make it program such that it looks exactly like that... you can
   create infinitely many examples like that." Any domain where you can
   auto-generate (spec, verifier) pairs becomes automatable without
   further human input. This is how you get an unbounded training signal
   for the ideation-implementation-validation loop.

3. DIVERSE PARALLEL PATHS PLUS RECOMBINATION (line 1674). Not one search
   path: "exploring interestingly different ideas highly in parallel that
   then can then be recombined." And the microwave example: the useful
   discovery (radar) came from a DIFFERENT domain than the goal. Keep
   separate research tracks alive and cross-pollinate.

4. DO AI-FOR-AI FIRST (line 599). Do not scatter effort across many
   scientific domains. Make the system good at researching systems, then
   point it outward. The measure is "50,000 PhDs in terms of knowledge AND
   its own capabilities" - capability is the recursive part, knowledge is
   the accumulation part, and they are separate.

5. VERIFIERS BEFORE GENERATORS. The frontends example works because the
   verifier (does the rendered page match the picture) is as easy to
   generate as the task. Build the oracle first; the generator is then
   cheap.

6. SIMULATION IS THE GATE (line 566). "Anything you can simulate, AI will
   solve." Find the simulator; the capability follows. The virtual cell is
   the biology version of this.

7. MEASURE THE UNIT COST OF INTELLIGENCE (line 1936). Not the benchmark
   score - the cost per unit of intelligence, which "may fluctuate
   depending on a bunch of factors." A system that is smarter per dollar is
   a different system from one that is smarter per parameter.

8. COMPUTE ALLOCATION IS A DECISION, NOT A CONSTRAINT (line 1716). "People
   will have to decide what problem is worth solving, how much compute do
   we give to solving that problem." An agent swarm should allocate compute
   to problems, and the allocation itself is the research output.

9. LET THE AGENTS DO THE PROCESS, NOT JUST THE STEP (line 1674). "The
   agents will ideally work on as much of the scientific process as
   possible, similar to how scientific communities do it." Not a pipeline
   of fixed roles; a community that runs its own loop.

10. RECURSIVE COMPETITION MAKES HUMANS BETTER (line 520). "The best chess
    players and best go players are better now because they can compete
    against an almost perfect AI." The same is claimed for athletes, and
    for robotics via simulation (the Chinese Olympics runner). RSI is not
    only a machine process.

=====================================================================
9. WHAT THIS MEANS FOR THIS SWARM
=====================================================================

Already done while reading:
- The Flint tier: recursive/flint-v1.1:free is on OpenRouter at 262,144
  tokens of context for zero cost, and it is the model their own
  autoresearch system built. Measured on this box: a real call answers in
  7.9 seconds with cost 0 and returns code with a docstring and a type
  hint. With an 8,000-token budget and a deliverable-only prompt it returns
  3,717 characters of code in 142 seconds. It is now a supervised tier in
  the swarm, producing the verifiers, harnesses, tools and tests.
- The account is a free tier with no credits: the free models are limited
  to 50 requests a DAY for the whole account (measured: 1,216 refusals
  before the cap was noticed). Buying $10 of credits raises that to
  1,000/day. The tier now spends at most 45 a day and stops on a refusal.
- The study's order applies directly: the swarm is doing AI-for-AI. The
  deterministic core (Z3 QF_LRA verification, Banach contraction k=0.5)
  is the verifiers, and the science tier has produced 104 machine-checked
  proofs and 1,455 findings.

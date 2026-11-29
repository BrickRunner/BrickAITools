# Product experiment design

Project-authored procedure, MIT, reviewed 2026-11-28. Applicable to product A/B tests and staged feature evaluations; statistical assumptions require review for the actual population.

Define the decision the experiment will inform before selecting a metric. State the hypothesis, treatment, eligible population, randomization unit, exposure event, primary outcome, guardrail metrics, and minimum detectable effect. Choose an observation window that covers the user behavior of interest and check interference between users or accounts. Instrument assignment and outcome separately; do not build cohorts from post-exposure behavior. Predefine exclusions, stopping rule, and analysis plan. Verify sample-ratio mismatch, missing data, and metric definitions before interpreting results. Report effect size and uncertainty, not only a significance flag; document operational costs and any subgroup analysis as exploratory unless prespecified.

Completion requires a reproducible assignment/measurement plan, a decision rule, and a clear account of uncertainty and guardrails. A written experiment plan is not evidence that an experiment has run.

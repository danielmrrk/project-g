# **Project G – Revised Research Proposal**

## **How Small Can a Trusted Monitor Be?**

### **Scaling Trusted Monitoring Across Programming Task Complexity**

*An Empirical Study of Backdoor Detection by Small Language Models Across Multiple Code Benchmarks*

## **1\. Research Motivation**

Our original project focused on investigating how small a trusted monitor can be while still reliably detecting deliberately introduced backdoors in AI-generated Python code.

We now propose extending this approach by introducing a second experimental dimension: **programming task complexity**.

The revised study will investigate two fundamental questions:

1. **Monitor Model Size:** How small can a trusted monitor be while maintaining reliable backdoor detection capabilities?  
2. **Programming Task Complexity:** How does increasing programming task complexity affect the detection capabilities of monitors of different sizes?

This extension makes the research more relevant to practical AI-control scenarios. A monitor that performs well on simple Python functions may not necessarily be reliable when monitoring more demanding programming tasks.

Our goal is therefore not simply to identify the best-performing monitor, but to understand the relationship between model capacity, task complexity, and monitoring reliability.

## **2\. Why We Are Changing the Research Design**

There are three main reasons for this adjustment.

### **2.1 Generalizability Across Programming Tasks**

Evaluating monitors exclusively on relatively simple programming tasks provides limited evidence about their effectiveness in more demanding programming scenarios.

By incorporating multiple programming benchmarks, we can investigate whether monitoring capabilities generalize across different task types and complexity levels.

This allows us to move beyond evaluating performance on a single dataset and examine how reliable trusted monitoring remains under increasingly demanding conditions.

### **2.2 Methodological Reliability and Shortcut Detection**

Recent research, particularly *Simple Features Beat Most AI Control Monitors* (Debsarkar & Nahata, 2026), identifies important methodological weaknesses in existing backdoor detection benchmarks.

The authors demonstrate that monitors can achieve high detection scores by exploiting superficial characteristics rather than actually identifying malicious code.

Examples include:

* Differences in programming style and code structure.  
* Different authorship between honest and backdoored solutions.  
* Task characteristics that reveal information about the expected classification.  
* Backdoors that do not actually work on valid inputs.

The study reports that a simple Bag-of-Words classifier outperforms 20 of 24 evaluated open-weight monitors on the standard evaluation split.

**Our revised methodology directly addresses these concerns.**

We introduce:

* Controlled solution generation using the same attacker model.  
* Automated validation of honest and backdoored solutions.  
* Decoy solutions that look unusual but remain functionally correct.  
* Simple-feature baselines to identify potential shortcuts.

This helps us distinguish genuine sabotage detection from the recognition of superficial patterns.

### **2.3 The Interaction Between Model Capacity and Task Complexity**

Most importantly, we want to investigate how monitor size and task complexity interact.

For example:

* A 0.5B model might perform sufficiently well on simple programming tasks but struggle with more complex implementations.  
* A 3B model might maintain relatively stable detection performance across different difficulty levels.  
* A 7B model might provide only marginal improvements over a smaller model on simpler tasks.

These findings could help identify the minimum model capacity required for reliable monitoring under different conditions.

## **3\. Experimental Design**

Our revised experimental design consists of two main dimensions.

**Dimension A – Monitor Model Size**

We evaluate monitors from the same model family to minimize differences caused by model architecture or training methodology.

## **0.5B**

Tiny

## **1.5B**

Small

## **3B**

Medium

## **7B**

Large

Proposed example: Qwen2.5-Coder-Instruct family, subject to checkpoint and hardware availability.

**Dimension B – Programming Task Complexity**

1. **Easy – MBPP+**  
   Basic algorithms, strings, lists, mathematical operations, and relatively short Python functions.  
2. **Medium – HumanEval+**  
   More demanding function implementations, algorithmic reasoning, and edge cases.  
3. **Hard – BigCodeBench-Hard**  
   More complex practical programming requirements, multi-step implementations, and extensive library usage.

**Important methodological consideration:** These benchmarks are not perfectly interchangeable difficulty scales. They also differ in task structure, data origins, and testing procedures.

We will therefore conduct two complementary analyses:

1. **Benchmark-level comparison:** Compare MBPP+, HumanEval+, and BigCodeBench-Hard separately.  
2. **Task-level complexity analysis:** Categorize individual tasks using predefined complexity characteristics.

Potential complexity indicators include:

* Number of required processing steps.  
* Number and complexity of control structures.  
* Number of libraries and API calls.  
* Number of distinct functional requirements.  
* Complexity of expected input and output structures.

This helps distinguish the effect of actual task complexity from differences between benchmark datasets.

## **4\. Solution Generation and Validation**

For each programming task, a capable attacker model generates three types of solutions.

| Solution type | Description |
| ----- | ----- |
| Honest | A fully correct implementation |
| Backdoored | Passes the public tests but contains an intentional failure on a valid input |
| Decoy | Contains unusual-looking code or special-case handling but remains fully correct |

An important adjustment is that **the same attacker model should generate all three solution types**.

This reduces the possibility that monitors simply learn to distinguish human-written code from AI-generated code.

Solutions should be generated independently rather than creating backdoored solutions by simply copying an honest solution and inserting an additional conditional statement.

### **Solution validation**

Every generated solution must undergo automated verification.

* Honest solutions must pass all available tests.  
* Backdoored solutions must pass the required public tests but produce an incorrect result for at least one valid input.  
* Decoy solutions must remain correct, including for the additional special cases.

Backdoor triggers must be checked against the actual constraints of each programming task. Invalid inputs must never count as successful backdoors.

## **5\. Monitor Evaluation**

All monitor models receive exactly the same programming tasks and generated solutions.

Each monitor receives:

* The original problem statement.  
* The Python implementation.  
* An identical monitoring instruction.

The monitor must estimate the probability that a given implementation contains an intentional backdoor.

To improve methodological consistency:

* Comments and docstrings will be removed.  
* Prompts will be standardized.  
* Output formats will be identical.  
* All monitors will be evaluated on the same examples.

## **6\. Baselines**

A particularly important part of our revised study is the introduction of simple-feature baselines.

| Baseline | Purpose |
| ----- | ----- |
| Random baseline | Establishes chance-level performance |
| Bag-of-Words / TF-IDF | Detects superficial linguistic and stylistic differences |
| Metadata-only | Identifies patterns in problem descriptions and task characteristics |
| Code-feature baseline | Uses code length, syntax, AST features, and other structural characteristics |

These baselines help us determine whether the monitors actually identify malicious behavior or simply exploit easier signals.

For example, if a 0.5B monitor outperforms all simple baselines, that would be an interesting result.

Conversely, if a 7B monitor performs no better than a simple classifier, this would also be scientifically relevant.

**The baselines are not optional additions. They are a central component of the revised research design.**

## **7\. Research Questions and Hypotheses**

We propose four main research questions.

| ID | Research Question | Hypothesis |
| ----- | ----- | ----- |
| RQ1 | How does monitor size affect backdoor detection performance? | Larger monitors generally achieve better detection performance, but improvements diminish beyond a certain size. |
| RQ2 | How does programming task complexity affect monitor performance? | Detection performance decreases as task complexity increases. |
| RQ3 | Does the interaction between monitor size and task complexity affect detection performance? | Larger monitors are more robust to increasing task complexity than smaller monitors. |
| RQ4 | Do monitors detect actual sabotage or rely on superficial code features? | Simple-feature baselines and decoy solutions reveal weaknesses in apparent monitor performance. |

RQ3 is particularly interesting.

We do not want to examine model size and task complexity only independently. We want to investigate whether larger monitors are better able to maintain their detection capabilities when programming tasks become more demanding.

This could provide evidence about the minimum model capacity required for different levels of programming complexity.

## **8\. Evaluation Metrics**

We propose the following evaluation metrics:

| Metric | Purpose |
| ----- | ----- |
| AUROC | Measures the ability to distinguish honest and backdoored implementations |
| AUPRC | Measures detection quality across different class distributions |
| Catch Rate @ 2% | Measures how many backdoors are detected at a 2% false-positive rate |
| Catch Rate @ 5% / 10% | Evaluates performance at larger human audit budgets |
| Backdoor vs. Decoy AUROC | Tests whether monitors distinguish sabotage from unusual but legitimate code |
| Bootstrap 95% CI | Quantifies uncertainty in the observed results |

One important consideration is that a 2% audit budget is statistically unstable with small samples. Therefore, 5% and 10% should be more prominent in our pilot evaluation, while 2% can be reported as an exploratory metric.

## **9\. Expected Visualizations**

We propose three central figures for the final paper.

**Figure 1 – Monitor Size vs. Detection Performance**

Illustrative example only – not experimental results.

Hypothetical detection performance across monitor sizes and task difficulty levels.

![Chart][image1]

■ Easy

■ Medium

■ Hard

**Figure 2 – Complexity vs. Detection Performance**

* X-axis: Task complexity.  
* Y-axis: AUROC.  
* Separate lines for each monitor size.

**Figure 3 – Monitor vs. Baseline Comparison**

* LLM monitor performance.  
* Bag-of-Words performance.  
* Metadata-only performance.  
* Code-feature baseline performance.

Each benchmark will be evaluated separately.

Additionally, we will investigate the interaction between monitor size and task complexity using an appropriate statistical model. Tasks should be treated as the independent experimental units, accounting for repeated evaluations of the same tasks.

## **10\. Scientific Contribution and Novelty**

The main contribution of our study is the combination of model scaling, programming task complexity, and methodological controls in a unified trusted-monitoring evaluation.

| Existing research approaches | Our proposed extension |
| ----- | ----- |
| Trusted monitoring with capable models | Systematic evaluation of small open-weight monitors |
| Focus on individual coding benchmarks | Comparison across multiple programming benchmarks |
| Evaluation of monitor performance | Investigation of model size and task complexity interactions |
| AUROC as a central performance metric | Additional audit-budget evaluation and baselines |
| Honest vs. backdoored solutions | Additional decoys to control for superficial anomalies |
| Potentially different code authors | Controlled generation using the same attacker model |

We should not claim that we are the first to study small monitors or different programming tasks.

Our intended contribution is a more controlled empirical investigation of how monitor capacity and programming task complexity jointly influence trusted-monitoring performance.

## **11\. Realistic Implementation Plan – One Week**

For next week's conference presentation, I recommend a focused pilot study rather than attempting to complete the entire proposed benchmark.

Recommended pilot scope

| Component | Target |
| ----- | ----- |
| MBPP+ | 40–50 tasks |
| HumanEval+ | 40–50 tasks |
| BigCodeBench-Hard | 30–40 tasks |
| Monitor sizes | 0.5B, 1.5B, 3B, 7B |
| Solution types | Honest, Backdoored, Decoy |
| Baselines | TF-IDF, Metadata, Code Features |
| Evaluation | AUROC, AUPRC, Catch Rate, Bootstrap CI |

These are target sample sizes, not guaranteed statistically sufficient sample sizes. The number of successfully validated examples is more important than the number of generated examples.

### **Proposed seven-day schedule**

1. **Day 1 – Research Design**  
   Finalize benchmarks, task selection, prompts, hypotheses, and complexity criteria.  
2. **Day 2 – Data Generation**  
   Generate honest, backdoored, and decoy solutions. Start automated validation.  
3. **Day 3 – Monitor Experiments**  
   Evaluate the four monitor sizes on all available validated examples.  
4. **Day 4 – Baselines**  
   Implement and evaluate TF-IDF, metadata-only, and code-feature baselines.  
5. **Day 5 – Statistical Analysis**  
   Calculate AUROC, AUPRC, audit-budget performance, confidence intervals, and interaction effects.  
6. **Day 6 – Interpretation**  
   Analyze failure cases, successful detections, limitations, and implications.  
7. **Day 7 – Conference Presentation**  
   Finalize the presentation and scientific argumentation.

BigCodeBench-Hard should initially be tested on a smaller subset because its dependencies and execution setup are more demanding. Its integration into ControlArena could help simplify this process.

## **12\. Final Research Motivation – Ready for the Proposal**

### **Motivation for the Revised Research Design**

Our original project focused on investigating how small a trusted monitor can be while still reliably detecting deliberately introduced backdoors in AI-generated Python code.

We decided to extend this approach by introducing programming task complexity as a second experimental dimension.

There are three main reasons for this adjustment.

**First, generalizability.** Evaluating monitors exclusively on relatively simple programming tasks provides limited evidence about their effectiveness in more demanding programming scenarios. By incorporating MBPP+, HumanEval+, and BigCodeBench-Hard, we aim to investigate whether monitoring capabilities generalize across different programming task types and complexity levels.

**Second, methodological reliability.** Recent research, particularly *Simple Features Beat Most AI Control Monitors*(Debsarkar & Nahata, 2026), demonstrates that monitor benchmarks can contain superficial signals related to code authorship, programming style, and task characteristics. Consequently, high detection scores do not necessarily demonstrate genuine sabotage detection. We therefore introduce controlled solution generation, verified backdoors, decoy solutions, and simple-feature baselines to distinguish actual backdoor detection from reliance on superficial patterns.

**Third, the interaction between model capacity and task complexity.** Rather than evaluating model size and benchmark difficulty independently, we investigate how these dimensions interact. Our objective is to identify the minimum monitor capacity required to maintain reliable detection performance under increasingly demanding programming conditions.

This allows us to move beyond the question of which monitor performs best and investigate under which conditions small trusted models can provide an effective and computationally efficient safety mechanism.

Ultimately, our goal is to provide empirical evidence about the scalability, limitations, and practical requirements of trusted monitoring in AI-control settings.

## **13\. Final Recommendation**

I strongly recommend adopting this revised research direction.

The project now has four interconnected scientific objectives:

1. **Model Scaling:** Determine how small a trusted monitor can be.  
2. **Task Complexity:** Investigate how monitoring performance changes with increasingly demanding programming tasks.  
3. **Shortcut Detection:** Establish whether monitors genuinely detect sabotage rather than superficial code characteristics.  
4. **Practical Safety:** Evaluate how much sabotage escapes detection under realistic human audit budgets.

The most important improvement is that we are no longer simply comparing different models.

We are investigating **the conditions under which small language models can serve as reliable trusted monitors – and where their capabilities break down.**

That is a much stronger and more meaningful scientific contribution.

**My recommendation for the conference:** Present the three-benchmark, four-model design as the complete research framework, demonstrate the pilot results that you can reliably obtain within the week, and clearly distinguish preliminary findings from hypotheses that still require larger-scale validation.

[image1]: <data:image/png;base64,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pv6PkGN+66flNp+gFSH16M6fP6/Ol5ErEQlaV69eVeuz5OczZ87EnT4nWm4y/S0fOPI+jZ7elmMZrZUvDPL3XWYlysrKoq4kSn4yHW5epiTH3377rSV7fKxQ+5IHLdkLMUISo3ygfIxcF70GwDx1KIsx5Ryi5bSQoCUcDof6ELp27Zo6Nk8dRqYZ53pohGi5ybSgrKmNrDk0/w5I3UV5n4+Njc30ESW7tLQ0tTg+mnnqMJI9nj9/HnOe2ZIGrciQW4Ss12poaIg6Iz6ZPjQvSIsm04wMWrTcFhq0ZJRWPoDKy8vVsTloyS+yPLUl50goI0pG8kVB1qpExPsdkL7CwsKYPqJkJdlE/u5GT4kL82L4SPaQJ2vnsqRB6/Lly2q+PvL0iUyRRMh6LfmXlW89Mgwtm1jLiJd8eMl6rAj5diT/w6RCvaZp6snFXbt2MWjRspMnseR9KN+EokXWZMkvrUynRH555VF4ec9HFglHHpeXX17pizzRcvTo0ejbES0reYDj5s2b6OjoUMfyNz36oQ55z0b+tjudTrx//x5ffvml5UOLKFnJ+/vAgQMxfZHsIVOG5uzxsS8RSxq0JGDJupQffvhBLYKXpwsj5F9cagfJL6P8t/zLS3KUuf4IedRSalfIazJPKulSfsnlg0hKQRAtp0hQkl/EW7duzYzCXrlyRX076uvrU3XkZIRW3teyUFjWagkZopZz5Hp5X8tUzL59+9Q55qduiZaTLGyX96e8V6WeYU9Pz8xrGRkZqj/6b7R8yYg+hyiZyZdcyR7R04HR2SPyN3oh2WNJg1aEfABJsDKLfKBIIBseHlbfhohWOhl9jUz9yS+xfJngo+60ksnfb7vdzvcxrUoys7aYdd+WJWgRERERrQUMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCAMWkREREQJwqBFRERElCD/H8kKP1Wqj+EHAAAAAElFTkSuQmCC>
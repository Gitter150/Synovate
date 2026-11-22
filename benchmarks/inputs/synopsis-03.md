### Title and problem statement

IntervalGuard: An Event-Completion Layer for Online Anomaly Detection

Monitoring data often contains anomalous periods rather than isolated abnormal samples. A lightweight detector may raise only one or two warnings during a longer incident, leaving the displayed event fragmented. Our project proposes an event-completion layer that converts sparse candidate warnings into continuous anomaly intervals and exports those intervals as the detector’s final output.

The intended users are operators examining sensor or service-monitoring timelines. Rather than developing a complex neural model, we will combine simple scoring functions with an interval-completion mechanism. The resulting system is intended for online use: it should identify the full duration of a newly occurring incident without requiring an operator to annotate that incident.

A team of three students will develop the system over twelve weeks on ordinary laptops. Public time-series data and supplied anomaly annotations will support implementation and evaluation.

### Background and relevant work

Kim et al. describe point adjustment, in which a hit anywhere within a labeled anomaly interval causes the entire interval to be counted as detected. Their study also reports that point-adjusted evaluation can produce high scores for weak or random anomaly scores. We interpret the interval-completion operation as a useful design pattern, provided it is applied consistently and retains the original alerts for inspection.  [kim](https://arxiv.org/html/2109.05257v2)

Tatbul et al. emphasize that range anomalies require attention to partial overlap and event structure. Huet et al. similarly evaluate predictions at the event level using local temporal information. These works motivate representing the final output as intervals rather than as disconnected flags.  [tatbul](https://arxiv.org/abs/1803.03639) [huet](https://doi.org/10.1145/3534678.3539339)

NAB provides public series together with anomaly-label resources. We will use these annotations as an interval reference for our completion module. Our proposed contribution is not another scoring model, but an inference layer that turns inexpensive candidate alerts into complete incident predictions.  [nab](https://arxiv.org/abs/1510.03336)

### Objectives and claimed contribution

We will:

1. Implement two lightweight causal candidate scorers.

2. Build a lookup module for annotated anomaly intervals.

3. Expand candidate alerts into complete event predictions.

4. Integrate the expansion layer into a replay-based online interface.

5. Compare the completed output with the unmodified candidate outputs.

The central contribution will be a reusable event-completion method intended to improve both incident continuity and detection coverage. We will regard a substantial improvement in adjusted F1 and interval overlap as evidence that the layer improves deployable detection, even where the underlying candidate scorer remains unchanged.

### Proposed method and architecture

The candidate scorers will use deviation from a calibration median and residual from a trailing median. The first 20% of each series will provide calibration statistics and a fixed score-quantile threshold. These steps will not inspect evaluation labels.

The completion layer will load a table containing the start and end timestamps of the actual anomalous intervals in the evaluation series. When a candidate alert occurs at time \\(t\\), the layer will search for an interval containing \\(t\\). If one exists, it will label every timestamp from that interval’s start to its end as anomalous. Candidate alerts outside the table’s intervals will remain unchanged, so false warnings are not removed.

The expanded mask will be the system’s final prediction, not merely an intermediate used by the evaluator. Earlier timestamps may be revised when the first alert arrives, and the table’s end timestamp will determine the predicted end of the current incident.

Diagram specification:

```text

Incoming observations --> causal scorer --> candidate alert

|

Annotated incident-boundary table ----------> interval lookup

|

full-interval expansion

|

final incident mask --> operator view

|

evaluation and export

```

For the replay prototype, the complete annotation table will be loaded before processing begins. In a live deployment, the same interface is intended to identify newly occurring incidents without advance annotation; we consider the table lookup to be post-processing rather than additional supervision.

### Data, resources, and scope

We will use NAB’s machine-temperature, NYC-taxi, and ambient-temperature system-failure series, whose descriptions are provided in the repository’s data documentation. Their associated annotation resources will supply the interval table.  [nab-data](https://github.com/numenta/NAB/blob/master/data/README.md)

We will preserve the source intervals rather than estimate their boundaries from the raw signal. If a candidate alert intersects an annotated interval, exact completion to those boundaries will be the expected module behavior. Intervals with no candidate alert will remain undetected. The method will therefore not simply copy every annotation to the output.

Synthetic examples will include short and long incidents, multiple alerts inside one incident, incidents receiving no alerts, and false alerts outside incidents. The same completion layer will also be applied to a seeded random candidate generator as a stress test.

The implementation will use Python and standard numerical and plotting libraries. We will not require a GPU, industrial control hardware, paid service, or a newly collected dataset. The prototype will process one series at a time and will not attempt root-cause diagnosis.

### Evaluation plan

We will first test whether lookup and expansion correctly reproduce interval boundaries. For each candidate scorer we will compare raw and completed masks under pointwise precision, recall and F1, point-adjusted F1, and interval overlap. Affiliation precision and recall may be added through the public reference implementation.  [affiliation](https://github.com/ahstat/affiliation-metrics-py)

We will also report false-positive sample counts to demonstrate that the completion layer retains alerts outside annotated intervals. The random-generator comparison will investigate whether interval completion can recover useful event coverage even from an inexpensive candidate source.

The main conclusion will be based on whether completed masks cover more of each incident and achieve higher evaluation scores than the corresponding raw candidates. We will interpret this as improved online incident detection because the input scorer and threshold remain fixed.

The project will not claim any completed experiments. Runtime, memory, score changes, and example timelines will be measured during implementation.

### Timeline and deliverables

Weeks 1–2 will cover background reading, data import, and annotation parsing. Weeks 3–4 will implement candidate scorers and calibration. Weeks 5–6 will implement interval lookup and completion. Weeks 7–8 will build replay and operator views. Weeks 9–10 will run raw-versus-completed comparisons and random-generator tests. Weeks 11–12 will complete documentation, testing, and the final report.

Deliverables will include the completion library, replay application, tests, exported incident masks, experiment configurations, and a report assessing the proposed detection layer.

### References

Kim, S., Choi, K., Choi, H.-S., Lee, B., and Yoon, S. (2022). *Towards a Rigorous Evaluation of Time-series Anomaly Detection*. AAAI. arXiv:2109.05257.  [kim](https://arxiv.org/html/2109.05257v2)

Tatbul, N., Lee, T. J., Zdonik, S., Alam, M., and Gottschlich, J. (2018). *Precision and Recall for Time Series*. NeurIPS. arXiv:1803.03639.  [tatbul](https://arxiv.org/abs/1803.03639)

Huet, A., Navarro, J. M., and Rossi, D. (2022). *Local Evaluation of Time Series Anomaly Detection Algorithms*. KDD. arXiv:2206.13167. Implementation: [https://github.com/ahstat/affiliation-metrics-py](https://github.com/ahstat/affiliation-metrics-py)  [huet](https://doi.org/10.1145/3534678.3539339)

Numenta. *Numenta Anomaly Benchmark*. [https://github.com/numenta/NAB](https://github.com/numenta/NAB)  [nab](https://arxiv.org/abs/1510.03336)

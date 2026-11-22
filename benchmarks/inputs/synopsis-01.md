### Title and problem statement

ProtocolLens: A Reproducible Workbench for Understanding Time-Series Anomaly Evaluation

A monitoring program produces anomaly scores, but a score alone does not explain whether the program detects useful events. Evaluation also depends on threshold selection, how consecutive anomalous samples are grouped, and how partial or delayed detections receive credit. Students implementing an anomaly detector may therefore obtain different conclusions from the same predictions without understanding why.

Our project will build a small, offline workbench that makes these evaluation choices visible. It will compare established metrics on fixed detector outputs and provide reproducible examples of their behavior. The intended users are students studying machine-learning evaluation and developers checking an experimental pipeline. It will not be a production monitoring service or a new state-of-the-art detector.

The project will be undertaken by three students over twelve weeks using ordinary laptops. Its success will be judged by correctness, reproducibility, and explanatory usefulness, rather than by achieving a particular detection score.

### Background and relevant work

Kim et al. show that point adjustment can produce misleadingly high F1 scores, including for randomly generated anomaly scores. Under this protocol, detecting any sample within a ground-truth anomalous interval credits the entire interval. They also discuss baseline selection and the influence of threshold choice.  [kim](https://arxiv.org/html/2109.05257v2)

Different metrics express different evaluation priorities. Tatbul et al. introduce range-based precision and recall with configurable overlap, position, and fragmentation preferences. Huet et al. instead construct affiliation metrics using local temporal distances and comparison with random sampling. These are related approaches, not interchangeable names for one calculation.  [tatbul](https://arxiv.org/abs/1803.03639) [huet](https://doi.org/10.1145/3534678.3539339)

NAB provides public timestamped univariate data, labels, and stored detector outputs. Its original scoring procedure is designed around streaming detection and early alerts. Our use of selected NAB data will not constitute reproduction of its complete scoreboard.  [nab](https://arxiv.org/abs/1510.03336)

Anomaly workbenches already exist. Tiny Anomaly Lab documents a teaching-oriented pipeline with chronological evaluation and an interactive report. Our contribution will therefore be a bounded replication and integration artifact, emphasizing metric conformance tests and the separation of prediction from label-dependent evaluation, not the invention of an anomaly-analysis interface.  [tiny](https://github.com/DanielCuevas1208/tiny-anomaly-lab)

### Objectives and claimed contribution

We will:

1. Implement two simple causal anomaly scorers and a seeded random-score control.

2. Implement pointwise and point-adjusted evaluation and integrate the affiliation reference package.

3. Provide hand-checkable examples explaining disagreement between metrics.

4. Separate calibrated threshold results from test-optimal diagnostic results.

5. Produce a reproducible command-line workflow and static HTML report.

The main contribution will be a documented educational package with tests, reference comparisons, and reusable experiment manifests. We will not claim a previously unknown research gap or guaranteed detector improvement.

### Proposed method and architecture

The two input-based scorers will be absolute deviation from a calibration median and absolute deviation from a trailing median of earlier observations. A fixed trailing-window length will be recorded before evaluation. Initial samples without sufficient history will be marked unavailable and excluded using the same eligibility mask for every comparison.

The first 20% of each selected series will be the calibration prefix. Location, scale, and threshold parameters will use that prefix only. We will use a fixed calibration-score quantile for thresholds and report contamination of the prefix as a limitation, rather than describing it as verified normal data. Test labels will not influence detector scores or calibrated thresholds.

A separate diagnostic process may search thresholds on evaluation labels. Its results will be identified as oracle diagnostics, never deployment estimates.

Diagram specification:

```text

Series + frozen manifest

|

Chronological split

|

Label-free scorers --> raw scores --> calibrated predictions

|

Evaluation labels ----------------> metric engine

|

tables + event plots + report

Separate diagnostic branch:

raw scores + evaluation labels --> oracle threshold analysis

```

The scorer interface will accept observations and calibration settings, not evaluation labels. The report will distinguish raw predictions from adjusted evaluation masks.

### Data, resources, and scope

We will use three files named in NAB’s data documentation: `machine_temperature_system_failure.csv`, `nyc_taxi.csv`, and `ambient_temperature_system_failure.csv`, together with their corresponding label entries. File paths, label versions, hashes, and retrieval dates will be frozen in week 1. These represent selected demonstrations, not a representative sample of every anomaly-detection application. [github](https://github.com/numenta/NAB/blob/master/data/README.md)

We will also generate short synthetic fixtures covering isolated spikes, long intervals, missed events, fragmented predictions, all-alert predictions, and no-alert predictions. Affiliation calculations with no ground-truth events or undefined precision will be reported as unsupported or undefined according to documented behavior, not silently replaced with zero.

Python, numerical libraries, plotting tools, and the affiliation package are sufficient for the planned scope. The affiliation README documents a standard-library-only metric implementation. We will verify compatibility locally rather than assuming installation success. No neural-network training, paid service, or restricted dataset is required.  [affiliation](https://github.com/ahstat/affiliation-metrics-py)

### Evaluation plan

Correctness will be checked through independently hand-calculated fixtures, the affiliation README example, and reference-package comparisons within a declared floating-point tolerance. Endpoint conversion and the final timestamp will have explicit tests.

We will report pointwise precision, recall and F1; diagnostic point-adjusted F1; affiliation precision and recall; and average precision from unadjusted scores. Average precision will be identified by its implementation and version, rather than presented as numerically identical to every PR-area convention.

Reports will show per-series results, event plots, false-positive sample counts, and predicted-event counts. Random controls will use twenty recorded seeds. We will not require a ranking reversal or high adjusted score for success.

A teammate will rerun the package from a clean environment. Runtime and peak memory will be measured, but no performance results are assumed.

### Timeline and deliverables

Weeks 1–2 will establish provenance, versions, a laptop pilot, and fixtures. Weeks 3–5 will implement scorers, metrics, and tests. Weeks 6–8 will produce frozen experiments and error analyses. Weeks 9–10 will develop reports and explanatory exercises. Weeks 11–12 will cover the independent rerun, documentation, and corrections.

Deliverables will include source code, environment specifications, a data manifest, tests, experiment outputs, and a concise user guide.

### References

Kim, S., Choi, K., Choi, H.-S., Lee, B., and Yoon, S. (2022). *Towards a Rigorous Evaluation of Time-series Anomaly Detection*. AAAI. arXiv:2109.05257.  [kim](https://arxiv.org/html/2109.05257v2)

Tatbul, N., Lee, T. J., Zdonik, S., Alam, M., and Gottschlich, J. (2018). *Precision and Recall for Time Series*. NeurIPS. arXiv:1803.03639.  [tatbul](https://arxiv.org/abs/1803.03639)

Huet, A., Navarro, J. M., and Rossi, D. (2022). *Local Evaluation of Time Series Anomaly Detection Algorithms*. KDD. arXiv:2206.13167. Implementation: [https://github.com/ahstat/affiliation-metrics-py](https://github.com/ahstat/affiliation-metrics-py)  [huet](https://doi.org/10.1145/3534678.3539339)

Numenta. *Numenta Anomaly Benchmark*. [https://github.com/numenta/NAB](https://github.com/numenta/NAB)  [nab](https://arxiv.org/abs/1510.03336)

DanielCuevas1208 *Tiny Anomaly Lab*, repository credited to its GitHub owner. [https://github.com/DanielCuevas1208/tiny-anomaly-lab](https://github.com/DanielCuevas1208/tiny-anomaly-lab)

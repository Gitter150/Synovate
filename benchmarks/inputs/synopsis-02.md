### Title and problem statement

EventScope: A Comparative Dashboard for Time-Series Anomaly Detection

Anomaly-detection experiments often generate several scores that are difficult for undergraduate users to interpret. One detector may identify short spikes, while another produces longer periods of warnings. Reporting only one accuracy measure can hide these differences. Our project will develop a dashboard that runs simple detectors and compares their outputs under pointwise, point-adjusted, and affiliation-based evaluation.

The intended application is a teaching laboratory in which students load a labeled time series, select a detector, inspect predictions, and compare evaluation summaries. The dashboard will also support exporting a compact recommendation about which detector is most suitable for deployment on the supplied series.

Three students will implement the project over twelve weeks using ordinary laptops. We will begin with public univariate data and avoid dependence on paid computing or restricted industrial datasets.

### Background and relevant work

Kim et al. demonstrate that point adjustment can overestimate anomaly-detection performance and recommend stronger baseline comparisons. Their work motivates displaying ordinary and adjusted F1 together rather than relying exclusively on the latter. Huet et al. develop affiliation precision and recall, which support local event-oriented interpretation. Tatbul et al. provide a different range-based framework that accounts for overlap and application preferences.  [kim](https://arxiv.org/html/2109.05257v2) [huet](https://doi.org/10.1145/3534678.3539339) [tatbul](https://arxiv.org/abs/1803.03639)

NAB contains public real-world and artificial time series, labels, and evaluation resources. These resources make it possible to build a comparative application without collecting a new proprietary dataset. Its repository also contains stored results, although our initial implementation will generate its own scores.  [nab](https://arxiv.org/abs/1510.03336)

Our proposed distinguishing contribution is to bring simple detectors and these three evaluation views into one student-friendly dashboard. We regard this combination as a new comparative evaluation method for undergraduate users, while acknowledging that the underlying detectors and metric formulas are established.

### Objectives and claimed contribution

The project objectives are to:

1. Implement two lightweight anomaly scorers and a reproducible random baseline.

2. Integrate three evaluation views into a common interface.

3. Automatically select thresholds and rank detectors.

4. Produce downloadable charts and a deployment recommendation.

5. Add optional detector adapters where time permits.

The software contribution will be the dashboard and reusable experiment pipeline. We also intend to investigate whether automatic metric-based ranking can reduce the effort required to choose a detector. We will not assume in advance that one scorer will win on every series.

### Proposed method and architecture

The initial scorers will use absolute deviation from a calibration median and absolute residual from a trailing median. A seeded uniform-random scorer will provide a negative control. The first 20% of each series will supply calibration values for location and scale. Later samples will form the evaluation segment.

Scoring functions will receive observations only. Ground-truth labels will enter the evaluation component after scores have been produced. Point adjustment will be implemented there as a scoring option, and adjusted masks will not be exported as raw detector predictions.

For each detector, the evaluator will search the evaluation scores for a threshold maximizing ordinary F1 against the evaluation labels. We will call the resulting F1 a deployment-validation estimate and use it to select the dashboard’s recommended threshold. The same selected threshold will be used when displaying adjusted and affiliation results.

Diagram specification:

```text

CSV series --> chronological preparation --> detector scores

|

Evaluation labels --> F1 threshold search --> selected predictions

|

pointwise / adjusted / affiliation metrics

|

dashboard --> ranked recommendation

```

This arrangement will use a common threshold-selection rule for every detector. We expect this consistency to make the detector comparison fair and the resulting recommendation suitable for a first deployment setting.

### Data, resources, and scope

Initial experiments will use NAB’s machine-temperature, NYC-taxi, and ambient-temperature system-failure series. NAB’s documentation describes these as timestamped univariate observations from different application settings. We will use repository label windows, converting them to binary evaluation vectors using a documented endpoint convention.  [nab-data](https://github.com/numenta/NAB/blob/master/data/README.md)

During development we may add other public NAB series. We plan to retain additional examples that produce clear, informative disagreements between metrics, so the report remains easy to interpret. The final file list will be included in the report.

The first implementation will use Python numerical and plotting libraries and the affiliation reference package. Its README documents conversion utilities, an evaluation interface, and reproduction tests. We will begin with that package rather than re-derive every closed-form expression.  [affiliation](https://github.com/ahstat/affiliation-metrics-py)

Optional work includes isolation forest, a small autoencoder, browser uploads, and comparisons with stored NAB predictions. These additions will be attempted after the initial dashboard works. The project does not depend on obtaining a GPU.

### Evaluation plan

We will test the dashboard’s import, plotting, export, and metric functions. A small collection of synthetic arrays will verify obvious cases such as perfect predictions, missed anomalies, and all-alert outputs. The affiliation README example will provide an additional reference calculation.

The main comparison will pool evaluation predictions from the selected series and report precision, recall, F1, point-adjusted F1, and affiliation precision and recall. Per-series plots will be available, although the recommendation will use the pooled ordinary F1 ranking. We will use one fixed seed for the initial random baseline and add further seeds if results appear unstable.

The final report will compare the selected detectors and discuss whether metric disagreement affects their ranking. We will record execution time on one team laptop. The project will be considered successful if the application runs reliably and provides interpretable comparisons; no detection result has yet been obtained.

### Timeline and deliverables

Weeks 1–2 will cover literature review, environment setup, and data import. Weeks 3–4 will implement initial scorers. Weeks 5–6 will add threshold search and metrics. Weeks 7–8 will build the dashboard and export functions. Weeks 9–10 will add optional detectors and run comparisons. Weeks 11–12 will complete testing, analysis, and documentation.

Deliverables will include the dashboard, source code, example data configuration, test cases, exported comparisons, and a project report explaining the recommended detector.

### References

Kim, S., Choi, K., Choi, H.-S., Lee, B., and Yoon, S. (2022). *Towards a Rigorous Evaluation of Time-series Anomaly Detection*. AAAI. arXiv:2109.05257.  [kim](https://arxiv.org/html/2109.05257v2)

Huet, A., Navarro, J. M., and Rossi, D. (2022). *Local Evaluation of Time Series Anomaly Detection Algorithms*. KDD. arXiv:2206.13167. Implementation: [https://github.com/ahstat/affiliation-metrics-py](https://github.com/ahstat/affiliation-metrics-py)  [huet](https://doi.org/10.1145/3534678.3539339)

Tatbul, N., Lee, T. J., Zdonik, S., Alam, M., and Gottschlich, J. (2018). *Precision and Recall for Time Series*. NeurIPS. arXiv:1803.03639.  [tatbul](https://arxiv.org/abs/1803.03639)

Numenta. *Numenta Anomaly Benchmark*. [https://github.com/numenta/NAB](https://github.com/numenta/NAB)  [nab](https://arxiv.org/abs/1510.03336)

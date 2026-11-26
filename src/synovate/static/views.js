export const labels = {queued: "Queued", running: "Running", waiting_retry: "Waiting to retry",
  needs_input: "Needs input", failed: "Blocked", cancelled: "Cancelled", completed: "Complete"};
export function element(tag, text = "", css = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (css) node.className = css;
  return node;
}
export function button(label, handler, css = "button", disabled = false) {
  const node = element("button", label, css);
  node.type = "button";
  node.disabled = disabled;
  node.addEventListener("click", () => handler(node));
  return node;
}
const human = (value) => value.replaceAll("_", " ");
function heading(kicker, title, subtitle) {
  const node = element("header", "", "intro");
  node.append(element("p", kicker, "eyebrow"), element("h1", title));
  if (subtitle) node.append(element("p", subtitle, "intro-copy"));
  return node;
}
function stat(title, value) {
  const node = element("div");
  node.append(element("dt", title), element("dd", String(value)));
  return node;
}
function panel(title, id) {
  const node = element("section", "", "panel flow");
  if (id) node.id = id;
  node.append(element("h2", title));
  return node;
}
export function renderProgress(root, data, action, onReport) {
  const currentDetails = root.querySelector("details")?.open || false;
  const focused = document.activeElement?.textContent;
  root.replaceChildren(heading(data.demo ? "Offline demonstration" : "Evaluation progress", data.filename,
    "The worker records each stage and continues independently of this page."));
  const grid = element("div", "", "grid");
  const flow = panel("Workflow");
  const side = panel("Research activity");
  const blocked = ["failed", "needs_input", "waiting_retry"].includes(data.status);
  flow.append(element("span", data.deferred ? "Deferred" : labels[data.status], blocked ? "tag warn" : "tag"));
  const timeline = element("ol", "", "timeline");
  for (const stage of data.stages) {
    const active = data.status === "running" && data.stage === stage.id;
    const row = element("li", "", active ? "current" : stage.completed ? "done" : "");
    const dot = element("span", "", "dot");
    dot.setAttribute("aria-hidden", "true");
    row.append(dot, element("span", stage.label), element("small", active ? "In progress" :
      stage.completed ? "Completed" : stage.started ? labels[data.status] : "Pending"));
    timeline.append(row);
  }
  flow.append(timeline);
  if (data.error) flow.append(element("p", data.error, "notice warn"));
  else if (data.status === "queued" && data.queue_blocked) {
    flow.append(element("p", "The current evaluation still holds the worker slot.", "notice"));
  }
  if (data.retry_at && data.status === "waiting_retry") {
    flow.append(element("small", "Retry after " + new Date(data.retry_at * 1000).toLocaleString()));
  }
  const controls = element("div", "", "actions");
  const options = [];
  if (blocked && !data.deferred) options.push(["Resume", "resume"], ["Defer", "defer"]);
  if (data.deferred) options.push(["Requeue", "requeue"]);
  if (!["cancelled", "completed"].includes(data.status)) options.push(["Cancel", "cancel"]);
  for (const [label, name] of options) controls.append(button(label, (node) => action(name, node),
    name === "cancel" ? "plain danger" : "button", !!data.pending_action));
  if (data.has_report) controls.append(button("View available findings", onReport));
  if (data.pending_action) controls.append(element("small", "Pending · " + data.pending_action));
  flow.append(controls);
  const stats = element("dl", "", "stats");
  stats.append(stat("Records found", data.sources_found), stat("Sources inspected", data.sources_inspected));
  const elapsed = Math.max(0, Math.floor((data.server_time - data.created) / 60));
  side.append(stats, element("p", elapsed ? elapsed + " min since submission" : "Less than a minute since submission", "muted"));
  if (data.reading_progress) side.append(element("p",
    "Paper " + (data.reading_progress.phase || "orientation") + ": " + data.reading_progress.pages_inspected + " of " + data.reading_progress.page_count +
    " pages inspected", "muted"));
  const detail = element("details");
  detail.open = currentDetails;
  detail.append(element("summary", "Usage details"),
    element("p", "Model attempts · " + data.usage.model_attempts),
    element("p", "Tokens used or reserved · " + data.usage.reserved_tokens.toLocaleString()),
    element("p", "Recorded or reserved cost · US$" + (data.usage.cost_microus / 1e6).toFixed(4)),
    element("small", "An in-flight request may finish before cancellation takes effect."));
  if (data.usage.unreported_cost_attempts) detail.append(element("small",
    data.usage.unreported_cost_attempts + " paid request(s) have unreported cost; the total is provisional."));
  side.append(detail);
  grid.append(flow, side);
  root.append(grid);
  if (focused) [...root.querySelectorAll("button,summary")].find((node) => node.textContent === focused)?.focus();
}
function external(url, text) {
  try {
    const address = new URL(url);
    if (address.protocol === "https:" && !address.username && !address.password) {
      const link = element("a", text);
      link.href = address.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      return link;
    }
  } catch { /* Missing or malformed link. */ }
  return element("span", text);
}
function list(items) {
  const node = element("ul");
  for (const item of items) node.append(element("li", item));
  return node;
}
function disclosure(title) {
  const node = element("details", "", "evidence");
  node.append(element("summary", title));
  return node;
}
const relationshipStatus = {
  overlap: ["Overlap", "caution"],
  partial_overlap: ["Partial overlap", "caution"],
  supported_difference: ["Supported difference", "positive"],
  documented_contrast: ["Documented contrast", "neutral"],
  unknown: ["Unresolved", "neutral"],
};
const rubricStatus = {
  sound: ["Sound", "positive"],
  revision: ["Needs revision", "caution"],
  substantial_defect: ["Major defect", "critical"],
  uncertain: ["Uncertain", "neutral"],
};
function resultBadge([label, tone]) {
  return element("span", label, "result-badge tone-" + tone);
}
function resultOverview(items, distribution = []) {
  const overview = element("div", "", "result-overview");
  const metrics = element("dl", "", "result-metrics");
  for (const [label, count, tone] of items) {
    const metric = stat(label, count);
    if (tone) metric.classList.add("tone-" + tone);
    metrics.append(metric);
  }
  overview.append(metrics);
  if (distribution.length) {
    const strip = element("div", "", "result-strip");
    strip.setAttribute("aria-hidden", "true");
    for (const tone of distribution) strip.append(element("span", "", "tone-" + tone));
    overview.append(strip);
  }
  return overview;
}
function resultDisclosure(title, subtitle, status) {
  const row = element("details", "", "result-item");
  const summary = element("summary", "", "result-item-head");
  const text = element("span", "", "result-item-label");
  text.append(element("span", title, "result-item-title"));
  if (subtitle) text.append(element("small", subtitle));
  summary.append(text);
  if (status) summary.append(resultBadge(status));
  const body = element("div", "", "result-item-body");
  row.append(summary, body);
  return {row, body};
}
function citationCount(ids) {
  const count = new Set(ids || []).size;
  return count + (count === 1 ? " citation" : " citations");
}
export function renderReport(root, report, data, onProgress, action, onError) {
  const works = new Map((report.works || []).map((item) => [item.id, item]));
  const claims = new Map((report.proposal_evidence || []).map((item) => [item.id, item]));
  const sources = new Map((report.evidence || []).map((item, i) => [item.id, {...item, number: i + 1}]));
  function attach(parent, ids) {
    for (const id of ids) {
      const source = sources.get(id);
      const claim = claims.get(id);
      if (source) {
        const work = works.get(source.work);
        const node = disclosure("[" + source.number + "] " + (work?.title || "Source") + " · " + source.locator);
        node.append(element("small", human(source.access) + (source.version ? " · " + source.version.slice(0, 12) : "")),
          element("blockquote", source.passage));
        if (source.url) node.append(external(source.url, "Open source ↗"));
        if (source.unknowns?.length) node.append(list(source.unknowns));
        parent.append(node);
      } else if (claim) {
        const node = disclosure("Synopsis · " + (claim.medium === "pdf" ? "page " : "line ") + claim.locator);
        node.append(element("p", claim.passage || claim.text));
        parent.append(node);
      }
    }
  }
  const priorOpen = [...root.querySelectorAll("details[open] > summary")].map((node) => node.textContent);
  root.replaceChildren(heading(report.demo ? "Offline demonstration" : "Evaluation report", report.title));
  const review = report.review;
  const verdicts = {acceptable: "Acceptable", needs_revision: "Needs revision", unacceptable: "Major redesign required"};
  const verdict = panel(verdicts[review?.verdict] || "Evaluation incomplete");
  verdict.classList.add("verdict");
  const blocker = report.incomplete_reason === "operational" && report.incomplete_detail;
  if (blocker) {
    verdict.append(element("p", `The workflow could not finish a required verification. ${blocker}`));
  }
  verdict.append(element("p", review?.reason || report.issue || "A supported verdict is unavailable."));
  const downloads = element("div", "", "actions");
  for (const [extension, name] of [["docx", "Word"], ["pdf", "PDF"]]) {
    if (data.formats.includes(extension)) {
      const link = element("a", "Download " + name, "button");
      link.href = "/api/evaluations/" + data.id + "/downloads/" + extension;
      link.download = "";
      link.addEventListener("click", async (event) => {
        event.preventDefault();
        if (link.getAttribute("aria-busy") === "true") return;
        const originalText = link.textContent;
        link.setAttribute("aria-busy", "true");
        link.textContent = "Preparing " + name + "…";
        try {
          const response = await fetch(link.href, {signal: AbortSignal.timeout(15000)});
          if (!response.ok) throw Error("The " + name + " report is unavailable. Refresh to check export status.");
          const url = URL.createObjectURL(await response.blob());
          const download = element("a");
          download.href = url;
          download.download = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1]
            || "evaluation." + extension;
          download.click();
          setTimeout(() => URL.revokeObjectURL(url), 5000);
        } catch (error) { onError(error.message); }
        finally {
          link.removeAttribute("aria-busy");
          link.textContent = originalText;
        }
      });
      downloads.append(link);
    } else downloads.append(button(name + " unavailable", () => {}, "button", true));
  }
  if (data.status !== "completed") downloads.append(button("Back to progress", onProgress, "plain"));
  if (data.status === "completed" && data.formats.length < 2) {
    downloads.append(button("Rebuild reports", (node) => action("rebuild_reports", node)));
  }
  verdict.append(downloads);
  root.append(verdict);
  const nav = element("nav", "", "report-nav");
  nav.setAttribute("aria-label", "Report sections");
  const stack = element("div", "", "blocks");
  const sections = {};
  for (const [id, text, title] of [
    ["proposal", "Proposal", "Proposal interpretation"],
    ["related", "Related work", "Related work and comparisons"],
    ["rubric", "Rubric", "Academic and feasibility findings"],
    ["improvements", "Academic improvements", "Academic improvement suggestions"],
    ["recommendations", "Novelty", "Novelty recommendations"],
    ["coverage", "Coverage", "Search coverage and limitations"],
  ]) {
    const link = element("a", text);
    link.href = "#" + id;
    nav.append(link);
    sections[id] = panel(title, id);
    stack.append(sections[id]);
  }
  root.append(nav, stack);
  const {proposal, related, rubric, improvements, recommendations, coverage} = sections;
  const guidance = report.guidance || {};
  for (const action of guidance.academic_actions || []) {
    const {row, body} = resultDisclosure(action.change,
      report.rubric?.criteria?.[action.criterion], rubricStatus[action.level]);
    body.append(element("p", action.reason));
    attach(body, action.evidence);
    improvements.append(row);
  }
  if (!guidance.academic_actions?.length) {
    improvements.append(element("p", review?.verdict === "acceptable"
      ? "No changes are required by the rubric."
      : "No confirmed repair is available.", "muted"));
  }
  if (report.proposal) {
    proposal.append(element("p", report.proposal.summary));
    const original = element("a", "Download synopsis for locator review");
    original.href = "/api/evaluations/" + data.id + "/synopsis";
    original.download = "";
    proposal.append(original);
    for (const claim of claims.values()) {
      if (claim.kind === "source text") continue;
      proposal.append(element("p", claim.text + " · " + (claim.medium === "pdf" ? "page " : "line ") + claim.locator));
      if (claim.details) {
        const details = [...claim.details.labels, ...claim.details.edges, ...claim.details.uncertainty];
        if (details.length) proposal.append(list(details));
      }
    }
    for (const [key, title] of [["contradictions", "Prose and diagram discrepancies"], ["unknowns", "Missing information"]]) {
      if (report.proposal[key].length) proposal.append(element("h3", title), list(report.proposal[key]));
    }
  } else proposal.append(element("p", "Interpretation is unavailable.", "muted"));
  const comparisons = report.comparisons || [];
  const comparisonsResolved = comparisons.filter((item) => item.relationship && item.relationship !== "unknown").length;
  related.classList.add("result-section");
  related.append(resultOverview([
    ["Related works", works.size], ["Claim comparisons", comparisons.length], ["Resolved comparisons", comparisonsResolved],
  ]));
  const researchGrid = element("div", "", "research-grid");
  const comparisonList = element("div", "", "result-list");
  const unresolvedList = disclosure("Unresolved comparisons (" +
    (comparisons.length - comparisonsResolved) + ")");
  const workList = element("div", "", "result-list");
  comparisonList.append(element("h3", "Claim comparisons"));
  workList.append(element("h3", "Source library"));
  researchGrid.append(comparisonList, workList);
  related.append(researchGrid);
  for (const item of comparisons) {
    const work = works.get(item.work);
    const claim = claims.get(item.claim);
    const {row, body} = resultDisclosure(work?.title || "Related source", citationCount(item.evidence),
      relationshipStatus[item.relationship] || relationshipStatus.unknown);
    if (claim) {
      const context = element("div", "", "result-context");
      context.append(element("strong", "Synopsis claim"), element("p", claim.text));
      body.append(context);
    }
    body.append(element("p", item.reason));
    if (item.uncertainty?.length) body.append(list(item.uncertainty));
    attach(body, item.evidence || []);
    (item.relationship === "unknown" ? unresolvedList : comparisonList).append(row);
  }
  if (!comparisonsResolved) comparisonList.append(element("p",
    "No claim relationship was verified within the available evidence.", "muted"));
  if (comparisons.length > comparisonsResolved) comparisonList.append(unresolvedList);
  if (guidance.cited_repositories?.length) {
    comparisonList.append(element("h3", "Repositories cited by the synopsis"));
    for (const item of guidance.cited_repositories) {
      const work = works.get(item.work);
      if (!work) continue;
      const {row, body} = resultDisclosure(work.title, "Synopsis citation and repository documentation");
      if (work.url) body.append(external(work.url, "Open repository ↗"));
      attach(body, item.evidence);
      comparisonList.append(row);
    }
  }
  if (!works.size) workList.append(element("p", "No related works were recorded.", "muted"));
  for (const work of works.values()) {
    const ids = [...sources.values()].filter((entry) => entry.work === work.id).map((entry) => entry.id);
    const meta = [work.kind === "repo" ? "Repository" : "Paper", work.year,
      ids.length + (ids.length === 1 ? " evidence record" : " evidence records")];
    const {row, body: node} = resultDisclosure(work.title, meta.filter(Boolean).join(" · "));
    if (work.coverage || work.acquisition_error) {
      node.append(element("small", [work.coverage, work.acquisition_error].filter(Boolean).join(" · ")));
    }
    if (work.url) node.append(external(work.url, "Open related work ↗"));
    if (work.reading) {
      node.append(element("p", work.reading.unread_reason));
      const pages = work.reading.pages || [];
      if (pages.length) node.append(element("small", pages.map((page) => "Page " + page.page + " · " + human(page.status)).join(" | ")));
      const supplement = work.reading.supplement;
      if (supplement) {
        const inspected = (supplement.pages || []).filter((page) => page.status === "oriented").length;
        node.append(external(supplement.url, "Open supplementary PDF ↗"),
          element("small", inspected + " supplementary page(s) inspected"),
          element("small", supplement.unread_reason));
      }
      if (work.reading.supplement_error) node.append(element("small", work.reading.supplement_error));
    }
    attach(node, ids);
    workList.append(row);
  }
  const judgments = review?.judgments || [];
  rubric.classList.add("result-section");
  if (judgments.length) {
    const states = judgments.map((item) => rubricStatus[item.assessment] || rubricStatus.uncertain);
    rubric.append(resultOverview(Object.values(rubricStatus).map(([label, tone]) =>
      [label, states.filter(([value]) => value === label).length, tone]), states.map(([, tone]) => tone)));
  }
  const criteria = element("div", "", "result-list");
  for (const item of judgments) {
    const details = [item, ...(item.additional_defects || [])];
    const {row, body} = resultDisclosure(report.rubric?.criteria?.[item.criterion] || human(item.criterion),
      citationCount(details.flatMap((detail) => detail.evidence || [])), rubricStatus[item.assessment] || rubricStatus.uncertain);
    for (const detail of details) {
      const finding = element("div", "", "result-detail");
      finding.append(element("p", detail.reason));
      if (detail.repair_argument?.repair) {
        const repair = element("div", "", "result-context");
        repair.append(element("strong", "Proposed repair"), element("p", detail.repair_argument.repair));
        if (detail.repair_argument.core_effect) repair.append(element("p", detail.repair_argument.core_effect));
        finding.append(repair);
      }
      attach(finding, detail.evidence || []);
      body.append(finding);
    }
    if (item.assumptions?.length) body.append(list(item.assumptions));
    criteria.append(row);
  }
  if (judgments.length) rubric.append(criteria);
  else rubric.append(element("p", "Rubric findings are unavailable.", "muted"));
  if (review) {
    const assertions = new Map((report.assertions || []).map((item) => [item.id, item]));
    const perspectives = element("div", "", "result-perspectives");
    for (const [key, title] of [["originality", "Scientific originality"], ["engineering", "Engineering differentiation"], ["education", "Educational merit"]]) {
      if (!review[key]) continue;
      const assertion = assertions.get(report.id + ":" + key);
      const status = assertion?.verification === "supported" ? ["Supported", "positive"]
        : assertion?.qualified ? ["Qualified", "caution"]
          : assertion ? ["Unresolved", "neutral"] : undefined;
      const {row, body} = resultDisclosure(title, "", status);
      body.append(element("p", review[key]));
      if (assertion?.qualified || assertion?.verification === "supported") attach(body, assertion.evidence || []);
      perspectives.append(row);
    }
    if (perspectives.childElementCount) rubric.append(perspectives);
  }
  if (report.gaps?.length) recommendations.append(element("h3", "Gaps to address"), list(report.gaps));
  for (const idea of [...(guidance.ideas || []), ...(guidance.investigation ? [guidance.investigation] : [])]) {
    const {row, body} = resultDisclosure(idea.change, "", ["Originality unverified", "neutral"]);
    body.append(element("p", idea.mechanism), element("strong", "How to test it"), element("p", idea.experiment));
    attach(body, idea.evidence);
    recommendations.append(row);
  }
  const screened = guidance.screened_recommendations || report.recommendations || [];
  for (const item of screened) {
    const node = disclosure(item.change);
    node.append(element("small", human(item.priority) + " · " +
      (item.status === "unresolved" ? "Originality unverified" : human(item.status))));
    for (const [key, title] of [["mechanism", "Mechanism"], ["motivation", "Motivation"],
      ["distinction", "Prior art"], ["experiment", "Experiment"]]) {
      if (item[key]) node.append(element("h3", title), element("p", item[key]));
    }
    const meta = element("dl", "", "rec-meta");
    for (const [key, title] of [["baseline", "Baseline"], ["data", "Data plan"], ["metrics", "Metrics"],
      ["resources", "Resources"], ["success", "Success criterion"], ["failure", "Failure condition"]]) {
      if (item[key]) {
        const cell = element("div");
        cell.append(element("dt", title), element("dd", item[key]));
        meta.append(cell);
      }
    }
    if (meta.childElementCount) node.append(meta);
    for (const id of item.related) {
      const work = works.get(id);
      if (work) node.append(external(work.url, work.title));
    }
    const queries = report.searches.filter((entry) => item.searches.includes(entry.id));
    if (queries.length) node.append(element("h3", "Counter-searches"),
      list(queries.map((entry) => entry.source + " · " + entry.terms + " · " + entry.status)));
    attach(node, item.evidence);
    recommendations.append(node);
  }
  if (!screened.length && !guidance.ideas?.length && !guidance.investigation) {
    recommendations.append(element("p", review?.verdict === "acceptable"
      ? "No novelty change is required for this verdict."
      : "The evidence review did not identify a grounded novelty direction.", "muted"));
  }
  const limitations = [...(report.limitations || []), ...(review?.unresolved || [])];
  if (limitations.length) coverage.append(list(limitations));
  const log = disclosure("Search log");
  const queries = (report.searches || []).map((entry) => entry.source + " · " + entry.terms + " · " +
    (entry.status === "success" ? entry.count + " results" : entry.error) + (entry.truncated ? " · capped" : ""));
  log.append(queries.length ? list(queries) : element("p", "No source searches were recorded."));
  coverage.append(log);
  for (const summary of root.querySelectorAll("details > summary")) {
    if (priorOpen.includes(summary.textContent)) summary.parentElement.open = true;
  }
}


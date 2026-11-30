export const labels = {queued: "Queued", running: "Running", waiting_retry: "Waiting to retry",
  needs_input: "Needs input", failed: "Blocked", cancelled: "Cancelled", completed: "Complete"};

export function statusTone(status) {
  if (status === "completed") return "positive";
  if (["failed", "needs_input", "waiting_retry"].includes(status)) return "caution";
  if (status === "running") return "accent";
  return "neutral";
}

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

function svgIcon(paths, size = 15) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.9");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  for (const d of paths) {
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}

const human = (value) => String(value || "").replaceAll("_", " ");

function heading(kicker, title, subtitle) {
  const node = element("header", "", "intro report-hero");
  const titleEl = element("h1", title);
  node.append(element("p", kicker, "eyebrow"), titleEl);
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

export function renderLoading(root) {
  const shell = element("div", "", "skeleton-wrap");
  shell.setAttribute("aria-busy", "true");
  shell.setAttribute("aria-label", "Loading evaluation");
  const header = element("div", "", "skeleton-hero");
  header.append(element("span", "", "skeleton-line short"), element("span", "", "skeleton-line title"));
  const grid = element("div", "", "grid");
  const left = element("div", "", "panel flow");
  left.append(element("span", "", "skeleton-line medium"), element("span", "", "skeleton-block"), element("span", "", "skeleton-block"));
  const right = element("div", "", "panel flow");
  right.append(element("span", "", "skeleton-line medium"), element("span", "", "skeleton-block"));
  grid.append(left, right);
  shell.append(header, grid);
  root.replaceChildren(shell);
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  if (total < 60) return total + "s";
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return secs ? mins + "m " + secs + "s" : mins + "m";
}

function docLabel(url) {
  try {
    const u = new URL(url);
    const tail = decodeURIComponent(u.pathname.split("/").filter(Boolean).pop() || "");
    return tail && tail.length <= 36 ? u.hostname + " · " + tail : u.hostname;
  } catch {
    return "";
  }
}

export function renderProgress(root, data, action, onReport) {
  const openSummaries = new Set([...root.querySelectorAll("details[open] > summary")].map((n) => n.textContent));
  const focused = document.activeElement?.textContent;
  root.replaceChildren(heading(data.demo ? "Offline demonstration" : "Evaluation progress", data.filename,
    "The worker records each stage and continues independently of this page."));
  const grid = element("div", "", "grid");
  const flow = panel("Workflow");
  const side = panel("Research activity");
  const blocked = ["failed", "needs_input", "waiting_retry"].includes(data.status);
  const currentPass = data.current_pass || 1;
  const isLooping = currentPass > 1 || data.stages.some((s) => s.revisiting || s.queued_repass);
  const loopIndex = {discover: "loop-start", acquire: "loop-mid", compare: "loop-end"};

  const headRow = element("div", "", "row progress-head");
  const headLeft = element("div", "", "progress-badges");
  headLeft.append(element("span", data.deferred ? "Deferred" : (labels[data.status] || data.status),
    "result-badge tone-" + (data.deferred ? "caution" : statusTone(data.status))));
  if (isLooping) {
    const passBadge = element("span", "", "result-badge tone-accent pass-badge");
    passBadge.append(svgIcon(["M3 12a9 9 0 1 0 3-6.7L3 8", "M3 3v5h5"], 12), element("span", "Pass " + currentPass + " · Refinement"));
    headLeft.append(passBadge);
  }
  const effectiveDoneCount = data.stages.filter((s) => s.completed && !s.queued_repass && !(data.status === "running" && data.stage === s.id)).length;
  headRow.append(headLeft, element("small", effectiveDoneCount + " of " + data.stages.length + " stages", "tabular"));
  flow.replaceChildren(flow.firstChild, headRow);

  const rail = element("div", "", "stage-rail");
  rail.setAttribute("aria-hidden", "true");
  for (const stage of data.stages) {
    const active = data.status === "running" && data.stage === stage.id;
    const cls = active
      ? (stage.revisiting ? "rail-seg is-revisiting" : "rail-seg is-active")
      : stage.queued_repass
        ? "rail-seg is-queued-repass"
        : stage.completed
          ? "rail-seg is-done"
          : "rail-seg";
    rail.append(element("span", "", cls));
  }
  flow.append(rail);

  if (data.refinement) {
    const refBox = element("div", "", "loop-banner");
    const refHead = element("div", "", "loop-banner-head");
    refHead.append(
      svgIcon(["M3 12a9 9 0 1 0 3-6.7L3 8", "M3 3v5h5"], 15),
      element("strong", "Follow-up pass " + data.refinement.pass + " triggered after comparison"),
    );
    refBox.append(refHead);
    const activeInLoop = ["discover", "acquire", "compare"].includes(data.stage) && data.status !== "completed";
    refBox.append(element("p", activeInLoop
      ? `Returning through discovery, evidence inspection, and comparison with ${data.refinement.query_count} targeted queries.`
      : `Completed follow-up refinement across ${data.refinement.query_count} targeted queries.`));
    if (data.refinement.queries?.length) {
      const chips = element("div", "", "query-chips");
      for (const q of data.refinement.queries) {
        chips.append(element("span", (q.source ? q.source + ": " : "") + snippet(q.terms, 44), "query-chip"));
      }
      refBox.append(chips);
    }
    flow.append(refBox);
  }

  const timeline = element("ol", "", "timeline" + (isLooping ? " is-looping" : ""));
  for (const stage of data.stages) {
    const active = data.status === "running" && data.stage === stage.id;
    const queuedRepass = !!stage.queued_repass && !active;
    const isDone = !!stage.completed && !queuedRepass && !active;
    const revisitingActive = active && !!stage.revisiting;
    const classes = [];
    if (active) classes.push("current");
    if (revisitingActive) classes.push("revisiting");
    if (queuedRepass) classes.push("queued-repass");
    if (isDone) classes.push("done");
    if (isLooping && loopIndex[stage.id]) classes.push(loopIndex[stage.id]);

    const row = element("li", "", classes.join(" "));
    const dot = element("span", "", "dot");
    dot.setAttribute("aria-hidden", "true");
    if (isDone) dot.append(svgIcon(["m5 12 4.5 4.5L19 7"], 12));
    else if (revisitingActive || queuedRepass) dot.append(svgIcon(["M3 12a9 9 0 1 0 3-6.7L3 8", "M3 3v5h5"], 11));

    const labelWrap = element("div", "", "stage-label-wrap");
    labelWrap.append(element("span", stage.label, "stage-name"));
    if (revisitingActive) {
      labelWrap.append(element("span", "Pass " + stage.pass, "stage-tag tag-loop"));
    } else if (queuedRepass) {
      labelWrap.append(element("span", "Pass " + (stage.completed_pass || 1) + " done", "stage-tag tag-muted"));
    } else if (isDone && (stage.visits || 1) > 1) {
      labelWrap.append(element("span", stage.visits + " passes", "stage-tag tag-muted"));
    }

    let stateText = "Pending";
    let stateClass = "stage-state";
    if (revisitingActive) {
      stateText = "Revisiting · Pass " + stage.pass;
      stateClass = "stage-state state-loop";
    } else if (active) {
      const activeSec = stage.last_started ? formatDuration(Math.max(0, data.server_time - stage.last_started)) : "";
      stateText = activeSec ? "In progress · " + activeSec : "In progress";
      stateClass = "stage-state state-active tabular";
    } else if (queuedRepass) {
      stateText = "Queued · Pass " + currentPass;
      stateClass = "stage-state state-repass";
    } else if (isDone) {
      const startTs = stage.last_started || stage.started;
      const endTs = stage.last_completed || stage.completed;
      const dur = startTs && endTs ? formatDuration(endTs - startTs) : "";
      stateText = dur ? "Completed · " + dur : "Completed";
      stateClass = "stage-state state-done tabular";
    } else if (stage.started) {
      stateText = labels[data.status] || data.status;
      stateClass = "stage-state state-warn";
    }

    row.append(dot, labelWrap, element("small", stateText, stateClass));
    timeline.append(row);
  }
  flow.append(timeline);

  if (data.stage_history?.length > 1) {
    const trail = element("details", "", "evidence");
    const summaryLabel = "Execution trail (" + data.stage_history.length + " steps)";
    trail.open = openSummaries.has(summaryLabel);
    trail.append(element("summary", summaryLabel));
    const chips = element("ol", "", "trail-list");
    for (const entry of data.stage_history) {
      const item = element("li", "", entry.completed ? "trail-done" : "trail-live");
      const dur = entry.completed
        ? formatDuration(entry.completed - entry.started)
        : "in progress";
      const passSuffix = entry.pass > 1 ? ` · Pass ${entry.pass}` : "";
      item.append(
        element("span", entry.label + passSuffix, "trail-name"),
        element("small", dur, "tabular muted"),
      );
      chips.append(item);
    }
    trail.append(chips);
    flow.append(trail);
  }

  if (data.error) flow.append(element("p", data.error, "notice warn"));
  else if (data.status === "queued" && data.queue_blocked) {
    flow.append(element("p", "Another evaluation currently holds the active worker slot.", "notice"));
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
    name === "cancel" ? "plain danger" : name === "resume" ? "button primary" : "button", !!data.pending_action));
  if (data.has_report) controls.append(button("View available findings", onReport));
  if (data.pending_action) controls.append(element("small", "Pending · " + data.pending_action));
  flow.append(controls);

  const stats = element("dl", "", "stats");
  stats.append(stat("Records found", data.sources_found), stat("Sources inspected", data.sources_inspected));
  const elapsed = Math.max(0, Math.floor((data.server_time - data.created) / 60));
  const metaGrid = element("dl", "", "telemetry-strip");
  metaGrid.append(
    stat("Current pass", isLooping ? currentPass + " (Loop)" : String(currentPass)),
    stat("Active work", formatDuration(data.active_seconds || 0)),
    stat("Since submit", elapsed ? elapsed + " min" : "< 1 min"),
  );
  side.append(stats, metaGrid);

  if (data.funnel && (data.funnel.found || data.funnel.retained || Object.keys(data.funnel.platforms || {}).length)) {
    const f = data.funnel;
    const funnelBox = element("details", "", "evidence");
    const fTitle = "Source funnel" + (f.shortlisted ? ` · ${f.deeply_read}/${f.shortlisted} deeply read` : "");
    funnelBox.open = openSummaries.has(fTitle) || data.status === "running";
    const screenedText = f.papers_screened == null
      ? "Unavailable"
      : `${f.papers_screened}${f.screening_basis === "deterministic_fallback" ? " (fallback)" : ""}`;
    const comparedText = f.comparisons_status === "pending"
      ? (f.papers_pending ? `Pending (${f.papers_pending} draft)` : "Pending")
      : String(f.papers_compared ?? 0);
    const fGrid = element("dl", "", "usage-grid");
    fGrid.append(
      stat("Unique found", f.found ?? data.sources_found),
      stat("Retained pool", f.retained ?? 0),
      stat("Papers screened", screenedText),
      stat("Papers oriented", `${f.papers_oriented ?? 0} (${f.papers_complete ?? 0} full, ${f.papers_partial ?? 0} partial)`),
      stat("Repos inspected", f.repos_inspected ?? 0),
      stat("Verified compared", comparedText),
      stat("PDF pages read", f.pages_oriented ?? 0),
    );
    funnelBox.append(element("summary", fTitle), fGrid);
    const platEntries = Object.entries(f.platforms || {});
    if (platEntries.length) {
      const chips = element("div", "", "query-chips");
      for (const [src, info] of platEntries) {
        const suffix = info.failed ? ` (${info.failed} failed)` : "";
        chips.append(element("span", `${src}: ${info.hits} hits / ${info.queries}q${suffix}`, "query-chip"));
      }
      funnelBox.append(chips);
    }
    side.append(funnelBox);
  }

  if (data.reading_progress) {
    const pct = data.reading_progress.page_count
      ? Math.min(100, Math.round((data.reading_progress.pages_inspected / data.reading_progress.page_count) * 100))
      : 0;
    const meterWrap = element("div", "", "progress-meter");
    const meterHead = element("div", "", "row");
    const doc = docLabel(data.reading_progress.document);
    meterHead.append(
      element("span", "Paper " + (data.reading_progress.phase || "orientation") + (doc ? " · " + doc : ""), "meter-title"),
      element("small", pct + "%", "tabular"),
    );
    const bar = element("div", "", "meter-track");
    const fill = element("div", "", "meter-fill");
    fill.style.width = pct + "%";
    bar.append(fill);
    meterWrap.append(meterHead, bar, element("small",
      data.reading_progress.pages_inspected + " of " + data.reading_progress.page_count + " pages inspected", "tabular muted"));
    side.append(meterWrap);
  }

  const detail = element("details", "", "evidence");
  detail.open = openSummaries.has("Usage details");
  const usageGrid = element("dl", "", "usage-grid");
  usageGrid.append(
    stat("Model attempts", data.usage.model_attempts),
    stat("Tokens used / reserved", data.usage.reserved_tokens.toLocaleString()),
    stat("Recorded / reserved cost", "US$" + (data.usage.cost_microus / 1e6).toFixed(4)),
  );
  detail.append(element("summary", "Usage details"), usageGrid,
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
      const link = element("a", "", "ext-link");
      link.href = address.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.append(element("span", text), svgIcon(["M7 17 17 7", "M8 7h9v9"], 13));
      return link;
    }
  } catch { /* Missing or malformed link. */ }
  return element("span", text);
}

function list(items) {
  const node = element("ul", "", "clean-list");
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

const verdictMeta = {
  acceptable: {title: "Acceptable", badge: "Approved", tone: "positive"},
  needs_revision: {title: "Needs revision", badge: "Action required", tone: "caution"},
  unacceptable: {title: "Major redesign required", badge: "Core defect", tone: "critical"},
  incomplete: {title: "Evaluation incomplete", badge: "Incomplete", tone: "neutral"},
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

function resultDisclosure(title, subtitle, status, preview = "", open = false) {
  const row = element("details", "", "result-item");
  if (open) row.open = true;
  const summary = element("summary", "", "result-item-head");
  const text = element("span", "", "result-item-label");
  text.append(element("span", title, "result-item-title"));
  if (subtitle) text.append(element("small", subtitle));
  if (preview) text.append(element("span", preview, "result-item-preview"));
  summary.append(text);
  if (status) summary.append(resultBadge(status));
  const body = element("div", "", "result-item-body");
  row.append(summary, body);
  return {row, body};
}

function improvementItem(item, rubric, attachEvidence, open = false) {
  const row = element("details", "", "improvement-item");
  row.open = open;
  const summary = element("summary", "", "improvement-head");
  const meta = element("span", "", "improvement-meta");
  meta.append(
    element("span", rubric?.criteria?.[item.criterion] || human(item.criterion), "improvement-criterion"),
    resultBadge(rubricStatus[item.level] || rubricStatus.uncertain),
  );
  const copy = element("span", "", "improvement-copy");
  copy.append(
    element("span", item.change || "Suggested improvement", "improvement-title"),
    element("span", snippet(item.reason), "improvement-preview"),
  );
  summary.append(meta, copy);
  const body = element("div", "", "improvement-body");
  const rationale = element("div", "", "improvement-rationale");
  rationale.append(element("strong", "Why this matters"), element("p", item.reason));
  body.append(rationale);
  attachEvidence(body, item.evidence);
  row.append(summary, body);
  return row;
}

function citationCount(ids) {
  const count = new Set(ids || []).size;
  return count + (count === 1 ? " citation" : " citations");
}

function snippet(text, max = 145) {
  const clean = String(text || "").replace(/\s+/g, " ").trim();
  return clean.length > max ? clean.slice(0, max - 1).trimEnd() + "…" : clean;
}

export function renderReport(root, report, data, onProgress, action, onError) {
  const hadContent = root.childElementCount > 0;
  const works = new Map((report.works || []).map((item) => [item.id, item]));
  const claims = new Map((report.proposal_evidence || []).map((item) => [item.id, item]));
  const sources = new Map((report.evidence || []).map((item, i) => [item.id, {...item, number: i + 1}]));

  function attach(parent, ids) {
    const unique = [...new Set(ids || [])];
    if (!unique.length) return;
    const group = element("div", "", "citation-group");
    for (const id of unique) {
      const source = sources.get(id);
      const claim = claims.get(id);
      if (source) {
        const work = works.get(source.work);
        const node = disclosure("[" + source.number + "] " + (work?.title || "Source") + " · " + source.locator);
        node.append(element("small", human(source.access) + (source.version ? " · " + source.version.slice(0, 12) : "")),
          element("blockquote", source.passage));
        if (source.url) node.append(external(source.url, "Open source"));
        if (source.unknowns?.length) node.append(list(source.unknowns));
        group.append(node);
      } else if (claim) {
        const node = disclosure("Synopsis · " + (claim.medium === "pdf" ? "page " : "line ") + claim.locator);
        node.append(element("p", claim.passage || claim.text));
        group.append(node);
      }
    }
    if (group.childElementCount) parent.append(group);
  }

  const priorOpen = [...root.querySelectorAll("details[open] > summary")].map((node) => node.textContent);
  root.replaceChildren(heading(report.demo ? "Offline demonstration" : "Evaluation report", report.title));

  const review = report.review;
  const vKey = review?.verdict || "incomplete";
  const vInfo = verdictMeta[vKey] || verdictMeta.incomplete;
  const verdict = element("section", "", "panel flow verdict verdict-" + vInfo.tone);

  const outcome = element("div", "", "verdict-summary");
  const vTitleWrap = element("div", "", "verdict-title-wrap");
  vTitleWrap.append(resultBadge([vInfo.badge, vInfo.tone]), element("h2", vInfo.title));
  const titleRow = element("div", "", "verdict-title-row");
  const downloads = element("div", "", "actions");
  for (const [extension, name] of [["docx", "Word"], ["pdf", "PDF"]]) {
    if (data.formats.includes(extension)) {
      const link = element("a", "", "button");
      link.href = "/api/evaluations/" + data.id + "/downloads/" + extension;
      link.download = "";
      const label = element("span", name);
      link.append(svgIcon(["M12 4v12", "m7 11 5 5 5-5", "M4 20h16"], 15), label);
      link.setAttribute("aria-label", "Download " + name + " report");
      link.addEventListener("click", async (event) => {
        event.preventDefault();
        if (link.getAttribute("aria-busy") === "true") return;
        link.setAttribute("aria-busy", "true");
        label.textContent = "Preparing " + name + "…";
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
        } catch (error) {
          onError(error.message);
        } finally {
          link.removeAttribute("aria-busy");
          label.textContent = name;
        }
      });
      downloads.append(link);
    } else downloads.append(button(name + " unavailable", () => {}, "button", true));
  }
  if (data.status !== "completed") downloads.append(button("Back to progress", onProgress, "plain"));
  if (data.status === "completed" && data.formats.length < 2) {
    downloads.append(button("Rebuild reports", (node) => action("rebuild_reports", node)));
  }
  titleRow.append(vTitleWrap, downloads);

  const blocker = report.incomplete_reason === "operational" && report.incomplete_detail;
  const judgments = review?.judgments || [];
  const comparisons = report.comparisons || [];
  const comparisonsResolved = comparisons.filter((item) => item.relationship && item.relationship !== "unknown").length;

  const diagnosis = element("div", "", "verdict-diagnosis");
  if (blocker) diagnosis.append(element("p", `The workflow could not finish a required verification. ${blocker}`, "notice warn"));
  diagnosis.append(element("p", review?.reason || report.issue || "A supported verdict is unavailable.", "verdict-reason"));
  outcome.append(titleRow, diagnosis);
  verdict.append(outcome);

  // Keep rubric outcomes beside the verdict so the review can be scanned as one unit.
  if (judgments.length) {
    verdict.classList.add("verdict-with-rubric");
    const pulse = element("div", "", "verdict-pulse");
    const stripLabel = element("div", "", "pulse-label");
    stripLabel.append(element("h3", "Rubric snapshot"),
      element("small", data.sources_inspected + " inspected · " + comparisonsResolved + "/" + comparisons.length + " comparisons verified", "tabular"));
    pulse.append(stripLabel);
    const pills = element("div", "", "criterion-pills");
    for (const item of judgments) {
      const [statusLabel, tone] = rubricStatus[item.assessment] || rubricStatus.uncertain;
      const chip = element("a", "", "criterion-pill tone-" + tone);
      chip.href = "#rubric";
      chip.append(element("span", report.rubric?.criteria?.[item.criterion] || human(item.criterion), "criterion-pill-name"),
        resultBadge([statusLabel, tone]));
      pills.append(chip);
    }
    pulse.append(pills);
    verdict.append(pulse);
  }
  root.append(verdict);

  const nav = element("nav", "", "report-nav");
  nav.setAttribute("aria-label", "Report sections");
  const stack = element("div", "", "blocks");
  const workspace = element("div", "", "report-workspace");
  const leftCol = element("div", "", "report-col");
  const rightCol = element("div", "", "report-col");
  const sections = {};
  const guidance = report.guidance || {};
  const actionsCount = (guidance.academic_actions || []).length;
  const order = [
    ["improvements", actionsCount ? `Improvements (${actionsCount})` : "Improvements", "Academic improvement suggestions"],
    ["rubric", "Rubric findings", "Academic and feasibility findings"],
    ["recommendations", "Novelty", "Novelty recommendations"],
    ["proposal", "Proposal", "Proposal interpretation"],
    ["related", `Related work (${comparisonsResolved}/${comparisons.length})`, "Related work and comparisons"],
    ["coverage", "Scope & logs", "Search coverage and limitations"],
  ];
  for (const [id, text, title] of order) {
    const link = element("a", text);
    link.href = "#" + id;
    nav.append(link);
    sections[id] = panel(title, id);
    if (id === "improvements") sections[id].classList.add("improvements-panel");
    if (id === "related") sections[id].classList.add("panel-wide");
  }
  leftCol.append(sections.improvements, sections.recommendations, sections.proposal, sections.coverage);
  rightCol.append(sections.rubric);
  workspace.append(leftCol, rightCol);
  stack.append(workspace, sections.related);
  root.append(nav, stack);
  const {proposal, related, rubric, improvements, recommendations, coverage} = sections;

  // 1. Academic improvements
  if (actionsCount) {
    const summary = element("div", "", "improvement-summary");
    const level = guidance.academic_actions.some((item) => item.level === "substantial_defect")
      ? "critical" : "caution";
    summary.append(
      resultBadge([actionsCount + (actionsCount === 1 ? " suggested change" : " suggested changes"), level]),
      element("p", "Each suggestion is linked to a rubric criterion and its supporting evidence."),
    );
    improvements.append(summary);
  }
  for (const item of guidance.academic_actions || []) {
    improvements.append(improvementItem(item, report.rubric, attach, !hadContent));
  }
  if (!actionsCount) {
    improvements.append(element("p", review?.verdict === "acceptable"
      ? "No required revisions were raised against the rubric."
      : "No confirmed repair is available.", "muted"));
  }

  // 2. Rubric findings (now positioned immediately after Verdict & Improvements!)
  rubric.classList.add("result-section");
  if (judgments.length) {
    const states = judgments.map((item) => rubricStatus[item.assessment] || rubricStatus.uncertain);
    rubric.append(resultOverview(Object.values(rubricStatus).map(([label, tone]) =>
      [label, states.filter(([value]) => value === label).length, tone]), states.map(([, tone]) => tone)));
  }
  const criteria = element("div", "", "result-list");
  for (const item of judgments) {
    const details = [item, ...(item.additional_defects || [])];
    const shouldOpen = !hadContent && item.assessment !== "sound";
    const {row, body} = resultDisclosure(
      report.rubric?.criteria?.[item.criterion] || human(item.criterion),
      citationCount(details.flatMap((detail) => detail.evidence || [])),
      rubricStatus[item.assessment] || rubricStatus.uncertain,
      snippet(item.reason),
      shouldOpen,
    );
    for (const detail of details) {
      const finding = element("div", "", "result-detail");
      finding.append(element("p", detail.reason));
      if (detail.consequence) {
        const conseq = element("div", "", "result-context tone-caution-box");
        conseq.append(element("strong", "Impact"), element("p", detail.consequence));
        finding.append(conseq);
      }
      if (detail.repair_argument?.repair) {
        const repair = element("div", "", "result-context");
        repair.append(element("strong", "Proposed repair"), element("p", detail.repair_argument.repair));
        if (detail.repair_argument.core_effect) repair.append(element("p", detail.repair_argument.core_effect));
        finding.append(repair);
      }
      attach(finding, detail.evidence || []);
      body.append(finding);
    }
    if (item.assumptions?.length) {
      const wrap = element("div", "", "result-context");
      wrap.append(element("strong", "Assumptions / missing context"), list(item.assumptions));
      body.append(wrap);
    }
    criteria.append(row);
  }
  if (judgments.length) rubric.append(criteria);
  else rubric.append(element("p", "Rubric findings are unavailable.", "muted"));

  if (review) {
    const assertions = new Map((report.assertions || []).map((item) => [item.id, item]));
    const perspectives = element("div", "", "result-perspectives");
    for (const [key, title] of [
      ["originality", "Scientific originality"],
      ["engineering", "Engineering differentiation"],
      ["education", "Educational merit"],
    ]) {
      if (!review[key]) continue;
      const assertion = assertions.get(report.id + ":" + key);
      const status = assertion?.verification === "supported" ? ["Supported", "positive"]
        : assertion?.qualified ? ["Qualified", "caution"]
          : assertion ? ["Unresolved", "neutral"] : undefined;
      const {row, body} = resultDisclosure(title, "", status, snippet(review[key], 110));
      body.append(element("p", review[key]));
      if (assertion?.qualified || assertion?.verification === "supported") attach(body, assertion.evidence || []);
      perspectives.append(row);
    }
    if (perspectives.childElementCount) {
      const subHead = element("h3", "Contribution dimensions", "subhead");
      rubric.append(subHead, perspectives);
    }
  }

  // 3. Related work & comparisons
  related.classList.add("result-section");
  const relTones = comparisons.map((c) => (relationshipStatus[c.relationship] || relationshipStatus.unknown)[1]);
  related.append(resultOverview([
    ["Related works", works.size],
    ["Verified comparisons", comparisonsResolved, comparisonsResolved ? "positive" : "neutral"],
    ["Unresolved comparisons", comparisons.length - comparisonsResolved, "neutral"],
  ], relTones));

  const researchGrid = element("div", "", "research-grid");
  const comparisonList = element("div", "", "result-list");
  const unresolvedList = disclosure("Unresolved comparisons (" + (comparisons.length - comparisonsResolved) + ")");
  const workList = element("div", "", "result-list");
  comparisonList.append(element("h3", "Evidence-backed comparisons"));
  workList.append(element("h3", "Source library (" + works.size + ")"));
  researchGrid.append(comparisonList, workList);
  related.append(researchGrid);

  const resolvedGroups = new Map();
  for (const item of comparisons) {
    const work = works.get(item.work);
    const claim = claims.get(item.claim);
    if (item.relationship === "unknown") {
      const meta = [claim ? snippet(claim.text, 64) : null, citationCount(item.evidence)].filter(Boolean).join(" · ");
      const {row, body} = resultDisclosure(
        work?.title || "Related source",
        meta,
        relationshipStatus.unknown,
      );
      if (claim) {
        const context = element("div", "", "result-context");
        context.append(element("strong", "Synopsis claim"), element("p", claim.text));
        body.append(context);
      }
      body.append(element("p", item.reason));
      if (item.uncertainty?.length) body.append(list(item.uncertainty));
      attach(body, item.evidence || []);
      unresolvedList.append(row);
      continue;
    }
    const workKey = item.work || "__unknown__";
    if (!resolvedGroups.has(workKey)) resolvedGroups.set(workKey, {work, items: []});
    resolvedGroups.get(workKey).items.push({item, claim});
  }

  for (const {work, items} of resolvedGroups.values()) {
    const counts = {overlaps: 0, partial: 0, distinct: 0};
    for (const {item} of items) {
      if (item.relationship in counts) counts[item.relationship] += 1;
    }
    const leadStatus = counts.overlaps
      ? relationshipStatus.overlaps
      : counts.partial
        ? relationshipStatus.partial
        : relationshipStatus.distinct;
    const summaryParts = [
      items.length === 1 ? "1 claim compared" : items.length + " claims compared",
      counts.overlaps ? counts.overlaps + " overlap" : null,
      counts.partial ? counts.partial + " partial" : null,
      counts.distinct ? counts.distinct + " distinct" : null,
    ].filter(Boolean);
    const leadReason = items[0]?.item?.reason ? snippet(items[0].item.reason, 130) : "";
    const {row, body} = resultDisclosure(
      work?.title || "Related source",
      summaryParts.join(" · "),
      leadStatus,
      leadReason,
    );
    const groupBody = element("div", "", "comparison-group");
    for (const {item, claim} of items) {
      const entry = element("div", "", "comparison-entry");
      const entryHead = element("div", "", "comparison-entry-head");
      const relStatus = relationshipStatus[item.relationship] || relationshipStatus.unknown;
      entryHead.append(
        resultBadge(relStatus),
        element("span", citationCount(item.evidence) || "", "muted"),
      );
      entry.append(entryHead);
      if (claim) entry.append(element("p", claim.text, "comparison-claim"));
      entry.append(element("p", item.reason));
      if (item.shared_feature) {
        const sf = element("div", "", "result-context");
        sf.append(element("strong", "Shared feature · " + item.shared_feature.feature));
        if (item.shared_feature.synopsis_quote) sf.append(element("p", "Synopsis: “" + item.shared_feature.synopsis_quote + "”"));
        if (item.shared_feature.source_quote) sf.append(element("p", "Source: “" + item.shared_feature.source_quote + "”"));
        entry.append(sf);
      }
      if (item.documented_contrast) {
        const dc = element("div", "", "result-context");
        dc.append(element("strong", "Documented contrast · " + item.documented_contrast.feature));
        if (item.documented_contrast.synopsis_quote) dc.append(element("p", "Synopsis: “" + item.documented_contrast.synopsis_quote + "”"));
        if (item.documented_contrast.source_quote) dc.append(element("p", "Source: “" + item.documented_contrast.source_quote + "”"));
        entry.append(dc);
      }
      if (item.uncertainty?.length) entry.append(list(item.uncertainty));
      attach(entry, item.evidence || []);
      groupBody.append(entry);
    }
    body.append(groupBody);
    comparisonList.append(row);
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
      if (work.url) body.append(external(work.url, "Open repository"));
      attach(body, item.evidence);
      comparisonList.append(row);
    }
  }
  if (!works.size) workList.append(element("p", "No related works were recorded.", "muted"));
  const screeningByWork = new Map((report.screening || []).map((row) => [row.work, row]));
  if (report.funnel) {
    const f = report.funnel;
    const screenedText = f.papers_screened == null
      ? "Unavailable"
      : `${f.papers_screened}${f.screening_basis === "deterministic_fallback" ? " (fallback)" : ""}`;
    const comparedText = f.comparisons_status === "pending"
      ? (f.papers_pending ? `Pending (${f.papers_pending} draft)` : "Pending")
      : String(f.papers_compared ?? 0);
    const fStrip = element("dl", "", "telemetry-strip");
    fStrip.append(
      stat("Unique found", f.found ?? 0),
      stat("Retained", f.retained ?? 0),
      stat("Papers screened", screenedText),
      stat("Papers oriented", f.papers_oriented ?? f.deeply_read ?? 0),
      stat("Repos inspected", f.repos_inspected ?? 0),
      stat("Verified compared", comparedText),
      stat("Pages read", f.pages_oriented ?? 0),
    );
    workList.append(fStrip);
  }
  for (const work of works.values()) {
    const ids = [...sources.values()].filter((entry) => entry.work === work.id).map((entry) => entry.id);
    const pages = work.reading?.pages || [];
    const oriented = pages.filter((p) => p.status === "oriented").length;
    const covPill = pages.length ? [oriented + "/" + pages.length + " pp", oriented === pages.length ? "positive" : "caution"]
      : work.acquisition_error ? ["Unavailable", "neutral"]
        : ids.some((id) => sources.get(id)?.access === "readme") ? ["README", "positive"] : ["Abstract", "neutral"];
    const meta = [work.kind === "repo" ? "Repository" : "Paper", work.year,
      work.backfilled ? "Backfill" : "",
      ids.length + (ids.length === 1 ? " evidence" : " evidence")].filter(Boolean).join(" · ");
    const {row, body: node} = resultDisclosure(work.title, meta, covPill);
    const rationale = screeningByWork.get(work.id);
    if (rationale?.reason) {
      node.append(element("p", "Shortlist rationale: " + rationale.reason));
    }
    if (work.coverage || work.acquisition_error) {
      node.append(element("small", [work.coverage, work.acquisition_error].filter(Boolean).join(" · ")));
    }
    if (work.url) node.append(external(work.url, "Open related work"));
    if (work.reading) {
      if (work.reading.unread_reason) node.append(element("p", work.reading.unread_reason));
      if (pages.length) {
        const failed = pages.filter((p) => p.status !== "oriented").map((p) => "p." + p.page + " (" + human(p.status) + ")");
        node.append(element("small", oriented + " of " + pages.length + " pages oriented" +
          (failed.length ? " · Unread: " + failed.join(", ") : ""), "tabular"));
      }
      if (work.reading.alternative_failures?.length) {
        node.append(element("small", "Attempted PDF hosts: " + work.reading.alternative_failures
          .map((item) => docLabel(item.url) + " (" + item.reason + ")").join("; ")));
      }
      const supplement = work.reading.supplement;
      if (supplement) {
        const inspected = (supplement.pages || []).filter((page) => page.status === "oriented").length;
        node.append(external(supplement.url, "Open supplementary PDF"),
          element("small", inspected + " supplementary page(s) inspected", "tabular"));
        if (supplement.unread_reason) node.append(element("small", supplement.unread_reason));
      }
      if (work.reading.supplement_error) node.append(element("small", work.reading.supplement_error));
    }
    attach(node, ids);
    workList.append(row);
  }

  // 4. Novelty recommendations
  if (report.gaps?.length) recommendations.append(element("h3", "Gaps to address"), list(report.gaps));
  for (const idea of [...(guidance.ideas || []), ...(guidance.investigation ? [guidance.investigation] : [])]) {
    const {row, body} = resultDisclosure(idea.change, "", ["Originality unverified", "neutral"], snippet(idea.mechanism, 120));
    body.append(element("p", idea.mechanism), element("strong", "How to test it"), element("p", idea.experiment));
    attach(body, idea.evidence);
    recommendations.append(row);
  }
  const screened = guidance.screened_recommendations || report.recommendations || [];
  for (const item of screened) {
    const {row, body} = resultDisclosure(
      item.change,
      human(item.priority),
      [item.status === "unresolved" ? "Originality unverified" : human(item.status),
        item.status === "potentially_original" ? "positive" : item.status === "adaptation" ? "caution" : "neutral"],
      snippet(item.mechanism, 120),
    );
    for (const [key, title] of [["mechanism", "Mechanism"], ["motivation", "Motivation"],
      ["distinction", "Prior art"], ["experiment", "Experiment"]]) {
      if (item[key]) body.append(element("h3", title), element("p", item[key]));
    }
    const metadata = element("dl", "", "rec-meta");
    for (const [key, title] of [["baseline", "Baseline"], ["data", "Data plan"], ["metrics", "Metrics"],
      ["resources", "Resources"], ["success", "Success criterion"], ["failure", "Failure condition"]]) {
      if (!item[key]) continue;
      const cell = element("div");
      cell.append(element("dt", title), element("dd", item[key]));
      metadata.append(cell);
    }
    if (metadata.childElementCount) body.append(metadata);
    for (const id of item.related) {
      const work = works.get(id);
      if (work) body.append(external(work.url, work.title));
    }
    const queries = report.searches.filter((entry) => item.searches.includes(entry.id));
    if (queries.length) body.append(element("h3", "Counter-searches"),
      list(queries.map((entry) => entry.source + " · " + entry.terms + " · " + entry.status)));
    attach(body, item.evidence);
    recommendations.append(row);
  }
  if (!screened.length && !guidance.ideas?.length && !guidance.investigation) {
    recommendations.append(element("p", review?.verdict === "acceptable"
      ? "No novelty change is required for this verdict."
      : "The evidence review did not identify a grounded novelty direction.", "muted"));
  }

  // 5. Proposal interpretation (summary + diagrams + collapsible claim inventory)
  if (report.proposal) {
    const sumHead = element("div", "", "row");
    const original = element("a", "", "button");
    original.href = "/api/evaluations/" + data.id + "/synopsis";
    original.download = "";
    original.append(svgIcon(["M12 4v12", "m7 11 5 5 5-5", "M4 20h16"], 15), element("span", "Download synopsis"));
    sumHead.append(element("p", report.proposal.summary, "proposal-summary"), original);
    proposal.append(sumHead);

    const visualClaims = [];
    const proseClaims = [];
    for (const claim of claims.values()) {
      if (claim.kind === "source text") continue;
      if (claim.details) visualClaims.push(claim);
      else proseClaims.push(claim);
    }
    for (const visual of visualClaims) {
      const {row, body} = resultDisclosure(snippet(visual.text, 105), "Diagram · page " + visual.locator, ["Visual", "neutral"]);
      body.append(element("p", visual.text));
      const details = [...visual.details.labels, ...visual.details.edges, ...visual.details.uncertainty];
      if (details.length) body.append(list(details));
      proposal.append(row);
    }
    if (proseClaims.length) {
      const claimsBox = disclosure("Extracted synopsis claims & locators (" + proseClaims.length + ")");
      const claimUl = element("ul", "", "clean-list");
      for (const claim of proseClaims) {
        const unit = claim.medium === "pdf" ? "p." : "L";
        claimUl.append(element("li", `[${unit}${claim.locator}] ${claim.text}`));
      }
      claimsBox.append(claimUl);
      proposal.append(claimsBox);
    }
    for (const [key, title] of [["contradictions", "Prose and diagram discrepancies"], ["unknowns", "Missing information"]]) {
      if (report.proposal[key].length) {
        const box = element("div", "", "result-context");
        box.append(element("strong", title), list(report.proposal[key]));
        proposal.append(box);
      }
    }
  } else proposal.append(element("p", "Interpretation is unavailable.", "muted"));

  // 6. Search coverage & limitations
  const limitations = [...(report.limitations || []), ...(review?.unresolved || [])];
  if (limitations.length) coverage.append(list(limitations));
  const log = disclosure("Search log (" + (report.searches || []).length + " queries)");
  const queries = (report.searches || []).map((entry) =>
    entry.source + " · " + entry.terms + " · " +
    (entry.status === "success" ? entry.count + " results" : entry.error) +
    (entry.truncated ? " · capped" : ""));
  log.append(queries.length ? list(queries) : element("p", "No source searches were recorded."));
  coverage.append(log);

  if (hadContent) {
    for (const summary of root.querySelectorAll("details > summary")) {
      const label = summary.querySelector(".result-item-title")?.textContent || summary.textContent;
      if (priorOpen.includes(summary.textContent) || priorOpen.includes(label)) summary.parentElement.open = true;
    }
  }
}

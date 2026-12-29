/* global cytoscape, $, api, action, node, queryString, currency, dateTime, showTransaction */
"use strict";
(() => {
  const form = $("net-filters"), detail = $("net-detail"), search = $("net-search");
  const canvas = $("net-canvas"), summary = $("net-summary");
  const get = id => $("net-" + id);
  let cy, data, query, revision = 0, selection = 0;
  let order = "count", direction = -1, fitScale = 1;
  const tip = get("tip");
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS(svg.namespaceURI, "use");
    svg.setAttribute("class", "net-icon");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#ni-" + name);
    svg.append(use);
    return svg;
  }

  function accountIcon(n) {
    const symbol = $("ni-" + (n.status === "FROZEN" ? "lock" : "user"));
    const image = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="' +
      color(n.risk) + '" stroke-linecap="round" stroke-width="2">' + symbol.innerHTML + '</svg>';
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(image);
  }

  const label = id => "ACC-" + id;
  const color = score => score == null ? "#a1aec0" :
    score > 80 ? "#ff9a9e" : score >= 50 ? "#f1ca7f" : "#80e4b6";
  const score = risk => risk == null ? "Unscored" : "Risk " + risk;
  const count = (n, name) => n + " " + name + (n === 1 ? "" : "s");
  const help = text => node("small", text);
  const pair = edge => label(edge.source) + " → " + label(edge.target);
  const formatEdge = edge => edge.status === "COMMITTED"
    ? currency(edge.total) + " · " + edge.count + " completed"
    : edge.count + " declined · no funds moved";

  function scale() {
    if (cy) get("scale").textContent = Math.round(cy.zoom()/fitScale*100) + "%";
  }

  function fit() {
    if (!cy?.nodes().length) return;
    const space = canvas.clientWidth < 440 ? 25 : 39;
    cy.resize();
    cy.fit(undefined, space);
    if (cy.zoom() > 1.45) cy.zoom(1.45).center();
    fitScale = cy.zoom();
    scale();
  }

  function tooltip(event) {
    const item = event.target;
    let title, info;
    if (item.isNode()) {
      const n = data.nodes.find(n => n.id === item.id());
      title = label(n.id) + " · " + n.status.toLowerCase();
      info = score(n.risk) + " · " + count(n.count, "attempt");
    } else {
      const edge = data.edges.find(e => e.id === item.id());
      title = pair(edge);
      info = formatEdge(edge);
    }
    tip.replaceChildren(node("strong", title), help(info));
    tip.hidden = false;
    const {x,y} = event.renderedPosition;
    tip.style.left = Math.max(6, Math.min(x + 16, canvas.clientWidth - tip.offsetWidth - 6)) + "px";
    tip.style.top = (y > tip.offsetHeight + 22 ? y - tip.offsetHeight - 18 : y + 18) + "px";
  }

  function draw() {
    const elements = data.nodes.map((n, i) => {
      const angle = i * Math.PI * 2 / data.nodes.length;
      return {
        position: {x: 310 * Math.cos(angle), y: 245 * Math.sin(angle)},
        data: {id:n.id, title:label(n.id), glyph:accountIcon(n),
               tint:color(n.risk), size:33 + Math.min(25, 6 * Math.sqrt(n.count))}
      };
    });
    for (const edge of data.edges) {
      elements.push({data: {
        id: edge.id, source: edge.source, target: edge.target,
        weight: 0.95 + Math.min(2.7, 0.46 * Math.log10(1 + Number(edge.total))),
      }, classes: edge.status === "COMMITTED" ? "" : "declined"});
    }
    const large = data.nodes.length > 180;
    cy = cytoscape({
      container: canvas, elements, minZoom: 0.03, maxZoom: 2.5,
      boxSelectionEnabled: false, autounselectify: true,
      layout: large ? {name: "grid", padding: 46} : {
        name: "cose", animate: false, padding: 46, randomize: false,
        idealEdgeLength: () => 105, nodeRepulsion: () => 25000,
        componentSpacing: 95, nodeDimensionsIncludeLabels: true
      },
      style: [
        {selector:"node", style:{
          "background-color":"#101f2d", width:"data(size)", height:"data(size)",
          "background-image":"data(glyph)", "background-width":"61%", "background-height":"61%",
          "background-image-opacity":1, "background-image-containment":"inside",
          "underlay-color":"data(tint)", "underlay-opacity":0.12, "underlay-padding":6,
          "underlay-shape":"ellipse", "border-color":"data(tint)", "border-width":2.4,
          label:"data(title)", "font-size":15, "font-family":"Segoe UI, sans-serif",
          "font-weight":600, color:"#ebf2ff", "text-margin-y":8, "text-valign":"bottom",
          "min-zoomed-font-size":8, "text-background-color":"#0f1c2b",
          "text-background-opacity":0.94, "text-background-padding":2,
          "text-background-shape":"roundrectangle"
        }},
        {selector:"edge", style:{
          "curve-style":"bezier", width:"data(weight)", "line-color":"#586e89",
          "target-arrow-shape":"triangle", "target-arrow-color":"#839ab4",
          "arrow-scale":1, "target-distance-from-node":6, "source-distance-from-node":3,
          "control-point-step-size":54, "overlay-padding":5
        }},
        {selector:".declined", style:{
          "line-style":"dashed", "line-color":"#ff9a9e", "target-arrow-color":"#ff9a9e"
        }},
        {selector:".dim", style:{opacity:0.18}},
        {selector:"edge.lit", style:{"line-color":"#8de1ff","target-arrow-color":"#8de1ff"}},
        {selector:"node.lit, node.hover", style:{
          "border-width":3, "border-color":"#ffffff", "underlay-opacity":0.34,
          "min-zoomed-font-size":0,"z-index":5
        }},
        {selector:"edge.hover", style:{"line-color":"#ffffff","target-arrow-color":"#ffffff"}}
      ]
    });
    cy.on("mouseover mouseout", "node, edge", event => {
      const over = event.type === "mouseover";
      canvas.style.cursor = over ? "pointer" : "grab";
      event.target.toggleClass("hover", over);
      if (over) tooltip(event);
      else tip.hidden = true;
    });
    cy.on("zoom", scale);
    cy.on("viewport drag tapstart", () => { tip.hidden = true; });
    cy.on("tap", "node", e => inspect(e.target.id()));
    cy.on("tap", "edge", e => edgeView(data.edges.find(edge => edge.id === e.target.id())));
    cy.on("tap", e => { if (e.target === cy) overview(); });
    // Spread the initial layout along the longer axis, retaining the force-directed structure.
    if (data.nodes.length > 4 && !large) {
      const points = cy.nodes();
      const bounds = points.boundingBox({includeLabels:false});
      const ratio = (canvas.clientWidth / canvas.clientHeight) / (bounds.w / bounds.h);
      const stretch = Math.max(0.64, Math.min(1.7, ratio));
      points.positions(n => ({x:n.position("x") * Math.max(1, stretch),
                              y:n.position("y") / Math.min(1, stretch)}));
    }
    fit();
  }

  function highlight(items, focus) {
    cy.batch(() => {
      cy.elements().removeClass("dim lit hover");
      if (!items) return;
      cy.elements().difference(items).addClass("dim");
      items.edges().addClass("lit");
      if (focus) focus.addClass("lit");
    });
    if (focus) {
      const p = focus.renderedPosition();
      if (p.x < 35 || p.y < 35 || p.x > cy.width()-35 || p.y > cy.height()-50) cy.center(focus);
    }
  }

  function tabs(patterns) {
    get("accounts").setAttribute("aria-pressed", !patterns);
    get("patterns").setAttribute("aria-pressed", patterns);
    search.parentElement.hidden = patterns;
  }

  function begin(title, back = overview) {
    selection++;
    const button = action("← Back", back);
    button.classList.add("net-back");
    detail.replaceChildren(button, node("h2", title));
    detail.scrollTop = 0;
    get("inspector").scrollTop = 0;
    detail.focus({preventScroll:true});
    if (matchMedia("(max-width: 960px)").matches) get("inspector").scrollIntoView({block:"nearest"});
    return selection;
  }

  function riskBadge(n) {
    const badge = node("span", n.risk ?? "—", "net-score");
    badge.style.setProperty("--tone", color(n.risk));
    badge.title = score(n.risk);
    badge.setAttribute("aria-label", score(n.risk));
    return badge;
  }

  function overview() {
    if (!cy) return;
    selection++;
    tabs(false);
    const term = search.value.trim().toUpperCase().replace(/^ACC-|^#/, "");
    const nodes = data.nodes.filter(n => n.id.includes(term));
    nodes.sort((a,b) => {
      if (term && (a.id === term || b.id === term)) return a.id === term ? -1 : 1;
      if (order === "id") return direction * a.id.localeCompare(b.id, "en", {numeric:true});
      return direction * ((a[order] ?? -1) - (b[order] ?? -1)) || b.count-a.count;
    });
    highlight(term ? cy.nodes().filter(n => n.id().includes(term)) : null);
    const headings = node("div", null, "net-account net-head");
    for (const [field, title] of [["id","Account"],["count","Activity"],["risk","Risk"]]) {
      const button = node("button", title + (field === order ? (direction === -1 ? " ↓" : " ↑") : ""));
      button.setAttribute("aria-pressed", field === order);
      button.title = field === "count" ? "Sort by transfer attempts" : "Sort by " + title.toLowerCase();
      button.onclick = () => {
        direction = order === field ? -direction : (field === "id" ? 1 : -1);
        order = field;
        overview();
        detail.querySelector('[aria-pressed="true"]').focus();
      };
      headings.append(button);
    }
    detail.replaceChildren(headings);
    detail.scrollTop = 0;
    if (!nodes.length) detail.append(help("No matching accounts in this view."));
    for (const n of nodes) {
      const row = node("button", null, "net-account");
      const title = node("span", null, "net-title");
      title.style.setProperty("--tone", color(n.risk));
      title.append(icon(n.status === "FROZEN" ? "lock" : "user"), label(n.id));
      row.append(title, node("span", n.count), riskBadge(n));
      row.setAttribute("aria-label", [label(n.id),n.status,count(n.count,"attempt"),score(n.risk)].join(", "));
      row.onclick = () => inspect(n.id);
      const target = cy.getElementById(n.id);
      row.onmouseenter = () => target.addClass("hover");
      row.onmouseleave = () => target.removeClass("hover");
      detail.append(row);
    }
  }

  function inspect(id) {
    const n = data.nodes.find(item => item.id === id);
    tabs(false);
    const current = cy.getElementById(id);
    highlight(current.closedNeighborhood(), current);
    begin(label(id));
    const meta = node("div",null,"net-meta");
    meta.append(n.status + " · " + count(n.count, "attempt") + " · Risk", riskBadge(n));
    const totals = node("div",null,"net-totals");
    for (const [title,amount] of [["Received",n.incoming],["Sent",n.outgoing]]) {
      const metric = node("div");
      metric.append(help(title), currency(amount));
      totals.append(metric);
    }
    const traceButton = action("Trace outgoing transfers", () => trace(id));
    traceButton.className = "button primary";
    traceButton.append(icon("network"));
    detail.append(meta, totals, traceButton, node("h3", "Connections"));
    for (const edge of data.edges.filter(e => e.source === id || e.target === id)) {
      const other = edge.source === id ? edge.target : edge.source;
      const row = action((edge.source === id ? "To " : "From ") + label(other),
                         () => edgeView(edge, () => inspect(id)));
      row.append(help(formatEdge(edge)));
      detail.append(row);
    }
  }

  function records(transactions) {
    for (const tx of transactions) {
      const card = node("div", null, "net-record");
      card.append(node("strong", "#" + tx.id + " · " + currency(tx.amount)),
        help(pair(tx)), help(dateTime(tx.time)),
        help((tx.decision || tx.status) + " · " + score(tx.risk)));
      if (!data.example) card.append(action("View transaction", () => showTransaction(tx.id)));
      detail.append(card);
    }
  }

  function edgeView(edge, back) {
    tabs(false);
    begin(pair(edge), back);
    const item = cy.getElementById(edge.id);
    highlight(item.union(item.connectedNodes()));
    detail.append(help(formatEdge(edge)), action(label(edge.source), () => inspect(edge.source)),
      action(label(edge.target), () => inspect(edge.target)));
    records(edge.transactions);
  }

  function evidence(title, ids, back) {
    const wanted = new Set(ids);
    const edges = data.edges.filter(e => e.transactions.some(tx => wanted.has(tx.id)));
    const items = cy.collection(edges.map(e => cy.getElementById(e.id)[0]));
    highlight(items.union(items.connectedNodes()));
    begin(title, back);
    detail.append(help("Highlighted transfers are investigation leads. They do not establish fraud or prove that the same funds moved."));
    records(edges.flatMap(e => e.transactions).filter(t => wanted.has(t.id)).sort((a,b) => a.time.localeCompare(b.time)));
  }

  async function analysis(path, title, back, render, retry) {
    highlight();
    const ticket = begin(title, back);
    const status = help("Checking visible transfers…");
    detail.append(status);
    try {
      const result = await api("/graph/" + path + "?" + query);
      if (ticket !== selection) return;
      status.remove();
      render(result);
    } catch (error) {
      if (ticket !== selection) return;
      status.textContent = error.message;
      detail.append(action("Retry", retry));
    }
  }

  function trace(id) {
    analysis("trace/" + id, "From " + label(id), () => inspect(id), result => {
      const paths = Object.entries(result.paths).sort((a,b) => a[1].length-b[1].length);
      detail.append(help("Completed transfers in time order, up to " + result.depth + " steps. Select a route to see the transactions."));
      if (!paths.length) detail.append(help("No outgoing transfers in this view."));
      for (const [target, ids] of paths) {
        const title = label(id) + " → " + label(target);
        detail.append(action(title + " · " + ids.length + (ids.length === 1 ? " step" : " steps"),
          () => evidence(title, ids, () => trace(id))));
      }
    }, () => trace(id));
  }

  function patterns() {
    tabs(true);
    analysis("patterns", "Patterns", overview, results => {
      detail.append(help("Examples from completed transfers only. Fan-in or fan-out involves 3+ peers. Rapid means onward within 10 minutes. A circle returns in 2–3 steps."));
      if (!results.length) detail.append(help("No matching patterns in this view."));
      for (const result of results) {
        const title = result.kind + " · " + label(result.account);
        detail.append(action(title, () => evidence(title, result.ids, patterns)));
      }
    }, patterns);
  }

  async function load() {
    const ticket = ++revision;
    selection++;
    const params = Object.fromEntries(new FormData(form));
    query = queryString(params);
    search.value = "";
    tabs(false);
    tip.hidden = get("help").hidden = true;
    get("guide").setAttribute("aria-expanded", false);
    get("scale").textContent = "—";
    search.disabled = get("accounts").disabled = get("patterns").disabled = true;
    const active = Object.entries(params).filter(([key,value]) => key !== "example" && value);
    get("count").textContent = active.length;
    get("count").hidden = !active.length;
    if (cy) cy.destroy();
    cy = null;
    detail.replaceChildren();
    get("warning").hidden = get("empty").hidden = true;
    summary.textContent = "Loading network…";
    try {
      const response = await api("/graph/network?" + query);
      if (ticket !== revision) return;
      data = response;
      if (data.through) query += "&through=" + data.through;
      const notices = [];
      if (data.example) notices.push("Synthetic example · 15 Jan 2026 UTC. These records are separate from your ledger.");
      if (data.truncated) notices.push("Showing the latest " + data.limit + " attempts in the date range before amount and decision filters. Narrow the dates for older records.");
      if (data.skipped) notices.push(data.skipped + " incomplete records omitted.");
      get("warning").hidden = !notices.length;
      get("warning").textContent = notices.join(" ");
      summary.replaceChildren();
      const attempts = data.edges.reduce((n,e) => n + e.count, 0);
      for (const [symbol, num, name] of [["network",data.nodes.length,"account"],
        ["link",data.edges.length,"link"], ["flow",attempts,"attempt"]]) {
        const metric = node("span");
        metric.append(icon(symbol),node("strong",num)," " + name + (num === 1 ? "" : "s"));
        summary.append(metric);
      }
      if (!data.nodes.length) {
        get("empty").hidden = false;
        get("empty").textContent = "No matching transfers. Reset filters or choose the synthetic example.";
        return;
      }
      draw();
      search.disabled = get("accounts").disabled = get("patterns").disabled = false;
      overview();
    } catch (error) {
      if (ticket !== revision) return;
      summary.textContent = "Network unavailable. " + error.message;
      detail.replaceChildren(action("Retry", load));
    }
  }

  function filters(open) {
    form.hidden = !open;
    get("toggle").setAttribute("aria-expanded", open);
  }
  get("toggle").onclick = () => filters(form.hidden);
  get("accounts").onclick = () => { search.value = ""; overview(); };
  get("guide").onclick = get("dismiss").onclick = () => {
    get("help").hidden = !get("help").hidden;
    get("guide").setAttribute("aria-expanded", !get("help").hidden);
    (get("help").hidden ? get("guide") : get("dismiss")).focus({preventScroll:true});
  };
  const expand = get("expand");
  expand.onclick = () => {
    const expanded = $("network").classList.toggle("expanded");
    expand.setAttribute("aria-pressed", expanded);
    expand.title = expanded ? "Exit expanded view" : "Expand network";
    expand.setAttribute("aria-label", expand.title);
    expand.replaceChildren(icon(expanded ? "close" : "expand"));
    document.querySelector(".sidebar").inert = expanded;
    document.querySelector(".topbar").inert = expanded;
    requestAnimationFrame(fit);
  };
  form.onsubmit = event => { event.preventDefault(); filters(false); load(); };
  form.onreset = () => setTimeout(load, 0);
  form.elements.example.onchange = load;
  form.elements.decision.onchange = () => {
    if (form.elements.decision.value === "ROLLBACK") form.elements.declined.checked = true;
  };
  form.elements.declined.onchange = () => {
    if (!form.elements.declined.checked && form.elements.decision.value === "ROLLBACK") {
      form.elements.decision.value = "";
    }
  };
  search.oninput = overview;
  search.onkeydown = event => {
    if (event.key === "Enter") detail.querySelector("button.net-account")?.click();
  };
  new ResizeObserver(fit).observe(canvas);
  get("reload").onclick = load;
  get("patterns").onclick = patterns;
  get("fit").onclick = fit;
  for (const [button, scale] of [["plus", 1.35], ["minus", 1/1.35]]) {
    get(button).onclick = () => {
      if (cy) cy.zoom({level:Math.min(cy.maxZoom(), Math.max(cy.minZoom(),cy.zoom()*scale)), renderedPosition:{x:cy.width()/2,y:cy.height()/2}});
    };
  }
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !$("detail-dialog").open) {
      if (!get("help").hidden) return get("guide").click();
      if (!form.hidden) return filters(false);
      if ($("network").classList.contains("expanded")) return expand.click();
      if (!cy) return;
      search.value = "";
      overview();
      search.focus();
    }
  });
  load();
})();

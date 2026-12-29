/* The hub app's one script (SPEC 16.20). Same origin, loaded with `defer`, no inline script anywhere. Everything that comes from the
   server or from a person is put on the page with textContent or as a form value, never as html. Every change is a call of the
   API with the CSRF token that the page carries in <meta name="csrf-token">. */
(function () {
  "use strict";
  var doc = document;
  var meta = doc.querySelector('meta[name="csrf-token"]');
  var token = meta ? meta.getAttribute("content") : "";
  var msgs = (doc.getElementById("msgs") || {}).dataset || {};

  // The language travels: when this address names one, so does every address the script goes to.
  function nav(where) {
    var chosen = /(?:^|[?&])lang=(en|zh)(?:&|$)/.exec(window.location.search);
    if (chosen && where.indexOf("lang=") < 0) where += (where.indexOf("?") < 0 ? "?" : "&") + "lang=" + chosen[1];
    window.location.assign(where);
  }
  function camel(code) {
    return "err" + code.split("_").map(function (p) { return p.charAt(0).toUpperCase() + p.slice(1); }).join("");
  }
  function say(code, vars) {
    var text = msgs[camel(code)] || msgs.errInternal || code;
    return text.replace(/\{(\w+)\}/g, function (_, name) { return vars && vars[name] !== undefined ? vars[name] : ""; });
  }
  function banner(text) {
    var old = doc.querySelector(".banner.js");
    if (old) old.remove();
    var box = doc.createElement("div");
    box.className = "banner js";
    box.setAttribute("role", "alert");
    var wrap = doc.createElement("div");
    wrap.className = "wrap";
    wrap.textContent = text;
    box.appendChild(wrap);
    var band = doc.querySelector("main");
    band.parentNode.insertBefore(box, band);
    box.scrollIntoView({ block: "nearest" });
  }
  var onFormFail = null;        // on the submit page a message is shown in the form's own box, next to the buttons
  function fail(error, vars) {
    var code = error && error.code ? error.code : "internal";
    if (code === "unauthorized" || code === "reauth_required") { nav("/signin"); return; }
    if (code === "consent_required") { nav("/notice"); return; }
    var text = say(code, vars || { request_id: error && error.request_id || "" });
    if (onFormFail) onFormFail(text); else banner(text);
  }

  // These writes use fetch: as a form POST the browser would send Origin: null (our Referrer-Policy is no-referrer) and get 403.
  function api(method, path, body) {
    var headers = { "X-CSRF-Token": token, "Content-Type": "application/json" };       // always: the service takes JSON only
    var init = { method: method, headers: headers, credentials: "same-origin" };
    if (method !== "GET") init.body = JSON.stringify(body === undefined ? {} : body);
    return fetch(path, init).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (json) {
        if (response.ok && json.ok !== false) return { ok: true, data: json.data };
        var error = (json && json.error) || { code: "internal" };
        error.request_id = json && json.request_id;
        return { ok: false, error: error };
      });
    }, function () { return { ok: false, error: { code: "internal" } }; });
  }
  function busy(button, on) {
    if (!button) return;
    button.disabled = on;
    if (on) button.setAttribute("aria-busy", "true"); else button.removeAttribute("aria-busy");
  }

  var DRAFT = "hub-draft-";
  function clearDrafts() {
    try {
      var keys = [];
      for (var i = 0; i < window.localStorage.length; i++) keys.push(window.localStorage.key(i));
      keys.forEach(function (k) { if (k && k.indexOf(DRAFT) === 0) window.localStorage.removeItem(k); });
    } catch (e) { /* storage is off: nothing was kept */ }
  }

  // ---- buttons of the pages ----
  var actions = {
    logout: function () { return api("POST", "/api/logout", {}).then(function (r) { done(r, "/signin", true); }); },
    "logout-all": function () { return api("POST", "/api/logout-all", {}).then(function (r) { done(r, "/signin", true); }); },
    consent: function (button) {
      return api("POST", "/api/consent", { notice_version: button.dataset.version }).then(function (r) { done(r, "/"); });
    },
    withdraw: function (button) {
      return api("POST", "/api/submissions/" + button.dataset.id + "/withdraw", {}).then(function (r) { done(r, "/mine", true); });
    },
    "delete-account": function () {
      return api("DELETE", "/api/me", { confirm: "delete" }).then(function (r) { done(r, "/deleted", true); });
    },
    mark: function (button) {
      var on = button.getAttribute("aria-pressed") === "true";
      var path = "/api/" + button.dataset.kind + "/" + encodeURIComponent(button.dataset.id);
      return api(on ? "DELETE" : "PUT", path).then(function (r) {
        if (!r.ok) return fail(r.error);
        button.setAttribute("aria-pressed", on ? "false" : "true");
        button.textContent = on ? button.dataset.off : button.dataset.on;
      });
    },
    approve: function () {
      var box = doc.getElementById("review");
      return api("POST", "/api/queue/" + box.dataset.id + "/approve", { content_hash: box.dataset.hash }).then(function (r) { finished(r, "approve"); });
    },
    "return": function () {
      var box = doc.getElementById("review");
      var reason = doc.getElementById("reason").value;
      return api("POST", "/api/queue/" + box.dataset.id + "/return", { reason: reason }).then(function (r) { finished(r, "return"); });
    },
    confirm: function (button) {
      var box = doc.getElementById("review");
      return api("POST", "/api/queue/" + box.dataset.id + "/confirm", { index: parseInt(button.dataset.index, 10), content_hash: box.dataset.hash })
        .then(function (r) { if (!r.ok) return fail(r.error); window.location.reload(); });
    }
  };
  function done(result, where, clear) {
    if (!result.ok) return fail(result.error);
    if (clear) clearDrafts();
    nav(where);
  }
  function finished(result) {
    if (!result.ok) return fail(result.error);
    nav("/queue");
  }

  doc.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("button[data-act]");
    if (!button || !actions[button.dataset.act]) return;
    event.preventDefault();
    busy(button, true);
    var result = actions[button.dataset.act](button);
    if (result && result.then) result.then(function () { busy(button, false); }, function () { busy(button, false); fail({ code: "internal" }); });
    else busy(button, false);
  });

  var typed = doc.getElementById("confirm-login");
  if (typed) {
    var go = doc.querySelector('[data-act="delete-account"]');
    typed.addEventListener("input", function () { go.disabled = typed.value.trim().toLowerCase() !== typed.dataset.login.toLowerCase(); });
  }

  // ---- the submit form ----
  var form = doc.getElementById("wf");
  if (!form) return;
  var lists = { roles: doc.getElementById("roles"), handoff: doc.getElementById("handoff"), cards: doc.getElementById("cards") };
  var limits = { roles: 12, handoff: 24, cards: 12 };
  var summary = doc.getElementById("errsum");
  var sid = form.dataset.sid || "";
  var storeKey = DRAFT + form.dataset.account + "-" + (sid || "new");        // the account is in the key: another person's draft is never put back

  function field(path) { return doc.getElementById("f-" + path.replace(/\[(\d+)\]/g, "-$1").replace(/\./g, "-")); }
  function addItem(name, values) {
    var list = lists[name];
    if (list.children.length >= limits[name]) return null;
    var n = list.children.length;
    var item = doc.getElementById("t-" + name).content.firstElementChild.cloneNode(true);
    Array.prototype.forEach.call(item.querySelectorAll("*"), function (el) {
      Array.prototype.forEach.call(el.attributes, function (a) {
        if (a.value.indexOf("__N__") >= 0) el.setAttribute(a.name, a.value.replace(/__N__/g, String(n)));
      });
    });
    list.appendChild(item);
    wireCounts(item);
    refreshRoles();
    if (values) fill(item, name, n, values);
    return item;
  }
  function renumber(name) {
    // after a removal the items get new numbers, so ids and paths stay in step with the file
    Array.prototype.forEach.call(lists[name].children, function (item, n) {
      Array.prototype.forEach.call(item.querySelectorAll("[id],[for],[data-path],[data-for],[aria-describedby]"), function (el) {
        ["id", "for", "data-for", "aria-describedby"].forEach(function (a) {
          var v = el.getAttribute(a);
          if (v) el.setAttribute(a, v.replace(new RegExp("^(f-" + name + "-)\\d+"), "$1" + n));
        });
        var p = el.getAttribute("data-path");
        if (p) el.setAttribute("data-path", p.replace(new RegExp("^" + name + "\\.\\d+"), name + "." + n));
      });
    });
  }
  function get(obj, path) {
    return path.split(".").reduce(function (o, k) { return o == null ? undefined : o[k]; }, obj);
  }
  function fill(root, name, n, values) {
    Array.prototype.forEach.call(root.querySelectorAll("[data-path]"), function (el) {
      var path = el.dataset.path.replace(new RegExp("^" + name + "\\.\\d+\\."), "");
      var v = get(values, path);
      if (typeof v === "string") el.value = v;
    });
    refreshRoles();
    Array.prototype.forEach.call(root.querySelectorAll("[data-path]"), function (el) {
      var path = el.dataset.path.replace(new RegExp("^" + name + "\\.\\d+\\."), "");
      var v = get(values, path);
      if (typeof v === "string") el.value = v;
    });
    counts();
  }

  function roleNames() {
    return Array.prototype.map.call(lists.roles.querySelectorAll('input[data-path$=".name"]'), function (i) { return i.value; });
  }
  function refreshRoles() {
    var names = roleNames();
    Array.prototype.forEach.call(form.querySelectorAll("select[data-roles]"), function (select) {
      var keep = select.value;
      select.textContent = "";
      names.forEach(function (name) {
        var option = doc.createElement("option");
        option.value = name;
        option.textContent = name;
        select.appendChild(option);
      });
      if (names.indexOf(keep) >= 0) select.value = keep;
    });
  }

  function wireCounts(root) {
    Array.prototype.forEach.call(root.querySelectorAll(".count"), function (c) {
      if (c.dataset.wired) return;
      c.dataset.wired = "1";
      var input = doc.getElementById(c.dataset.for);
      if (input) input.addEventListener("input", counts);
    });
    counts();
  }
  function counts() {
    Array.prototype.forEach.call(form.querySelectorAll(".count"), function (c) {
      var input = doc.getElementById(c.dataset.for);
      if (input) c.textContent = input.value.length + " / " + c.dataset.max;
    });
  }

  function value(path) { var el = field(path); return el ? el.value : ""; }
  function pair(prefix) { return { en: value(prefix + ".en"), zh: value(prefix + ".zh") }; }
  function build() {
    var roles = [], handoff = [], cards = [];
    Array.prototype.forEach.call(lists.roles.children, function (item, n) {
      roles.push({ name: value("roles[" + n + "].name"), does: pair("roles[" + n + "].does") });
    });
    Array.prototype.forEach.call(lists.handoff.children, function (item, n) {
      handoff.push({ from: value("handoff[" + n + "].from"), to: value("handoff[" + n + "].to"), text: pair("handoff[" + n + "].text") });
    });
    Array.prototype.forEach.call(lists.cards.children, function (item, n) {
      cards.push({ role: value("cards[" + n + "].role"), title: pair("cards[" + n + "].title"), text: pair("cards[" + n + "].text") });
    });
    var agents = parseInt(value("agents"), 10);
    return {
      hub: 0, id: value("id"), industry: value("industry"), license: "CC-BY-4.0", author: "",
      contributors: value("contributors").split(/\r?\n/).map(function (s) { return s.trim(); }).filter(Boolean),
      updated: new Date().toISOString().slice(0, 10), agents: isNaN(agents) ? 0 : agents,
      title: pair("title"), summary: pair("summary"), roles: roles, handoff: handoff, cards: cards
    };
  }
  function restore(w) {
    ["id", "industry", "agents"].forEach(function (k) { if (w[k] !== undefined && field(k)) field(k).value = w[k]; });
    ["title", "summary"].forEach(function (k) {
      if (w[k]) { field(k + ".en").value = w[k].en || ""; field(k + ".zh").value = w[k].zh || ""; }
    });
    field("contributors").value = (w.contributors || []).join("\n");
    ["roles", "handoff", "cards"].forEach(function (name) {
      (w[name] || []).forEach(function (values) { addItem(name, values); });
    });
    refreshRoles();
    ["handoff", "cards"].forEach(function (name) {
      (w[name] || []).forEach(function (values, n) {
        ["from", "to", "role"].forEach(function (k) { var el = field(name + "[" + n + "]." + k); if (el && values[k]) el.value = values[k]; });
      });
    });
    counts();
  }
  function remember() {
    if (locked) return;
    try { window.localStorage.setItem(storeKey, JSON.stringify({ at: new Date().toISOString(), w: build() })); } catch (e) { /* storage is off: nothing is kept in the browser */ }
  }

  function labelOf(target) {
    // "Role 2, What it does English": the group of the field, its number, and its label
    var label = doc.querySelector('label[for="' + target.id + '"]');
    var text = label ? label.textContent.replace(/\s+/g, " ").trim() : "";
    var item = target.closest("li[data-item]");
    if (item) {
      var name = item.querySelector(".rh b");
      var n = Array.prototype.indexOf.call(item.parentNode.children, item) + 1;
      text = (name ? name.textContent + " " + n + ", " : "") + text;
    }
    return text;
  }
  function problemsList(problems, code) {
    var heading = doc.getElementById("es");
    var list = doc.getElementById("es-list");
    list.textContent = "";
    doc.getElementById("es-note").hidden = false;
    heading.textContent = say(code || "check_failed", { n: problems.length });
    if (problems.length === 1 && msgs.errCheckFailedOne) heading.textContent = msgs.errCheckFailedOne;
    problems.forEach(function (p) {
      var li = doc.createElement("li");
      var a = doc.createElement("a");
      var target = p.where ? field(p.where) || field(p.where.replace(/\[\d+\]$/, "")) : null;
      a.href = "#" + (target ? target.id : "wf");
      a.textContent = (target ? labelOf(target) + ": " : p.where ? p.where + ": " : "") + (p.message || "");
      li.appendChild(a);
      list.appendChild(li);
      if (target) {
        target.setAttribute("aria-invalid", "true");
        var box = target.closest(".field");
        var note = doc.createElement("p");
        note.className = "ferr";
        note.id = target.id + "-err";
        note.textContent = p.message || "";
        box.appendChild(note);
        box.classList.add("bad");
        target.setAttribute("aria-describedby", ((target.getAttribute("aria-describedby") || "") + " " + note.id).trim());
      }
    });
    summary.hidden = false;
    summary.focus();
  }
  function clearProblems() {
    summary.hidden = true;
    Array.prototype.forEach.call(form.querySelectorAll(".ferr"), function (el) {
      var target = doc.getElementById(el.id.replace(/-err$/, ""));
      if (target) target.setAttribute("aria-describedby", (target.getAttribute("aria-describedby") || "").replace(el.id, "").trim());
      el.remove();
    });
    Array.prototype.forEach.call(form.querySelectorAll(".field.bad"), function (el) { el.classList.remove("bad"); });
    Array.prototype.forEach.call(form.querySelectorAll("[aria-invalid]"), function (el) { el.removeAttribute("aria-invalid"); });
    var old = doc.querySelector(".banner.js");
    if (old) old.remove();
  }
  onFormFail = function (text) {
    doc.getElementById("es").textContent = text;
    doc.getElementById("es-list").textContent = "";
    doc.getElementById("es-note").hidden = true;
    summary.hidden = false;
    summary.focus();
  };

  function save() {
    clearProblems();
    remember();
    var workflow = build();
    var request = sid ? api("PUT", "/api/submissions/" + sid, { workflow: workflow }) : api("POST", "/api/submissions", { workflow: workflow });
    return request.then(function (r) {
      if (!r.ok) {
        if (r.error.code === "bad_workflow" && r.error.problems) problemsList(r.error.problems, "bad_workflow");
        else fail(r.error);
        return null;
      }
      if (!sid) {
        sid = String(r.data.id);
        form.dataset.sid = sid;
        try {
          var kept = window.localStorage.getItem(storeKey);
          window.localStorage.removeItem(storeKey);
          storeKey = DRAFT + form.dataset.account + "-" + sid;
          if (kept) window.localStorage.setItem(storeKey, kept);
        } catch (e) { storeKey = DRAFT + form.dataset.account + "-" + sid; }
        window.history.replaceState(null, "", "/submit/" + sid);
        field("id").readOnly = true;
      }
      if (r.data.problems && r.data.problems.length) { problemsList(r.data.problems); return r.data; }
      return r.data;
    });
  }

  form.addEventListener("click", function (event) {
    var button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.act === "add") {
      event.preventDefault();
      var item = addItem(button.dataset.list);
      if (item) { var first = item.querySelector("input,textarea,select"); if (first) first.focus(); }
    } else if (button.dataset.act === "remove") {
      event.preventDefault();
      var li = button.closest("li");
      var list = li.parentNode;
      li.remove();
      renumber(list.id);
      refreshRoles();
    }
  });
  form.addEventListener("input", function (event) {
    if (event.target.matches('input[data-path$=".name"]')) refreshRoles();
    remember();
  });
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (locked) return;
    var which = event.submitter && event.submitter.dataset.act;
    var button = event.submitter;
    busy(button, true);
    var saved = doc.getElementById("saved");
    saved.hidden = true;
    if (which === "save") {
      save().then(function (data) { busy(button, false); if (data && !(data.problems && data.problems.length)) saved.hidden = false; });
      return;
    }
    var licence = doc.getElementById("s-licence"), notice = doc.getElementById("s-notice");
    clearProblems();
    var missing = !licence.checked ? [licence, "licence_required"] : !notice.checked ? [notice, "notice_required"] : null;
    if (missing) {
      busy(button, false);
      fail({ code: missing[1] });                                       // the form's box at the top
      var text = say(missing[1]);
      [missing[0].closest("label"), button].forEach(function (where, i) {   // under the statement, and next to the button
        var note = doc.createElement("p");
        note.className = "ferr";
        note.id = "statement-err-" + i;
        note.textContent = text;
        if (i === 0) where.insertAdjacentElement("afterend", note); else where.parentNode.insertBefore(note, where);
      });
      missing[0].focus();                                               // the first error
      return;
    }
    save().then(function (data) {
      if (!data || (data.problems && data.problems.length)) { busy(button, false); return null; }
      return api("POST", "/api/submissions/" + sid + "/submit", { licence: licence.value, notice_version: notice.value }).then(function (r) {
        busy(button, false);
        if (!r.ok) {
          if (r.error.problems) problemsList(r.error.problems, "check_failed"); else fail(r.error);
          return;
        }
        try { window.localStorage.removeItem(storeKey); } catch (e) { /* none */ }
        nav("/mine");
      });
    });
  });

  // While the saved text of an edit page is not loaded, nothing may be saved: an empty form must never replace the person's text.
  var locked = false;
  function lock(on) {
    locked = on;
    Array.prototype.forEach.call(form.querySelectorAll('button[data-act="save"],button[data-act="submit"]'), function (b) { b.disabled = on; });
  }
  function fresh() {
    var kept = null;
    try { kept = JSON.parse(window.localStorage.getItem(storeKey) || "null"); } catch (e) { kept = null; }
    return kept && typeof kept === "object" && kept.w ? kept : null;
  }

  wireCounts(form);
  if (!sid) {
    var first = fresh();
    if (first) { restore(first.w); doc.getElementById("restored").hidden = false; }
    else { addItem("roles"); addItem("roles"); addItem("handoff"); }
  } else {
    lock(true);
    api("GET", "/api/submissions/" + sid).then(function (r) {
      if (!r.ok) { fail(r.error); return; }                                  // the form stays locked
      var theirs = r.data.workflow || {};
      var local = fresh();
      var newer = local && Date.parse(local.at) > Date.parse(r.data.updated);
      var useLocal = newer && window.confirm(msgs.jsRestoreAsk);
      restore(useLocal ? local.w : theirs);
      field("id").value = r.data.workflow_id;
      field("id").readOnly = true;
      if (useLocal) doc.getElementById("restored").hidden = false;
      lock(false);
    });
  }
})();

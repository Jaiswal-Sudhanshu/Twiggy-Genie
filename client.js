const $ = (id) => document.getElementById(id);
let key = null,
  busy = false;
function add(parent, tag, text, cls = "") {
  const e = document.createElement(tag);
  e.className = cls;
  e.textContent = text;
  parent.append(e);
  return e;
}
async function api(path, data, method = data ? "POST" : "GET", stream = false) {
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      "X-Twiggy": "web",
      "Content-Type": "application/json",
    },
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!r.ok) {
    const e = await r.json();
    throw Error(
      typeof e.detail === "string"
        ? e.detail
        : e.detail?.[0]?.msg || e.error || "Request failed",
    );
  }
  return stream ? r : await r.json();
}
function end() {
  $("scroll").scrollTop = $("scroll").scrollHeight;
}
async function refresh() {
  const c = await api("tools/view_cart", {});
  $("items").replaceChildren();
  let count = 0;
  for (const d of c.items) {
    count += d.quantity;
    add($("items"), "b", d.name);
    add(
      $("items"),
      "p",
      d.restaurant_id + " · " + d.veg_type + " · Spice " + d.spice_level + "/5",
      "muted",
    );
    const row = add($("items"), "div", "", "row");
    for (const delta of [-1, 1]) {
      if (delta === 1) add(row, "span", d.quantity + " × ₹" + d.price);
      const change = add(row, "button", delta < 0 ? "−" : "+");
      change.setAttribute(
        "aria-label",
        (delta < 0 ? "Decrease " : "Increase ") + d.name,
      );
      change.onclick = async () => {
        if (busy) return;
        try {
          await api("tools/add_to_cart", {
            dish_id: d.id,
            quantity: d.quantity + delta,
            mode: "set",
          });
          key = null;
          await refresh();
        } catch (e) {
          alert(e.message);
        }
      };
    }
  }
  $("count").textContent = count + " item" + (count === 1 ? "" : "s");
  $("total").textContent = "₹" + c.total;
  $("eta").textContent = count
    ? c.eta_minutes + " min · ₹" + (c.budget - c.total) + " left in budget"
    : "";
  $("status").textContent = count
    ? "Cart limit ₹" +
      c.budget +
      " · Checked against saved dietary restrictions"
    : "";
  $("review").disabled = !count;
}
async function events(r, handle) {
  let buffer = "";
  for await (const chunk of r.body.pipeThrough(new TextDecoderStream())) {
    buffer += chunk;
    let i;
    while ((i = buffer.indexOf("\n\n")) >= 0) {
      handle(buffer.slice(6, i));
      buffer = buffer.slice(i + 2);
    }
  }
}
async function watch(order) {
  const el = add($("messages"), "div", "", "bubble");
  await events(
    await api("orders/" + order.order_id + "/events", null, "GET", true),
    (s) => {
      el.textContent = "● " + s.replaceAll("_", " ") + " · ₹" + order.total;
      end();
    },
  );
}
async function send(text) {
  if (busy || !text.trim()) return;
  busy = true;
  $("send").disabled = true;
  $("q").value = "";
  add($("messages"), "div", text, "bubble mine");
  const trace = add($("messages"), "details", ""),
    title = add(trace, "summary", "Checking your preferences…"),
    reply = add($("messages"), "div", "", "bubble");
  let calls = 0;
  end();
  try {
    await events(
      await api("chat", { text, confirmation_id: key }, "POST", true),
      (line) => {
        const e = JSON.parse(line);
        if (e.tool) {
          title.textContent =
            ++calls + " tool calls · " + e.tool.replaceAll("_", " ");
          add(trace, "code", e.tool + " " + JSON.stringify(e.args));
        }
        if (e.delta) reply.append(e.delta);
        if (e.result) {
          if (!calls) trace.remove();
          const r = e.result;
          if (r.evidence) add(reply, "p", r.evidence, "evidence");
          if (r.actions) {
            const controls = add(reply, "div", "");
            for (const a of r.actions)
              add(controls, "button", a).onclick = () => {
                controls.remove();
                send(a);
              };
          }

          key = r.preview?.confirmation_id || r.confirmation_id || null;
          if (key) {
            const actions = add(reply, "div", ""),
              ref = key;
            for (const label of ["Yes", "No"])
              add(
                actions,
                "button",
                label,
                label === "Yes" ? "primary" : "",
              ).onclick = () => {
                if (ref === key) {
                  actions.remove();
                  send(label);
                } else alert("Please review the current cart first.");
              };
          }
          if (r.kind === "placed")
            watch(r.order).catch(() =>
              add(reply, "small", " Ask for status to refresh."),
            );
        }
        end();
      },
    );
    await refresh();
  } catch (e) {
    reply.textContent = e.message;
  } finally {
    busy = false;
    $("send").disabled = false;
    end();
  }
}
$("composer").onsubmit = (e) => {
  e.preventDefault();
  send($("q").value);
};
document
  .querySelectorAll(".choices button")
  .forEach((b) => (b.onclick = () => send(b.firstChild.textContent.trim())));
$("review").onclick = () => send("Preview order");
$("profileBtn").onclick = $("edit").onclick = () => $("settings").showModal();
$("profile").onsubmit = async (e) => {
  e.preventDefault();
  const p = Object.fromEntries(new FormData(e.target));
  p.allergens = p.allergens
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
  for (const k of ["lat", "lng"]) p[k] = p[k] ? Number(p[k]) : null;
  try {
    await api("profile", p, "PUT");
    location.reload();
  } catch (e) {
    alert(e.message);
  }
};
$("login").onclick = async () => {
  if (registered) {
    await api("logout", {});
    sessionStorage.removeItem("account");
    location.reload();
  } else $("auth").showModal();
};
$("credentials").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api(e.submitter.value, Object.fromEntries(new FormData(e.target)));

    location.reload();
  } catch (e) {
    alert(e.message);
  }
};
async function start() {
  try {
    registered = (await api("account")).registered;
  } catch (e) {
    if (e.message !== "Bearer token required") throw e;
    await api("guest", {});
  }
  const p = await api("profile");
  $("login").textContent = registered ? "Sign out" : "Sign in";
  $("profileBtn").textContent = "" + p.city + " ▾";
  $("prefs").textContent = p.city + " · " + p.diet + " · ₹" + p.budget;
  $("avoid").textContent = p.allergens.length
    ? "Avoiding " + p.allergens.join(", ")
    : "No allergens selected";
  for (const k in p) $("profile").elements.namedItem(k).value = p[k] ?? "";
  await refresh();
  const orders = await api("orders");
  if (orders.length && !["CANCELLED", "DELIVERED"].includes(orders[0].status))
    watch(orders[0]);
}
let registered = false;
sessionStorage.removeItem("token");
document
  .querySelectorAll(".close")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
$("erase").onclick = async () => {
  if (confirm("Permanently delete your demo profile, orders and sessions?")) {
    await api("account", null, "DELETE");
    location.reload();
  }
};
start().catch((e) => {
  $("notice").textContent = e.message;
  add($("notice"), "button", "Reset session").onclick = () => {
    api("guest", {}).then(() => location.reload());
  };
});

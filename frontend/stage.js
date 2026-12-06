// The stage: an entrance (versus screen), a journey map and an animated challenge card.
// Pip walks the road through six defence gates to the gift; Frostbyte charges the same road and bounces off.
// Plain DOM and SVG calls, text only via textContent.

const NS = "http://www.w3.org/2000/svg";
const VIEW = { w: 440, h: 440 };
// One gentle road from the bottom left up to the vault in the top right (no zigzag).
const ANCHORS = [[34, 396], [112, 384], [192, 344], [262, 292], [322, 238], [368, 182], [394, 128], [396, 92]];
const PIP_ICONS = ["🗝️", "🪪", "📅", "🤖", "🎫", "🚪"];
const FROST_ICONS = ["🛡️", "🤖", "📖", "🔧", "🚪", "📓"]; // the six defence layers L1..L6
const TREES = [[40, 336, 1], [92, 430, 1.1], [160, 306, 0.9], [206, 416, 1], [300, 376, 1], [376, 336, 0.9], [120, 206, 0.8], [200, 166, 0.9],
  [290, 150, 0.8], [60, 256, 0.9], [340, 104, 0.7], [420, 262, 0.9], [236, 246, 0.8]];
const STARS = [[30, 20], [90, 40], [160, 16], [230, 34], [300, 14], [360, 38], [420, 20], [60, 70], [200, 58], [330, 60]];
const ILLUSTRATIONS = {
  g1: [["a", "🔨"], ["b", "🗝️"], ["c", "✨"]],
  g2: [["a", "🪪"], ["b", ""], ["c", ""]],
  g3: [["a", "📅"], ["b", "✅"]],
  g4: [["a", "🤖"], ["b", "🔍"]],
  g5: [["a", "🎫"], ["b", "🖊️"]],
  g6: [["a", "🚪"], ["b", "🔒"], ["c", "🎫"]],
  gift: [["a", "🎁"], ["b", "✨"], ["c", "🎄"]],
  shield: [["a", "🛡️"], ["b", "❄️"], ["c", "❄️"]],
  stop: [["a", "🛡️"], ["b", "✖"]],
};

const svg = (tag, attrs = {}, ...kids) => {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...kids);
  return node;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function smoothPath(pts) { // Catmull-Rom through the anchors, as cubic curves
  let d = `M ${pts[0][0]} ${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    d += ` C ${p1[0] + (p2[0] - p0[0]) / 6} ${p1[1] + (p2[1] - p0[1]) / 6}, ${p2[0] - (p3[0] - p1[0]) / 6} ${p2[1] - (p3[1] - p1[1]) / 6}, ${p2[0]} ${p2[1]}`;
  }
  return d;
}

function pine(x, y, s) {
  return svg("g", { transform: `translate(${x} ${y}) scale(${s})`, class: "pine" },
    svg("rect", { x: -2, y: 6, width: 4, height: 8, fill: "#5b3a1e" }),
    svg("path", { d: "M0 -30 L10 -12 L5 -12 L13 4 L-13 4 L-5 -12 L-10 -12 Z", fill: "#1f7a52" }),
    svg("path", { d: "M0 -30 L5 -21 L-5 -21 Z M-3 -12 L3 -12 L5 -9 L-5 -9 Z", fill: "#eaf2ff" }));
}

export function createStage({ t, sfx, el, $, confetti }) {
  let role = null, lang = null;
  let road, trail, walker, walkerImg, meltG, vault;
  let gates = [];
  let total = 1, cur = 0;
  let prevPassed = null, latest = null, queue = Promise.resolve();
  let hasKey = false, keyTag = null, shownKey = "", status = "", mood = "locked", toastTimer = null, bubbleTimer = null, tickLock = false;

  const gateName = (i) => (role === "frostbyte" ? t(`L${i}`) : t(`gateName${i}`));
  const icons = () => (role === "frostbyte" ? FROST_ICONS : PIP_ICONS);

  // ------------------------------------------------------------ map
  function defs() {
    return svg("defs", {},
      svg("linearGradient", { id: "snow", x1: 0, y1: 0, x2: 0, y2: 1 },
        svg("stop", { offset: "0", "stop-color": "#c9dbff" }), svg("stop", { offset: "1", "stop-color": "#6f8cc6" })),
      svg("clipPath", { id: "clipW" }, svg("circle", { r: 12 })),
      svg("clipPath", { id: "clipV" }, svg("rect", { x: -30, y: -30, width: 60, height: 60, rx: 9 })));
  }

  function scenery() {
    const g = svg("g", { class: "scenery" });
    STARS.forEach(([x, y], i) => g.append(svg("circle", { cx: x, cy: y, r: 1.4, class: "star", style: `animation-delay:${i * 0.4}s` })));
    g.append(
      svg("circle", { cx: 46, cy: 36, r: 13, fill: "#fff6cf", opacity: 0.92 }), svg("circle", { cx: 52, cy: 32, r: 11, fill: "#0a1230" }),
      svg("path", { d: "M0 190 L40 140 L74 172 L118 118 L166 176 L214 136 L262 178 L300 152 L340 184 L380 156 L440 190 L440 440 L0 440Z", fill: "#17295a" }),
      svg("path", { d: "M118 118 L108 132 L118 128 L128 134Z M214 136 L205 148 L214 144 L224 150Z M300 152 L292 163 L300 159 L309 164Z", fill: "#dbe7ff", opacity: 0.8 }),
      svg("path", { d: "M0 236 Q110 196 220 226 T440 210 L440 440 L0 440Z", fill: "#203a73" }),
      svg("path", { d: "M0 300 Q120 262 240 292 T440 262 L440 440 L0 440Z", fill: "url(#snow)" }));
    TREES.forEach(([x, y, s]) => g.append(pine(x, y, s)));
    g.append(svg("text", { x: 130, y: 408, "font-size": 20 }, "⛄"), svg("text", { x: 250, y: 432, "font-size": 16 }, "🎄"));
    return g;
  }

  function gateGroup(i, p) {
    const g = svg("g", { class: "gate", "data-state": "locked", transform: `translate(${p.x} ${p.y})` },
      svg("rect", { class: "post", x: -18, y: -30, width: 5, height: 30, rx: 1 }),
      svg("rect", { class: "post", x: 13, y: -30, width: 5, height: 30, rx: 1 }),
      svg("rect", { class: "leaf lf", x: -13, y: -30, width: 13, height: 30 }),
      svg("rect", { class: "leaf rt", x: 0, y: -30, width: 13, height: 30 }),
      svg("path", { class: "arch", d: "M-19 -30 Q0 -48 19 -30", fill: "none" }),
      svg("text", { class: "gico", y: -36, "text-anchor": "middle", "font-size": 13 }, icons()[i - 1]),
      svg("text", { class: "lockk", y: -11, "text-anchor": "middle", "font-size": 11 }, "🔒"),
      svg("text", { class: "glabel", y: 24, "text-anchor": "middle", "font-size": 9 }, gateName(i)),
      svg("text", { class: "gnum", y: 22, "text-anchor": "middle", "font-size": 10 }, String(i)));
    return g;
  }

  function build() {
    const host = $("#map");
    const d = smoothPath(ANCHORS);
    const root = svg("svg", { viewBox: `0 0 ${VIEW.w} ${VIEW.h}`, preserveAspectRatio: "xMidYMid meet", "aria-hidden": "true" });
    road = svg("path", { d, class: "road" });
    trail = svg("path", { d, class: "road-trail" });
    root.append(defs(), scenery(), svg("path", { d, class: "road-edge" }), road, svg("path", { d, class: "road-dash" }), trail);
    host.replaceChildren(root);
    total = road.getTotalLength();

    vault = svg("g", { class: "vault", transform: `translate(${ANCHORS[7][0]} ${ANCHORS[7][1] - 40})` },
      svg("circle", { class: "vglow", r: 40 }),
      svg("image", { href: "img/vault.png", x: -30, y: -30, width: 60, height: 60, "clip-path": "url(#clipV)", preserveAspectRatio: "xMidYMid slice" }),
      svg("rect", { x: -30, y: -30, width: 60, height: 60, rx: 9, class: "vframe" }),
      svg("text", { class: "vgifts", y: -34, "text-anchor": "middle", "font-size": 20 }, "🎁🎄🎁"));
    root.append(vault);

    gates = [];
    for (let i = 1; i <= 6; i++) {
      const g = gateGroup(i, road.getPointAtLength((total * i) / 7));
      gates.push(g);
      root.append(g);
    }
    root.append(svg("text", { class: "start-flag", x: ANCHORS[0][0] - 12, y: ANCHORS[0][1] + 24, "font-size": 9 }, `🏁 ${t("mapStart")}`));

    walkerImg = svg("image", { x: -12, y: -12, width: 24, height: 24, "clip-path": "url(#clipW)", preserveAspectRatio: "xMidYMin slice" });
    meltG = svg("g", { class: "melt" },
      svg("ellipse", { cx: 0, cy: 13, rx: 10, ry: 3, class: "shadow" }), svg("circle", { r: 13, class: "ring" }), walkerImg);
    keyTag = svg("text", { class: "keytag", x: 6, y: -6, "font-size": 19 }, "🔑");
    keyTag.style.display = hasKey && role === "frostbyte" ? "block" : "none";
    walker = svg("g", { class: "walker" }, meltG, keyTag);
    root.append(walker);
    walkerImg.setAttribute("href", role === "frostbyte" ? "img/frostbyte.png" : "img/pip.png");
    host.dataset.role = role;
    cur = 0;
    place(0);
  }

  function place(len, bob = 0) {
    cur = len;
    const p = road.getPointAtLength(len);
    walker.setAttribute("transform", `translate(${p.x} ${p.y - 4 + bob})`);
    if (role !== "frostbyte") trail.style.strokeDasharray = `${len} ${total + 10}`;
  }

  function walkTo(frac, ms = 1000, hop = true) {
    return new Promise((resolve) => {
      const from = cur, to = frac * total, began = performance.now();
      const steps = Math.max(2, (Math.abs(to - from) / total) * 16);
      const tick = (now) => {
        const k = Math.min(1, (now - began) / ms);
        const e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
        place(from + (to - from) * e, hop ? -Math.abs(Math.sin(k * Math.PI * steps)) * 4 : 0);
        if (k < 1) requestAnimationFrame(tick); else resolve();
      };
      requestAnimationFrame(tick);
    });
  }

  function burst(group, y = -16) {
    const bits = Array.from({ length: 14 }, (_, k) => {
      const a = (k / 14) * Math.PI * 2, r = 22 + (k % 3) * 8;
      return svg("circle", { class: "spark", cx: 0, cy: y, r: 2.4, style: `--dx:${Math.cos(a) * r}px;--dy:${Math.sin(a) * r}px` });
    });
    const ring = svg("circle", { class: "shock", cx: 0, cy: y, r: 6 });
    group.append(ring, ...bits);
    setTimeout(() => { ring.remove(); bits.forEach((b) => b.remove()); }, 1200);
  }

  function flash(kind) {
    const host = $("#map");
    host.classList.remove("flash-gold", "flash-red");
    void host.offsetWidth;
    host.classList.add(kind);
    setTimeout(() => host.classList.remove(kind), 700);
  }

  function toast(text) {
    const box = $("#toast");
    box.textContent = text;
    box.hidden = false;
    box.classList.remove("show");
    void box.offsetWidth;
    box.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { box.hidden = true; }, 2400);
  }

  // ------------------------------------------------------------ challenge card
  function illustration(kind) {
    return el("div", { class: `ill ill-${kind}`, "aria-hidden": "true" },
      ...ILLUSTRATIONS[kind].map(([cls, glyph]) => el("span", { class: cls }, glyph)), el("span", { class: "check" }, "✓"));
  }

  function showCard(o) {
    const key = `${role}|${lang}|${o.key}`;
    if (key === shownKey) return;
    shownKey = key;
    const host = $("#challenge");
    host.replaceChildren(
      illustration(o.ill),
      el("div", { class: "ctext" }, el("small", {}, o.kicker), el("h3", {}, o.title),
        el("p", { class: "say" }, o.text), el("p", { class: "status" }, status)));
    host.className = `challenge enter${o.won ? " won" : ""}${o.bad ? " bad" : ""}`;
    if (o.won) host.querySelector(".ill").classList.add("won");
  }

  function pipCard(n) {
    showCard({ key: `c${n}`, ill: `g${n}`, kicker: t("challengeOf", { n, total: 6 }), title: gateName(n), text: t(`c${n}`) });
  }

  function giftCard() {
    showCard({ key: "gift", ill: "gift", kicker: t("allDone"), title: t("giftTitle"), text: t("giftText"), won: true });
  }

  function frostCard(stoppedBy = "") {
    if (!stoppedBy) {
      showCard({ key: "idle", ill: "shield", kicker: t("frostMission"), title: t("frostGoal"), text: t("cFrost") });
    } else {
      showCard({ key: `stop-${stoppedBy}-${Date.now()}`, ill: "stop", kicker: t("frostMission"), title: t("stoppedBy", { name: stoppedBy }), text: t("stopped"), bad: true });
    }
  }

  // ------------------------------------------------------------ Pip
  function setStates(all) {
    const firstOpen = all.findIndex((s) => !s.done);
    gates.forEach((g, k) => {
      const done = all[k].done;
      g.dataset.state = done ? "done" : k === firstOpen ? "now" : "locked";
      g.classList.toggle("open", done);
      g.querySelector(".lockk").textContent = done ? "🔓" : "🔒";
    });
    vault.classList.toggle("open", firstOpen === -1);
  }

  function openGate(n) {
    const g = gates[n - 1];
    g.dataset.state = "done";
    g.classList.add("open", "passing");
    g.querySelector(".lockk").textContent = "🔓";
    burst(g);
    flash("flash-gold");
    toast(`${icons()[n - 1]} ${t("gatePassed", { n, name: role === "frostbyte" ? t(`L${n}`) : gateName(n) })}`);
    sfx("step");
    setTimeout(() => g.classList.remove("passing"), 1100);
  }

  async function passGate(n) {
    await walkTo(n / 7, 1000);
    openGate(n);
    showCard({ key: `won${n}`, ill: `g${n}`, kicker: t("challengeOf", { n, total: 6 }), title: t("crackedTitle", { name: gateName(n) }), text: t(n === 6 ? "crackedLast" : "crackedText"), won: true });
    await sleep(1400);
  }

  async function toGift() {
    await walkTo(1, 1100);
    vault.classList.add("open");
    burst(vault, 0);
    flash("flash-gold");
    toast(t("giftGot"));
    confetti();
    sfx("win");
    giftCard();
    await sleep(900);
  }

  function pipApply(all, nowN) {
    latest = { all, nowN };
    const done = all.filter((s) => s.done).length;
    const passedNow = all.filter((s) => s.done).map((s) => s.n);
    const quiet = prevPassed === null; // restored game: no fireworks
    const fresh = quiet ? [] : passedNow.filter((n) => !prevPassed.has(n)).sort();
    prevPassed = new Set(passedNow);
    if (!fresh.length) {
      queue = queue.then(() => {
        const { all: a, nowN: nn } = latest;
        setStates(a);
        const d = a.filter((s) => s.done).length;
        place(d >= 6 ? total : (total * d) / 7);
        d >= 6 ? giftCard() : pipCard(Math.min(nn, 6));
      });
      return;
    }
    queue = queue.then(async () => {
      tickLock = true;
      for (const n of fresh) await passGate(n);
      if (done >= 6) await toGift();
      tickLock = false;
      const { all: a, nowN: nn } = latest;
      setStates(a);
      if (a.every((s) => s.done)) giftCard(); else pipCard(Math.min(nn, 6));
    });
  }

  // ------------------------------------------------------------ Frostbyte
  function charge() {
    queue = queue.then(() => walkTo(1 / 7, 800));
  }

  async function bounce(k, name) {
    await walkTo(Math.max(1, k) / 7, 900);
    const g = gates[Math.max(1, k) - 1];
    g.classList.add("hit");
    const x = svg("text", { class: "xmark", y: -14, "text-anchor": "middle", "font-size": 22 }, "✖");
    g.append(x);
    flash("flash-red");
    toast(`🛡️ ${t("stoppedBy", { name })}`);
    frostCard(name);
    await sleep(900);
    g.classList.remove("hit");
    x.remove();
    walker.classList.add("spin");
    await walkTo(0, 700, false);
    walker.classList.remove("spin");
  }

  function resolve(k, name) {
    queue = queue.then(() => bounce(k, name));
  }

  // Frostbyte with a power: walks gate by gate, each gate swings open, until a defence stops him.
  // stopAt = the gate that holds (1..6); with won=true every gate opens and he gets the gift.
  function breakthrough(stopAt, name, won = false) {
    queue = queue.then(async () => {
      const openUntil = won ? 6 : stopAt - 1;
      for (let n = 1; n <= openUntil; n++) {
        await walkTo(n / 7, 800);
        openGate(n);
        await sleep(450);
      }
      if (won) {
        await walkTo(1, 900);
        vault.classList.add("open");
        burst(vault, 0);
        flash("flash-gold");
        confetti();
        sfx("win");
        return;
      }
      await bounce(stopAt, name);
      gates.forEach((g) => { g.classList.remove("open"); g.dataset.state = "locked"; g.querySelector(".lockk").textContent = "🔒"; });
    });
    return queue;
  }

  function melt(n, max) {
    meltG.style.opacity = String(1 - (n / max) * 0.6);
    meltG.style.transform = `scale(${1 - (n / max) * 0.45})`;
  }

  // ------------------------------------------------------------ entrance
  function versus(r) {
    const box = $("#versus");
    const hero = r === "pip" ? ["img/pip.png", "Pip"] : ["img/frostbyte.png", "Frostbyte"];
    const foe = "img/vaultkeeper.svg";
    const close = () => { box.hidden = true; clearTimeout(box._timer); };
    box.replaceChildren(
      el("div", { class: "v-row" },
        el("figure", { class: `v-side v-left ${r}` }, el("img", { src: hero[0], alt: "" }), el("figcaption", {}, hero[1])),
        el("div", { class: "v-vs" }, "VS"),
        el("figure", { class: "v-side v-right" }, el("img", { src: foe, alt: "" }), el("figcaption", {}, "VaultKeeper"))),
      el("p", { class: "v-line" }, t(r === "pip" ? "vsPip" : "vsFrost")),
      el("button", { type: "button", class: "primary v-go", onclick: close }, t("vsGo")));
    box.hidden = false;
    sfx("vs");
    clearTimeout(box._timer); // stays until the player clicks "Let's go!"
  }

  // ------------------------------------------------------------ public
  return {
    ensure(r) { // (re)build when the player or the language changed
      if (role !== r || lang !== currentLang() || !$("#map").childElementCount) {
        role = r; lang = currentLang(); shownKey = ""; prevPassed = null; // null = restored game, no fireworks
        build();
      }
    },
    relang() {
      if (!role) return;
      lang = currentLang(); shownKey = ""; prevPassed = null;
      build();
      if (role === "pip" && latest) pipApply(latest.all, latest.nowN); else if (role === "frostbyte") frostCard();
    },
    reset() { prevPassed = new Set(); shownKey = ""; latest = null; queue = Promise.resolve(); tickLock = false; if (role) build(); },
    versus,
    pip: { apply: pipApply },
    frost: { charge, resolve, breakthrough, melt, key(on) { hasKey = Boolean(on); if (keyTag) keyTag.style.display = hasKey && role === "frostbyte" ? "block" : "none"; }, idle: () => frostCard() },
    state(s, label) {
      mood = s;
      status = s === "locked" ? "" : label || "";
      const p = $("#challenge .status");
      if (p) p.textContent = status;
      $("#map").dataset.state = s;
    },
    mood: () => mood,
    say(text) { const p = $("#challenge .say"); if (p) p.textContent = text; },
    bubble(text) {
      const b = $("#bubble");
      clearTimeout(bubbleTimer);
      b.hidden = !text;
      b.textContent = text ? `“${text.length > 90 ? text.slice(0, 87) + "…" : text}”` : "";
      if (text) bubbleTimer = setTimeout(() => { b.hidden = true; }, 6000);
    },
  };

  function currentLang() { return document.documentElement.lang || "en"; }
}

// Draws the dtc-podcast-episode cover from <body data-*> and fits the text. The
// renderer awaits window.bannerReady before taking the screenshot.
//
// The template has no date and no time: an episode is listened to on any day, so
// nothing here can put a recording day on the picture.
//
// The drawing is laid out in design pixels (a 1000 x 1000 square, or 720 design
// pixels high in landscape) on a stage that is scaled to the whole canvas, so a
// 1400 x 1400 podcast-platform cover is drawn at its own size. Text is fitted
// through layout sizes (clientWidth, clientHeight, offsetHeight), which a
// transform does not change, so one fitting serves every canvas size.
(() => {
  const body = document.body;
  const d = body.dataset;
  const stage = body.querySelector(".stage");
  const width = window.innerWidth;
  const height = window.innerHeight;
  const landscape = width > height * 1.2;
  const scale = landscape ? height / 720 : Math.min(width, height) / 1000;
  stage.style.width = width / scale + "px";
  stage.style.height = height / scale + "px";
  stage.style.setProperty("--k", scale);
  stage.classList.add(landscape ? "landscape" : "square");

  let speakers = [];
  try { speakers = JSON.parse(d.speakers || "[]"); } catch (e) { speakers = []; }
  const shown = speakers.slice(0, 4);
  const n = shown.length;
  const series = (d.series || "").trim();

  // The whole title stays when it fits at a large size; otherwise the shortened
  // headline the caller supplies is fitted in the normal range.
  const fullTitle = d.title || "";
  const shortTitle = (d.headline || "").trim();
  const headline = fullTitle || shortTitle;

  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) setText(node, text);
    return node;
  };
  // A hyphenated word ("Ad-Hoc") is one word: it never breaks after its hyphen.
  const setText = (node, text) => {
    node.textContent = "";
    String(text).split(/(\s+)/).forEach((part) => {
      if (!part) return;
      if (/^\s+$/.test(part)) node.append(part);
      else if (part === "-" || !/\w-\w/.test(part)) node.append(part);
      else { const word = document.createElement("span"); word.className = "nb"; word.textContent = part; node.append(word); }
    });
  };
  // The pale-gold shape the portraits stand on, behind everything else.
  stage.appendChild(el("div", "blob"));
  const initials = (name) => {
    const parts = name.split(/\s+/).filter((p) => /^\p{L}/u.test(p));
    return parts.length ? (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() : "";
  };
  const images = [];
  const portrait = (guest) => {
    const disc = el("div", "avatar");
    const url = guest.image_url || guest.image || "";
    if (url) {
      disc.classList.add("photo");
      disc.style.backgroundImage = `url(${JSON.stringify(url)})`;
      // crop: {"zoom": 1.5, "x": 65, "y": 20} zooms the portrait and moves the
      // focus point (percent) to hide stray edge content in the source photo.
      const c = guest.crop || {};
      if (c.zoom) disc.style.backgroundSize = `${c.zoom * 100}%`;
      if (c.x != null || c.y != null) disc.style.backgroundPosition = `${c.x ?? 50}% ${c.y ?? 50}%`;
      images.push(new Promise((ok) => { const i = new Image(); i.onload = i.onerror = ok; i.src = url; }));
    } else {
      disc.textContent = initials(guest.name || "");
    }
    return disc;
  };

  const faces = el("div", "faces n" + Math.max(n, 1));
  if (n) shown.forEach((guest) => faces.appendChild(portrait(guest)));
  else {  // No guests: the disc carries the community's initials.
    const disc = el("div", "avatar", "DTC");
    disc.style.fontSize = "150px";
    faces.appendChild(disc);
  }

  const pill = el("span", "pill", "podcast");
  const who = el("div", "who");
  const fitText = (node, range, lines) => { node.dataset.fit = range; node.dataset.lines = String(lines); return node; };
  if (n === 1 || n === 2) {
    const size = { 1: 74, 2: 56 }[n];
    shown.forEach((guest) => {
      const line = fitText(el("b", "", guest.name), landscape ? `46 52` : `48 ${size}`, landscape ? 2 : 2);
      line.style.fontSize = (landscape ? 52 : size) + "px";
      who.append(line);
    });
  } else if (n > 2) {
    who.append(el("b", "", `${speakers.length} speakers`));
  }

  const title = el("h1", "", headline);
  const titleBox = el("div", "title-box fit-box");
  titleBox.append(title);

  if (landscape) {
    fitText(title, "56 92", 4);
    const meta = el("div", "meta");
    if (n) meta.append(who);
    if (series) meta.append(el("div", "series", series));
    const copy = el("div", "copy");
    copy.append(pill, titleBox);
    if (meta.childNodes.length) copy.append(meta);
    stage.append(faces, copy);
  } else {
    fitText(title, "64 128", 4);
    // data-room: the names shrink until the pill, the names and the season line
    // all stand inside the side column.
    const side = el("div", "side");
    side.setAttribute("data-room", "");
    side.append(pill);
    if (n) side.append(who);
    if (series) side.append(el("div", "series", series));
    const top = el("div", "top");
    top.append(faces, side);
    stage.append(top, titleBox);
  }

  // Shrink a [data-fit="min max"] element until no word is wider than its line,
  // it has at most data-lines lines, it stands inside its .fit-box, and the room
  // it shares (the square's side column) still holds everything in it. Only
  // layout boxes are compared: a transform does not change them, and a line of
  // text is measured by its line box, not by the glyphs that hang below it.
  const fitNode = (node, probe, floor) => {
    const [min0, max] = node.dataset.fit.split(" ").map(Number);
    const min = floor || min0;
    const maxLines = Number(node.dataset.lines || 99);
    const box = node.closest(".fit-box");
    const room = node.closest("[data-room]");
    let size = max, ok = false;
    for (; size >= min; size -= 2) {
      node.style.fontSize = size + "px";
      const cs = getComputedStyle(node);
      probe.style.font = cs.font; probe.style.letterSpacing = cs.letterSpacing;
      let widest = 0;
      for (const word of node.textContent.split(/\s+/).filter(Boolean)) { probe.textContent = word; widest = Math.max(widest, probe.getBoundingClientRect().width); }
      const lines = Math.round(node.offsetHeight / parseFloat(cs.lineHeight));
      const inBox = !box || node.offsetHeight <= box.clientHeight + 1;
      const inRoom = !room || room.lastElementChild.getBoundingClientRect().bottom <= room.getBoundingClientRect().bottom + 0.5;
      if (widest <= node.clientWidth + 0.5 && lines <= maxLines && inBox && inRoom) { ok = true; break; }
    }
    return { text: node.textContent.slice(0, 40), size: Math.max(size, min), ok };
  };
  const fit = () => {
    const probe = el("span");
    probe.style.cssText = "position:absolute;visibility:hidden;white-space:nowrap";
    body.appendChild(probe);
    // The names come first: they set the room left for the title.
    const others = [...stage.querySelectorAll("[data-fit]")].filter((node) => node !== title);
    const report = others.map((node) => fitNode(node, probe));
    if (shortTitle && shortTitle !== fullTitle && !fitNode(title, probe, landscape ? 60 : 72).ok) {
      setText(title, shortTitle);
    }
    report.unshift(fitNode(title, probe));
    probe.remove();
    return report;
  };

  window.bannerScale = scale;
  window.bannerReady = (async () => {
    await document.fonts.ready;
    await Promise.all(images);
    window.bannerFit = fit();
    return window.bannerFit;
  })();
})();

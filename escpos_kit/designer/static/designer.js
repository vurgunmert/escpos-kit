const STR = {
  tr: {
    title: "Fiş tasarımı", paper: "Kâğıt", open: "Aç", save: "Kaydet", print: "Yazdır",
    preview: "Baskı önizlemesi", previewHint: "Yazıcıya gidecek görüntünün aynısı.",
    dataTitle: "Sipariş verisi", saveData: "Veriyi indir", lang: "English",
    flow: "Akış", free: "Serbest", addFlow: "Akışa ekle", addFree: "Serbest alana ekle",
    text: "Metin", row: "Satır (sütunlar)", repeat: "Ürün satırları", image: "Görsel",
    qr: "QR", barcode: "Barkod", rule: "Ayraç", feed: "Boşluk",
    rect: "Kutu", ellipse: "Elips", line: "Çizgi", freeText: "Metin",
    props: "Özellikler", none: "Bir öğe seçin.",
    up: "Yukarı", down: "Aşağı", del: "Sil", band: "Bant",
    align: "Hiza", font: "Yazı tipi", size: "Boy", bold: "Kalın", underline: "Altı çizili",
    invert: "Ters", textLabel: "Metin", skip: "Boşsa atla",
    chars: "Karakter", weight: "Esneklik", over: "Liste alanı",
    src: "Dosya yolu", dither: "Görüntü", width: "Genişlik", height: "Yükseklik",
    symbol: "Barkod türü", stroke: "Çizgi kalınlığı", fill: "Dolu",
    x: "X", y: "Y", w: "En", h: "Boy",
    fitted: "Kâğıda sığdırıldı",
    fittedDetail: "Taşan öğe kâğıdın içine alındı. Bant, sığmayan öğeler için uzar.",
    bandResize: "Bant yüksekliği",
    confirmPrint: "Bu fiş yapılandırılmış yazıcıya gönderilsin mi?",
    printed: "Gönderildi", bytes: "bayt", via: "üzerinden",
    previewFail: "Önizleme hatası", badData: "Sipariş verisi geçerli JSON değil.",
    saved: "Tasarım indirildi.", sampleMissing: "Örnek tasarım bulunamadı.",
  },
  en: {
    title: "Receipt designer", paper: "Paper", open: "Open", save: "Save", print: "Print",
    preview: "Print preview", previewHint: "The same image the printer will receive.",
    dataTitle: "Order data", saveData: "Download data", lang: "Türkçe",
    flow: "Flow", free: "Free", addFlow: "Add to the flow", addFree: "Add on the free canvas",
    text: "Text", row: "Row (columns)", repeat: "Item rows", image: "Image",
    qr: "QR", barcode: "Barcode", rule: "Separator", feed: "Spacer",
    rect: "Box", ellipse: "Ellipse", line: "Line", freeText: "Text",
    props: "Properties", none: "Select an element.",
    up: "Up", down: "Down", del: "Delete", band: "Band",
    align: "Align", font: "Font", size: "Size", bold: "Bold", underline: "Underline",
    invert: "Invert", textLabel: "Text", skip: "Skip if empty",
    chars: "Characters", weight: "Flex", over: "List field",
    src: "File path", dither: "Picture", width: "Width", height: "Height",
    symbol: "Barcode type", stroke: "Stroke", fill: "Filled",
    x: "X", y: "Y", w: "Width", h: "Height",
    fitted: "Fitted to the paper",
    fittedDetail: "An element was pulled back onto the paper. The band grows to fit the rest.",
    bandResize: "Band height",
    confirmPrint: "Send this receipt to the configured printer?",
    printed: "Sent", bytes: "bytes", via: "via",
    previewFail: "Preview error", badData: "Order data is not valid JSON.",
    saved: "Design downloaded.", sampleMissing: "Sample design was not found.",
  },
}

let lang = "tr"
let design = null
let source = "sample"
let sel = { band: 0, block: 0, child: null }
let previewTimer = 0
let drag = null
let fitNotes = new Map()
let viewScale = 1

const $ = (id) => document.getElementById(id)
const t = (key) => STR[lang][key] || key
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]))

function paperWidth() {
  return design && design.paper === "58mm" ? 384 : 576
}

function uid() {
  return Math.random().toString(36).slice(2, 8)
}

document.addEventListener("DOMContentLoaded", async () => {
  $("lang").addEventListener("click", () => {
    lang = lang === "tr" ? "en" : "tr"
    document.documentElement.lang = lang
    applyStatic()
    renderTools()
    renderCanvas()
    renderInspector()
  })
  $("paper").addEventListener("change", () => {
    design.paper = $("paper").value
    renderAll()
    schedulePreview()
  })
  $("save").addEventListener("click", () => download("design.json", JSON.stringify(design, null, 2)))
  $("save-data").addEventListener("click", () => download("order.json", $("data").value))
  $("open").addEventListener("click", () => $("file").click())
  $("file").addEventListener("change", async () => {
    const file = $("file").files[0]
    if (!file) return
    design = JSON.parse(await file.text())
    source = "local"
    sel = { band: 0, block: 0, child: null }
    $("paper").value = design.paper || "80mm"
    renderAll()
    schedulePreview()
  })
  $("print").addEventListener("click", printDesign)
  $("data").addEventListener("input", schedulePreview)
  $("tools").addEventListener("click", (event) => {
    const button = event.target.closest("button")
    if (!button) return
    add(button.dataset.add)
  })
  $("stage").addEventListener("click", onStageClick)
  $("stage").addEventListener("pointerdown", onPointerDown)
  $("stage").addEventListener("dragstart", onDragStart)
  $("stage").addEventListener("dragover", (event) => {
    if (drag) event.preventDefault()
  })
  $("stage").addEventListener("drop", onDrop)
  $("inspector").addEventListener("input", onInspect)
  $("inspector").addEventListener("change", onInspect)
  $("inspector").addEventListener("click", onInspectClick)
  window.addEventListener("pointermove", onPointerMove)
  window.addEventListener("pointerup", onPointerUp)
  window.addEventListener("pointercancel", onPointerUp)
  if (window.ResizeObserver) {
    new ResizeObserver(() => {
      if (!design || drag) return
      const next = measureScale()
      if (Math.abs(next - viewScale) > 0.01) renderCanvas()
    }).observe($("stage"))
  }
  applyStatic()
  renderTools()
  await loadSample()
})

function applyStatic() {
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n)
  })
  $("lang").textContent = t("lang")
}

async function loadSample() {
  const response = await fetch("/api/sample")
  if (!response.ok) {
    design = blankDesign()
    source = "local"
    $("status").textContent = t("sampleMissing")
  } else {
    const sample = await response.json()
    design = sample.design
    $("data").value = JSON.stringify(sample.data, null, 2)
    source = "sample"
  }
  $("paper").value = design.paper || "80mm"
  renderAll()
  schedulePreview()
}

function blankDesign() {
  return {
    version: 1, name: "Fiş", paper: "80mm", cut: "partial", feed: 4,
    bands: [{ id: uid(), layout: "flow", blocks: [{ type: "text", text: "ÖRNEK KAFE", align: "center", bold: true, size: "large" }] }],
  }
}

function renderAll() {
  renderCanvas()
  renderInspector()
}

function renderTools() {
  const flow = ["text", "row", "repeat", "image", "qr", "barcode", "rule", "feed"]
  const free = ["freeText", "image", "qr", "barcode", "rect", "ellipse", "line"]
  $("tools").innerHTML = `
    <div class="group"><h2>${esc(t("addFlow"))}</h2>${flow.map((kind) => `<button type="button" data-add="flow:${kind}">${esc(t(kind))}</button>`).join("")}</div>
    <div class="group"><h2>${esc(t("addFree"))}</h2>${free.map((kind) => `<button type="button" data-add="free:${kind}">${esc(t(kind))}</button>`).join("")}</div>`
}

function measureScale() {
  const stage = $("stage")
  if (!stage) return 1
  const available = stage.clientWidth - 28
  const dots = paperWidth()
  if (available < 200 || available >= dots) return 1
  return available / dots
}

function renderCanvas() {
  if (!design) return
  fitAll()
  viewScale = measureScale()
  const width = paperWidth()
  const scale = viewScale
  $("stage").innerHTML = design.bands.map((band, bandIndex) => {
    const body = band.layout === "flow" ? `<div class="flow-pad">${flowBand(band, bandIndex)}</div>` : freeBand(band, bandIndex, width)
    const frameH = band.layout === "free" ? Math.ceil((band.height + 14) * scale) : 48
    return `<div class="band"><div class="band-head"><span>${esc(t(band.layout))} ${bandIndex + 1}</span><span>${band.layout === "free" ? band.height + " dot" : ""}</span></div><div class="zoom" data-scale="${scale}" style="width:${Math.round(width * scale)}px;height:${frameH}px"><div class="sheet" style="width:${width}px;transform:scale(${scale})">${body}</div></div></div>`
  }).join("")
  requestAnimationFrame(syncZoom)
}

function syncZoom() {
  document.querySelectorAll(".zoom").forEach((zoom) => {
    const sheet = zoom.querySelector(".sheet")
    const scale = Number(zoom.dataset.scale) || 1
    if (!sheet) return
    zoom.style.height = Math.ceil(sheet.offsetHeight * scale) + "px"
  })
}

function flowBand(band, bandIndex) {
  return band.blocks.map((block, blockIndex) => {
    const own = card(block, bandIndex, blockIndex)
    if (block.type !== "repeat") return own
    const children = block.blocks.map((child, childIndex) => card(child, bandIndex, blockIndex, childIndex)).join("")
    return own + children
  }).join("")
}

function card(block, bandIndex, blockIndex, child) {
  const selected = sel.band === bandIndex && sel.block === blockIndex && sel.child === (child ?? null)
  const label = summary(block)
  const attr = child == null ? "" : ` data-child="${child}"`
  return `<div class="card${selected ? " selected" : ""}" draggable="true" data-band="${bandIndex}" data-block="${blockIndex}"${attr}><small>${esc(block.type)}</small>${esc(label)}</div>`
}

function summary(block) {
  if (block.type === "text") return block.text
  if (block.type === "columns") return block.columns.map((column) => column.text).join(" | ")
  if (block.type === "repeat") return "{{" + block.over + "}}"
  if (block.type === "rule") return (block.char || "-") + (block.title ? " " + block.title : "")
  if (block.type === "image") return block.src || "image"
  if (block.type === "qr" || block.type === "barcode") return block.data
  if (block.type === "feed") return String(block.lines || 1)
  return block.type
}

function freeBand(band, bandIndex, width) {
  const selectedBand = sel.band === bandIndex && sel.block == null
  const elements = band.elements.map((element, index) => {
    const selected = sel.band === bandIndex && sel.block === index
    const note = fitNotes.get(bandIndex + ":" + index)
    return `<div class="element${selected ? " selected" : ""}${note ? " has-warn" : ""}" data-band="${bandIndex}" data-block="${index}" data-free="1" style="left:${element.x}px;top:${element.y}px;width:${element.w}px;height:${element.h}px">${esc(summary(element))}${note ? `<em class="flag">${esc(note)}</em>` : ""}<span class="handle" data-resize="1"></span></div>`
  }).join("")
  return `<div class="free${selectedBand ? " selected" : ""}" data-band="${bandIndex}" data-band-only="1" data-dots="${width}" style="width:${width}px;height:${band.height}px">${elements}</div><div class="band-resize" data-band-resize="1" data-band="${bandIndex}" title="${esc(t("bandResize"))}"></div>`
}

function onStageClick(event) {
  const node = event.target.closest("[data-band]")
  if (!node || node.dataset.free) return
  sel = {
    band: Number(node.dataset.band),
    block: node.dataset.bandOnly ? null : Number(node.dataset.block),
    child: node.dataset.child == null ? null : Number(node.dataset.child),
  }
  renderCanvas()
  renderInspector()
}

function onPointerDown(event) {
  const bandHandle = event.target.closest("[data-band-resize]")
  if (bandHandle) {
    const bandIndex = Number(bandHandle.dataset.band)
    const band = design.bands[bandIndex]
    const host = bandHandle.parentElement.querySelector(".free")
    sel = { band: bandIndex, block: null, child: null }
    drag = {
      mode: "band",
      x: event.clientX,
      y: event.clientY,
      oh: band.height,
      band,
      host,
      scale: dotScale(host),
      moved: false,
    }
    if (host.setPointerCapture) host.setPointerCapture(event.pointerId)
    event.preventDefault()
    renderInspector()
    return
  }
  const node = event.target.closest("[data-free]")
  if (!node) return
  sel = { band: Number(node.dataset.band), block: Number(node.dataset.block), child: null }
  document.querySelectorAll(".selected").forEach((item) => item.classList.remove("selected"))
  node.classList.add("selected")
  const element = selectedElement()
  const host = node.closest(".free")
  drag = {
    mode: event.target.closest("[data-resize]") ? "resize" : "move",
    x: event.clientX,
    y: event.clientY,
    ox: element.x,
    oy: element.y,
    ow: element.w,
    oh: element.h,
    element,
    node,
    host,
    scale: dotScale(host),
    moved: false,
  }
  if (node.setPointerCapture) node.setPointerCapture(event.pointerId)
  event.preventDefault()
  renderInspector()
}

// Screen pixels and paper dots differ once the canvas is scaled to the
// stage, or the browser is zoomed. The ratio is the free canvas as drawn.
function dotScale(node) {
  if (!node) return 1
  const rect = node.getBoundingClientRect()
  const dots = Number(node.dataset.dots) || paperWidth()
  if (rect.width < 1 || dots < 1) return 1
  return rect.width / dots
}

function pointerDots(event) {
  const scale = drag.scale > 0 ? drag.scale : 1
  return {
    dx: Math.round((event.clientX - drag.x) / scale),
    dy: Math.round((event.clientY - drag.y) / scale),
  }
}

function onPointerMove(event) {
  if (!drag || drag.mode === "card") return
  const { dx, dy } = pointerDots(event)
  if (!dx && !dy) return
  drag.moved = true
  const band = drag.band || design.bands[sel.band]
  const width = paperWidth()
  if (drag.mode === "band") {
    const content = contentBottom(band)
    band.height = clamp(drag.oh + dy, Math.max(8, content), 1200)
    paintFreeDrag(band)
    return
  }
  if (!drag.element) return
  if (drag.mode === "move") {
    drag.element.x = snapEdge(drag.ox + dx, 0, width - drag.element.w)
    drag.element.y = clamp(drag.oy + dy, 0, 1200 - drag.element.h)
  } else {
    const minH = drag.element.type === "line" ? 2 : 8
    let w = drag.ow + dx
    let h = drag.oh + dy
    const right = snapEdge(drag.element.x + Math.max(8, w), drag.element.x + 8, width)
    w = right - drag.element.x
    h = clamp(h, minH, Math.max(minH, 1200 - drag.element.y))
    if (drag.element.type === "qr") {
      const room = Math.max(1, Math.min(width - drag.element.x, 1200 - drag.element.y))
      const floor = Math.min(32, room)
      const side = clamp(Math.max(drag.ow + dx, drag.oh + dy), floor, room)
      w = side
      h = side
    }
    drag.element.w = w
    drag.element.h = h
  }
  band.height = Math.max(band.height, Math.min(1200, drag.element.y + drag.element.h))
  paintFreeDrag(band)
}

function paintFreeDrag(band) {
  if (drag.node) {
    drag.node.style.left = drag.element.x + "px"
    drag.node.style.top = drag.element.y + "px"
    drag.node.style.width = drag.element.w + "px"
    drag.node.style.height = drag.element.h + "px"
  }
  const host = drag.host
  if (host) host.style.height = band.height + "px"
  const wrap = host && host.closest(".band")
  if (wrap) {
    const label = wrap.querySelector(".band-head span:last-child")
    if (label) label.textContent = band.height + " dot"
  }
  const zoom = host && host.closest(".zoom")
  const sheet = host && host.parentElement
  if (zoom && sheet) {
    const scale = Number(zoom.dataset.scale) || 1
    zoom.style.height = Math.ceil(sheet.offsetHeight * scale) + "px"
  }
}

function onPointerUp() {
  if (!drag || drag.mode === "card") return
  const moved = drag.moved
  drag = null
  if (moved) {
    renderAll()
    schedulePreview()
  }
}

function onDragStart(event) {
  const node = event.target.closest(".card")
  if (!node) return
  drag = { mode: "card", band: Number(node.dataset.band), block: Number(node.dataset.block) }
}

function onDrop(event) {
  const node = event.target.closest(".card")
  if (!drag || drag.mode !== "card" || !node) return
  const toBand = Number(node.dataset.band)
  const to = Number(node.dataset.block)
  if (drag.band !== toBand) return
  const blocks = design.bands[drag.band].blocks
  const [item] = blocks.splice(drag.block, 1)
  blocks.splice(to, 0, item)
  sel = { band: drag.band, block: to, child: null }
  drag = null
  renderCanvas()
  schedulePreview()
}

function renderInspector() {
  const target = selectedObject()
  if (!target) {
    $("inspector").innerHTML = `<h2>${esc(t("props"))}</h2><p>${esc(t("none"))}</p>`
    return
  }
  const fields = fieldsFor(target)
  $("inspector").innerHTML = `<h2>${esc(t("props"))}</h2>${fields}<div class="row-actions">
    <button type="button" data-act="up">${esc(t("up"))}</button>
    <button type="button" data-act="down">${esc(t("down"))}</button>
    <button type="button" data-act="del">${esc(t("del"))}</button>
  </div>`
}

function fieldsFor(block) {
  const bits = []
  if ("text" in block && block.type !== "columns") bits.push(area("text", t("textLabel"), block.text))
  if (block.type === "repeat") bits.push(field("over", t("over"), block.over))
  if (block.type === "columns") {
    block.columns.forEach((column, index) => {
      bits.push(area(`column:${index}`, `${t("textLabel")} ${index + 1}`, column.text))
      bits.push(`<div class="field row"><span>${esc(t("align"))}</span>${select(`align:${index}`, column.align, ["left", "center", "right"])}</div>`)
      if (column.chars != null) bits.push(num(`chars:${index}`, t("chars"), column.chars, 1, 64))
      else bits.push(num(`weight:${index}`, t("weight"), column.weight || 1, 1, 20))
    })
  }
  if (block.type === "rule") {
    bits.push(field("char", t("rule"), block.char || "-"))
    bits.push(field("title", t("textLabel"), block.title || ""))
  }
  if ("align" in block && block.type !== "columns") bits.push(`<div class="field"><span>${esc(t("align"))}</span>${select("align", block.align || "left", ["left", "center", "right"])}</div>`)
  if ("font" in block || block.type === "text" || block.type === "columns") {
    bits.push(`<div class="field"><span>${esc(t("font"))}</span>${select("font", block.font || "a", ["a", "b"])}</div>`)
    bits.push(`<div class="field"><span>${esc(t("size"))}</span>${select("size", block.size || "normal", ["normal", "large", "wide", "tall"])}</div>`)
    bits.push(`<div class="checks">
      ${check("bold", t("bold"), block.bold)}${check("underline", t("underline"), block.underline)}${check("invert", t("invert"), block.invert)}
      ${block.skip_empty != null || block.type === "text" ? check("skip_empty", t("skip"), block.skip_empty) : ""}
    </div>`)
  }
  if (block.type === "image") {
    bits.push(field("src", t("src"), block.src || ""))
    bits.push(`<div class="field"><span>${esc(t("dither"))}</span>${select("dither", block.dither || "threshold", ["threshold", "floyd"])}</div>`)
    bits.push(`<div class="field"><span>${esc(t("image"))}</span><input type="file" data-key="upload" accept="image/*"></div>`)
  }
  if (block.type === "qr") bits.push(field("data", "QR", block.data || ""))
  if (block.type === "barcode") {
    bits.push(field("data", t("barcode"), block.data || ""))
    bits.push(`<div class="field"><span>${esc(t("symbol"))}</span>${select("symbology", block.symbology || "code128", ["code128", "code39", "ean13", "ean8"])}</div>`)
  }
  if (block.x != null) {
    bits.push(num("x", t("x"), block.x, 0, paperWidth()))
    bits.push(num("y", t("y"), block.y, 0, 1200))
    bits.push(num("w", t("w"), block.w, 1, paperWidth()))
    bits.push(num("h", t("h"), block.h, 1, 1200))
  }
  if (block.stroke != null) bits.push(num("stroke", t("stroke"), block.stroke, 1, 8))
  if ("fill" in block) bits.push(`<label class="field row"><input type="checkbox" data-key="fill"${block.fill ? " checked" : ""}> ${esc(t("fill"))}</label>`)
  if (block.layout === "free") bits.push(num("height", t("height"), block.height, 8, 1200))
  return bits.join("")
}

function field(key, label, value) {
  return `<label class="field"><span>${esc(label)}</span><input data-key="${esc(key)}" value="${esc(value)}"></label>`
}
function area(key, label, value) {
  return `<label class="field"><span>${esc(label)}</span><textarea data-key="${esc(key)}" rows="2">${esc(value)}</textarea></label>`
}
function num(key, label, value, min, max) {
  return `<label class="field"><span>${esc(label)}</span><input type="number" data-key="${esc(key)}" value="${Number(value)}" min="${min}" max="${max}"></label>`
}
function select(key, value, options) {
  return `<select data-key="${esc(key)}">${options.map((option) => `<option${option === value ? " selected" : ""}>${esc(option)}</option>`).join("")}</select>`
}
function check(key, label, value) {
  return `<label><input type="checkbox" data-key="${esc(key)}"${value ? " checked" : ""}> ${esc(label)}</label>`
}

function onInspect(event) {
  const input = event.target
  const key = input.dataset.key
  if (!key) return
  const target = selectedObject()
  if (!target) return
  if (key === "upload") {
    embedImage(input.files[0], target)
    return
  }
  if (key.startsWith("column:") || key.startsWith("align:") || key.startsWith("chars:") || key.startsWith("weight:")) {
    const [name, indexText] = key.split(":")
    const column = target.columns[Number(indexText)]
    if (name === "column") column.text = input.value
    else if (name === "align") column.align = input.value
    else column[name] = Number(input.value)
  } else if (input.type === "checkbox") {
    target[key] = input.checked
  } else if (input.type === "number") {
    target[key] = Number(input.value)
    renderCanvas()
    schedulePreview()
    if (document.body.contains(input) && String(target[key]) !== input.value) input.value = target[key]
    return
  } else {
    target[key] = input.value
  }
  renderCanvas()
  schedulePreview()
}

async function embedImage(file, target) {
  if (!file) return
  const dataUrl = await fileToData(file)
  const comma = dataUrl.indexOf(",")
  target.data = dataUrl.slice(comma + 1)
  delete target.src
  source = "local"
  schedulePreview()
}

function fileToData(file) {
  return new Promise((resolve) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.readAsDataURL(file)
  })
}

function onInspectClick(event) {
  const button = event.target.closest("button")
  if (!button || sel.block == null) return
  const band = design.bands[sel.band]
  const list = sel.child != null ? band.blocks[sel.block].blocks : (band.layout === "flow" ? band.blocks : band.elements)
  const index = sel.child != null ? sel.child : sel.block
  if (button.dataset.act === "del") {
    list.splice(index, 1)
    if (sel.child == null && !list.length) design.bands.splice(sel.band, 1)
    if (!design.bands.length) design.bands.push(blankDesign().bands[0])
    if (sel.child != null) sel.child = 0
    else sel.block = 0
  } else if (button.dataset.act === "up" && index > 0) {
    swap(list, index, index - 1)
    if (sel.child != null) sel.child -= 1
    else sel.block -= 1
  } else if (button.dataset.act === "down" && index < list.length - 1) {
    swap(list, index, index + 1)
    if (sel.child != null) sel.child += 1
    else sel.block += 1
  } else return
  renderAll()
  schedulePreview()
}

function swap(list, a, b) {
  const item = list[a]
  list[a] = list[b]
  list[b] = item
}

function add(spec) {
  const [mode, kind] = spec.split(":")
  if (mode === "flow") addFlow(kind)
  else addFree(kind === "freeText" ? "text" : kind)
  renderAll()
  schedulePreview()
}

function addFlow(kind) {
  let index = design.bands.findIndex((band, bandIndex) => band.layout === "flow" && (sel.band === bandIndex || bandIndex === design.bands.length - 1))
  if (design.bands[sel.band] && design.bands[sel.band].layout === "flow") index = sel.band
  else index = design.bands.findIndex((band) => band.layout === "flow")
  if (index < 0) {
    design.bands.push({ id: uid(), layout: "flow", blocks: [] })
    index = design.bands.length - 1
  }
  design.bands[index].blocks.push(flowBlock(kind))
  sel = { band: index, block: design.bands[index].blocks.length - 1, child: null }
}

function flowBlock(kind) {
  if (kind === "text") return { type: "text", text: "Yeni metin", align: "left", font: "a", size: "normal", bold: false, underline: false, invert: false }
  if (kind === "row") return { type: "columns", font: "a", size: "normal", bold: false, columns: [
    { text: "{{qty}}", chars: 3, align: "left" },
    { text: "{{name}}", weight: 1, align: "left" },
    { text: "{{price}}", chars: 8, align: "right" },
  ] }
  if (kind === "repeat") return { type: "repeat", over: "items", blocks: [
    { type: "columns", columns: [
      { text: "{{qty}}", chars: 3, align: "left" },
      { text: "{{name}}", weight: 1, align: "left" },
      { text: "{{price}}", chars: 8, align: "right" },
    ] },
    { type: "text", text: "    {{note}}", font: "b", skip_empty: true },
  ] }
  if (kind === "image") return { type: "image", src: "logo.png", width: "full", align: "center", dither: "threshold" }
  if (kind === "qr") return { type: "qr", data: "{{menu_url}}", width: 220, align: "center" }
  if (kind === "barcode") return { type: "barcode", data: "{{order}}", symbology: "code128", height: 120, align: "center" }
  if (kind === "rule") return { type: "rule", char: "-", title: "" }
  return { type: "feed", lines: 1 }
}

function addFree(kind) {
  let index = design.bands[sel.band] && design.bands[sel.band].layout === "free" ? sel.band : design.bands.findIndex((band) => band.layout === "free")
  if (index < 0) {
    design.bands.push({ id: uid(), layout: "free", height: 96, elements: [] })
    index = design.bands.length - 1
  }
  const band = design.bands[index]
  const element = freeElement(kind, band)
  band.elements.push(element)
  band.height = Math.max(band.height, Math.min(1200, element.y + element.h + 8))
  sel = { band: index, block: band.elements.length - 1, child: null }
}

function freeElement(kind, band) {
  const width = paperWidth()
  const maxW = Math.max(32, width - 16)
  const presets = {
    text: { w: Math.min(220, maxW), h: 36 },
    rect: { w: Math.min(180, maxW), h: 80 },
    ellipse: { w: 72, h: 72 },
    line: { w: Math.min(240, maxW), h: 4 },
    image: { w: Math.min(180, maxW), h: 80 },
    qr: { w: Math.min(112, maxW), h: Math.min(112, maxW) },
    barcode: { w: Math.min(240, maxW), h: 72 },
  }
  const size = presets[kind] || presets.text
  if (kind === "qr") {
    const side = Math.min(size.w, size.h, maxW)
    size.w = side
    size.h = side
  }
  const box = placeBox(band, size.w, size.h, width)
  if (kind === "text") return { type: "text", text: "Metin", align: "left", bold: false, size: "normal", ...box }
  if (kind === "rect") return { type: "rect", stroke: 2, fill: false, ...box }
  if (kind === "ellipse") return { type: "ellipse", stroke: 2, fill: false, ...box }
  if (kind === "line") return { type: "line", stroke: 2, ...box }
  if (kind === "image") return { type: "image", src: "logo.png", dither: "threshold", ...box }
  if (kind === "qr") return { type: "qr", data: "https://example.com/menu", ...box }
  return { type: "barcode", data: "ORNEK0042", symbology: "code128", ...box }
}

function placeBox(band, w, h, width) {
  const gap = 8
  const boxAt = (x, y) => ({ x, y, w, h })
  const hits = (box) => band.elements.some((element) => overlaps(box, element, gap))
  for (let y = 8; y + h <= 1200; y += 8) {
    for (let x = 8; x + w <= width; x += 8) {
      const box = boxAt(x, y)
      if (!hits(box)) return box
    }
  }
  const y = band.elements.reduce((max, element) => Math.max(max, element.y + element.h + gap), 8)
  return boxAt(8, clamp(y, 0, Math.max(0, 1200 - h)))
}

function overlaps(a, b, gap) {
  return a.x < b.x + b.w + gap && a.x + a.w + gap > b.x && a.y < b.y + b.h + gap && a.y + a.h + gap > b.y
}

function selectedObject() {
  if (!design) return null
  const band = design.bands[sel.band]
  if (!band) return null
  if (sel.block == null) return band
  const list = band.layout === "flow" ? band.blocks : band.elements
  const block = list[sel.block]
  if (sel.child != null && block && block.blocks) return block.blocks[sel.child] || null
  return block || null
}

function selectedElement() {
  const band = design.bands[sel.band]
  return band && band.elements ? band.elements[sel.block] : null
}

function fitAll() {
  fitNotes = new Map()
  design.bands.forEach((band, index) => {
    if (band.layout === "free") fitBand(band, index)
  })
}

function fitBand(band, bandIndex) {
  const width = paperWidth()
  let content = 8
  band.elements.forEach((element, index) => {
    let w = Math.round(Number(element.w))
    let h = Math.round(Number(element.h))
    let x = Math.round(Number(element.x))
    let y = Math.round(Number(element.y))
    if (!Number.isFinite(w) || w < 1) w = 1
    if (!Number.isFinite(h) || h < 1) h = 1
    if (!Number.isFinite(x)) x = 0
    if (!Number.isFinite(y)) y = 0
    let pulled = false
    if (w > width) {
      w = width
      pulled = true
    }
    if (x < 0) {
      x = 0
      pulled = true
    }
    if (x + w > width) {
      x = width - w
      pulled = true
    }
    if (y < 0) {
      y = 0
      pulled = true
    }
    if (y + h > 1200) {
      if (y >= 1200) {
        h = Math.min(h, 1200)
        y = 1200 - h
      }
      if (y + h > 1200) h = 1200 - y
      pulled = true
    }
    element.x = x
    element.y = y
    element.w = w
    element.h = h
    content = Math.max(content, y + h)
    if (pulled) fitNotes.set(bandIndex + ":" + index, t("fitted"))
  })
  let requested = Math.round(Number(band.height))
  if (!Number.isFinite(requested)) requested = content
  band.height = Math.max(clamp(requested, 8, 1200), Math.min(1200, content))
}

function contentBottom(band) {
  return band.elements.reduce((max, element) => Math.max(max, element.y + element.h), 8)
}

function snapEdge(value, min, max) {
  if (max < min) return min
  if (value < min + 4) return min
  if (value > max - 4) return max
  return Math.max(min, Math.min(max, value))
}

function clamp(value, min, max) {
  if (max < min) return min
  return Math.max(min, Math.min(max, value))
}

function schedulePreview() {
  clearTimeout(previewTimer)
  previewTimer = setTimeout(runPreview, 250)
}

async function runPreview() {
  let data = null
  const raw = $("data").value.trim()
  if (raw) {
    try {
      data = JSON.parse(raw)
    } catch (error) {
      $("preview").innerHTML = `<div class="error">${esc(t("badData"))}</div>`
      return
    }
  }
  const response = await fetch("/api/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ design, data, source }),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ error: response.statusText }))
    $("preview").innerHTML = `<div class="error">${esc(t("previewFail"))}: ${esc(payload.error || "")}</div>`
    return
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const serverNote = response.headers.get("X-Escpos-Warnings")
  const note = fitNotes.size ? t("fittedDetail") : serverNote || ""
  const banner = note ? `<p class="warn">${esc(note)}</p>` : ""
  $("preview").innerHTML = `${banner}<img alt="${esc(t("preview"))}" src="${url}">`
}

async function printDesign() {
  if (!window.confirm(t("confirmPrint"))) return
  let data = null
  try {
    data = $("data").value.trim() ? JSON.parse($("data").value) : null
  } catch (error) {
    $("status").textContent = t("badData")
    return
  }
  const response = await fetch("/api/print", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ design, data, source }),
  })
  const payload = await response.json()
  $("status").textContent = payload.ok ? `${t("printed")}: ${payload.bytes} ${t("bytes")} ${t("via")} ${payload.connection}` : payload.error
}

function download(name, text) {
  const link = document.createElement("a")
  link.href = URL.createObjectURL(new Blob([text], { type: "application/json" }))
  link.download = name
  link.click()
  $("status").textContent = t("saved")
}

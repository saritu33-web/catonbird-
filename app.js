let allNews = new Array();
let selectedCountry = "ALL";
let onlySaved = false;
let searchQuery = "";
let savedIds = JSON.parse(localStorage.getItem("catonbird_saved") || "[]");

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function loadNews() {
  try {
    const res = await fetch("./data/news.json?v=" + Date.now());
    const data = await res.json();
    allNews = Array.isArray(data.articles) ? data.articles : new Array();
    const dateLabel = data.updated_at || "Hoy";
    document.getElementById("subtitle").textContent = allNews.length + " noticias diarias de ciclismo de carretera masculino · " + dateLabel;
    document.getElementById("updatedText").textContent = "Actualizado · " + dateLabel;
    renderPills();
    renderCards();
  } catch (e) {
    const grid = document.getElementById("newsGrid");
    grid.innerHTML = "";
    grid.appendChild(el("div", "empty-state", "No se pudieron cargar las noticias. Revisa data/news.json."));
  }
}

function renderPills() {
  const counts = {};
  allNews.forEach(item => {
    const key = item.country_code + "|" + item.country;
    counts[key] = (counts[key] || 0) + 1;
  });
  const container = document.getElementById("countryPills");
  container.innerHTML = "";

  const allBtn = el("button", "pill" + (selectedCountry === "ALL" ? " active" : ""), "Todas (" + allNews.length + ")");
  allBtn.onclick = () => { selectedCountry = "ALL"; renderPills(); renderCards(); };
  container.appendChild(allBtn);

  Object.entries(counts).forEach(([key, count]) => {
    const parts = key.split("|");
    const code = parts.at(0);
    const name = parts.at(1);
    const btn = el("button", "pill" + (selectedCountry === name ? " active" : ""), code + " " + name + " (" + count + ")");
    btn.onclick = () => { selectedCountry = name; renderPills(); renderCards(); };
    container.appendChild(btn);
  });
}

function toggleSave(id) {
  savedIds = savedIds.includes(id) ? savedIds.filter(x => x !== id) : savedIds.concat(id);
  localStorage.setItem("catonbird_saved", JSON.stringify(savedIds));
  renderCards();
}

function openModal(a) {
  document.getElementById("modalCountry").textContent = a.country_code + " " + a.country;
  document.getElementById("modalCategory").textContent = a.category;
  document.getElementById("modalTitle").textContent = a.title;
  document.getElementById("modalBody").textContent = a.full_text || a.summary;
  document.getElementById("modalSource").textContent = "Fuente: " + a.source;
  document.getElementById("modalLink").href = a.url || "#";
  document.getElementById("modalBackdrop").classList.add("open");
}

function renderCards() {
  document.getElementById("savedCount").textContent = savedIds.length;
  const grid = document.getElementById("newsGrid");
  const q = searchQuery.toLowerCase();

  const filtered = allNews.filter(item => {
    const mc = selectedCountry === "ALL" || item.country === selectedCountry;
    const ms = !onlySaved || savedIds.includes(item.id);
    const mq = !q || item.title.toLowerCase().includes(q) || item.summary.toLowerCase().includes(q) || item.category.toLowerCase().includes(q) || item.source.toLowerCase().includes(q);
    return mc && ms && mq;
  });

  grid.innerHTML = "";
  if (!filtered.length) {
    grid.appendChild(el("div", "empty-state", "No hay noticias que coincidan con tu búsqueda."));
    return;
  }

  filtered.forEach(a => {
    const isSaved = savedIds.includes(a.id);
    const card = el("article", "card");
    const topWrap = el("div");
    const cardTop = el("div", "card-top");
    cardTop.appendChild(el("span", "country-badge", a.country_code + " " + a.country));

    const bmBtn = el("button", "bookmark-btn" + (isSaved ? " saved" : ""), isSaved ? "★" : "☆");
    bmBtn.onclick = () => toggleSave(a.id);
    cardTop.appendChild(bmBtn);

    topWrap.appendChild(cardTop);
    topWrap.appendChild(el("div", "category", a.category));
    topWrap.appendChild(el("h2", "card-title", a.title));
    topWrap.appendChild(el("p", "card-summary", a.summary));

    const footer = el("div", "card-footer");
    footer.appendChild(el("span", "source", a.source));
    const readBtn = el("button", "read-more", "Leer más →");
    readBtn.onclick = () => openModal(a);
    footer.appendChild(readBtn);

    card.appendChild(topWrap);
    card.appendChild(footer);
    grid.appendChild(card);
  });
}

document.getElementById("searchInput").addEventListener("input", e => { searchQuery = e.target.value; renderCards(); });
document.getElementById("toggleSaved").addEventListener("click", e => { onlySaved = !onlySaved; e.currentTarget.classList.toggle("active", onlySaved); renderCards(); });
document.getElementById("closeModal").onclick = () => document.getElementById("modalBackdrop").classList.remove("open");
document.getElementById("modalBackdrop").onclick = e => { if (e.target.id === "modalBackdrop") e.currentTarget.classList.remove("open"); };
loadNews();

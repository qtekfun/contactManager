const state = {
	files: [],
	sessionId: null,
	currentPair: null,
	stats: null,
};

const els = {
	viewImport: document.getElementById("view-import"),
	viewReview: document.getElementById("view-review"),
	viewExport: document.getElementById("view-export"),
	dropzone: document.getElementById("dropzone"),
	fileInput: document.getElementById("file-input"),
	fileList: document.getElementById("file-list"),
	startBtn: document.getElementById("start-btn"),
	importStatus: document.getElementById("import-status"),
	progressText: document.getElementById("progress-text"),
	progressFill: document.getElementById("progress-fill"),
	scoreBadge: document.getElementById("score-badge"),
	contactA: document.getElementById("contact-a"),
	contactB: document.getElementById("contact-b"),
	reviewStatus: document.getElementById("review-status"),
	summary: document.getElementById("summary"),
	downloadBtn: document.getElementById("download-btn"),
	logBtn: document.getElementById("log-btn"),
	logViewer: document.getElementById("log-viewer"),
	exportStatus: document.getElementById("export-status"),
};

function switchView(name) {
	[els.viewImport, els.viewReview, els.viewExport].forEach((v) => v.classList.remove("active"));
	if (name === "import") els.viewImport.classList.add("active");
	if (name === "review") els.viewReview.classList.add("active");
	if (name === "export") els.viewExport.classList.add("active");
}

function formatFields(contact) {
	const fields = [
		["Name", contact.full_name?.map((x) => x.value) || []],
		["Phones", contact.phones?.map((x) => x.value) || []],
		["Emails", contact.emails?.map((x) => x.value) || []],
		["Org", contact.org?.map((x) => x.value) || []],
		["Note", contact.note?.map((x) => x.value) || []],
		["Photo", contact.photo_url?.map((x) => x.value) || []],
	];

	return fields
		.map(([label, values]) => {
			const text = values.length ? values.join(" | ") : "-";
			return `<div class="row"><span>${label}</span><strong>${escapeHtml(text)}</strong></div>`;
		})
		.join("");
}

function escapeHtml(text) {
	return text
		.replaceAll("&", "&amp;")
		.replaceAll("<", "&lt;")
		.replaceAll(">", "&gt;")
		.replaceAll('"', "&quot;")
		.replaceAll("'", "&#039;");
}

function updateProgress(progress, score) {
	const reviewed = progress?.reviewed ?? 0;
	const total = progress?.total ?? 0;
	els.progressText.textContent = `${reviewed} of ${total} reviewed`;

	const pct = total > 0 ? Math.min(100, Math.round((reviewed / total) * 100)) : 0;
	els.progressFill.style.width = `${pct}%`;

	if (typeof score === "number") {
		els.scoreBadge.textContent = `Score: ${score.toFixed(2)}`;
		els.scoreBadge.classList.remove("amber", "green");
		els.scoreBadge.classList.add(score >= 0.9 ? "green" : "amber");
	}
}

function renderPair(pair, progress) {
	state.currentPair = pair;
	els.contactA.innerHTML = formatFields(pair.contact_a);
	els.contactB.innerHTML = formatFields(pair.contact_b);
	updateProgress(progress, pair.score);
}

function setFiles(files) {
	state.files = files;
	els.fileList.innerHTML = files.map((f) => `<li>${escapeHtml(f.name)}</li>`).join("");
	els.startBtn.disabled = files.length === 0;
}

async function fetchNextReviewPair() {
	const response = await fetch(`/api/review/${state.sessionId}`);
	if (response.status === 204) {
		switchView("export");
		await refreshStatus();
		renderSummary();
		return;
	}
	if (!response.ok) {
		throw new Error("Failed to fetch review pair.");
	}
	const data = await response.json();
	renderPair(data.pair, data.progress);
}

async function refreshStatus() {
	const response = await fetch(`/api/status/${state.sessionId}`);
	if (!response.ok) {
		throw new Error("Failed to get status.");
	}
	state.stats = await response.json();
}

function renderSummary() {
	const s = state.stats || {};
	els.summary.innerHTML = `
		<div class="row"><span>Total contacts after processing</span><strong>${s.total ?? 0}</strong></div>
		<div class="row"><span>Auto merges</span><strong>${s.auto_merged ?? 0}</strong></div>
		<div class="row"><span>Manual merges</span><strong>${s.manual_merged ?? 0}</strong></div>
		<div class="row"><span>Pending review</span><strong>${s.pending_review ?? 0}</strong></div>
	`;
}

async function startImport() {
	if (!state.files.length) return;
	els.importStatus.textContent = "Importing and analyzing contacts...";
	els.startBtn.disabled = true;

	const form = new FormData();
	state.files.forEach((file) => form.append("files", file));

	try {
		const response = await fetch("/api/import", { method: "POST", body: form });
		if (!response.ok) {
			throw new Error("Import failed.");
		}
		const data = await response.json();
		state.sessionId = data.session_id;
		state.stats = data.stats;
		els.importStatus.textContent = "Import complete.";

		if ((data.stats?.pending_review ?? 0) > 0) {
			switchView("review");
			await fetchNextReviewPair();
		} else {
			switchView("export");
			renderSummary();
		}
	} catch (err) {
		els.importStatus.textContent = String(err.message || err);
	} finally {
		els.startBtn.disabled = false;
	}
}

async function sendDecision(action) {
	if (!state.currentPair || !state.sessionId) return;
	els.reviewStatus.textContent = "Applying decision...";

	try {
		const response = await fetch(`/api/review/${state.sessionId}/decision`, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ pair_id: state.currentPair.pair_id, action }),
		});
		if (!response.ok) {
			throw new Error("Decision request failed.");
		}

		await refreshStatus();
		if ((state.stats?.pending_review ?? 0) > 0) {
			await fetchNextReviewPair();
			els.reviewStatus.textContent = "Decision applied.";
		} else {
			switchView("export");
			renderSummary();
			els.reviewStatus.textContent = "Review complete.";
		}
	} catch (err) {
		els.reviewStatus.textContent = String(err.message || err);
	}
}

async function downloadExport() {
	if (!state.sessionId) return;
	els.exportStatus.textContent = "Generating export...";
	try {
		const response = await fetch(`/api/export/${state.sessionId}`, { method: "POST" });
		if (!response.ok) {
			throw new Error("Export failed.");
		}
		const blob = await response.blob();
		const link = document.createElement("a");
		const url = URL.createObjectURL(blob);
		link.href = url;
		link.download = "contacts_clean.vcf";
		document.body.appendChild(link);
		link.click();
		link.remove();
		URL.revokeObjectURL(url);
		els.exportStatus.textContent = "Download started.";
	} catch (err) {
		els.exportStatus.textContent = String(err.message || err);
	}
}

async function toggleLog() {
	if (!state.sessionId) return;
	if (!els.logViewer.classList.contains("hidden")) {
		els.logViewer.classList.add("hidden");
		return;
	}

	const response = await fetch(`/api/log/${state.sessionId}`);
	if (!response.ok) {
		els.exportStatus.textContent = "Could not load merge log.";
		return;
	}
	const data = await response.json();
	els.logViewer.textContent = JSON.stringify(data, null, 2);
	els.logViewer.classList.remove("hidden");
}

function bindEvents() {
	els.dropzone.addEventListener("dragover", (ev) => {
		ev.preventDefault();
		els.dropzone.classList.add("dragging");
	});

	els.dropzone.addEventListener("dragleave", () => {
		els.dropzone.classList.remove("dragging");
	});

	els.dropzone.addEventListener("drop", (ev) => {
		ev.preventDefault();
		els.dropzone.classList.remove("dragging");
		setFiles(Array.from(ev.dataTransfer.files).filter((f) => f.name.toLowerCase().endsWith(".vcf")));
	});

	els.fileInput.addEventListener("change", () => {
		setFiles(Array.from(els.fileInput.files || []));
	});

	els.startBtn.addEventListener("click", startImport);

	document.querySelectorAll("button[data-action]").forEach((btn) => {
		btn.addEventListener("click", () => sendDecision(btn.dataset.action));
	});

	els.downloadBtn.addEventListener("click", downloadExport);
	els.logBtn.addEventListener("click", toggleLog);
}

bindEvents();

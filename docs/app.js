// Deskriptor Animasi, versi web. Alurnya sama dengan deskripsi.py; prompt & skema dibaca dari
// prompts.json (diekspor dari deskripsi.py lewat tools/ekspor_prompt.py), jadi keduanya tidak bisa
// berbeda isi.

const WEBLLM_URL = "https://esm.run/@mlc-ai/web-llm";
const KUNCI_KAMUS = "deskriptor-animasi:kamus";

let P = null;            // isi prompts.json
let webllm = null;       // modul WebLLM (dimuat saat dibutuhkan)
let mesinWebLLM = null;  // { id, engine }
let sedangJalan = false;

const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------------------
// Log & tampilan progres
// ---------------------------------------------------------------------------

function log(teks, jenis = "") {
  const el = document.createElement("div");
  el.textContent = teks;
  if (jenis) el.className = jenis;
  $("log").append(el);
  $("log").scrollTop = $("log").scrollHeight;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---------------------------------------------------------------------------
// Pemanggilan model: Ollama atau WebLLM, dengan validasi & percobaan ulang
// ---------------------------------------------------------------------------

class GagalModel extends Error {}

async function panggilOllama(system, user, skema, suhu) {
  const host = $("ollama-host").value.trim().replace(/\/+$/, "");
  const model = $("ollama-model").value.trim();
  let resp;
  try {
    resp = await fetch(`${host}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model, stream: false, format: skema,
        options: { temperature: suhu, num_ctx: 8192 },
        messages: [{ role: "system", content: system }, { role: "user", content: user }],
      }),
    });
  } catch (e) {
    throw new GagalModel(
      `Tidak bisa terhubung ke Ollama di ${host}. Pastikan Ollama berjalan dan OLLAMA_ORIGINS ` +
      `sudah diatur (lihat petunjuk di bagian Mesin), lalu Ollama dibuka ulang.`);
  }
  const body = await resp.text();
  if (!resp.ok) {
    if (resp.status === 404 && body.includes("not found")) {
      throw new GagalModel(`Model '${model}' belum diunduh. Jalankan dulu: ollama pull ${model}`);
    }
    throw new GagalModel(`Ollama error ${resp.status}: ${body}`);
  }
  return JSON.parse(body).message?.content ?? "";
}

async function siapkanWebLLM() {
  const id = $("webllm-model").value;
  if (mesinWebLLM?.id === id) return mesinWebLLM.engine;
  if (!navigator.gpu || !(await navigator.gpu.requestAdapter())) {
    throw new GagalModel("Browser ini tidak mendukung WebGPU. Pakai Chrome atau Edge versi terbaru " +
      "di komputer dengan GPU, atau pilih mesin Ollama.");
  }
  log(`Memuat model ${id} ke browser (unduhan pertama bisa beberapa menit, berikutnya dari cache)...`);
  webllm = webllm || await import(WEBLLM_URL);
  let terakhir = 0;
  const engine = await webllm.CreateMLCEngine(id, {
    initProgressCallback: (r) => {
      const now = Date.now();
      $("status").textContent = r.text;
      if (now - terakhir > 4000) { log(`   ${r.text}`, "redup"); terakhir = now; }
    },
  });
  mesinWebLLM = { id, engine };
  log("Model siap.");
  return engine;
}

async function panggilWebLLM(system, user, skema, suhu) {
  const engine = await siapkanWebLLM();
  const r = await engine.chat.completions.create({
    messages: [
      // WebLLM perlu diberi tahu eksplisit untuk menjawab dalam JSON
      { role: "system", content: system + "\nJawab hanya dengan JSON yang sesuai skema." },
      { role: "user", content: user },
    ],
    response_format: { type: "json_object", schema: JSON.stringify(skema) },
    temperature: suhu,
    max_tokens: 3000,
  });
  return r.choices[0].message.content ?? "";
}

async function panggilModel(system, user, skema, suhu = 0.3, percobaan = 3) {
  const fn = mesinTerpilih() === "webllm" ? panggilWebLLM : panggilOllama;
  let galat = null;
  for (let i = 0; i < percobaan; i++) {
    const isi = await fn(system, user, skema, suhu);  // GagalModel langsung dilempar ke atas
    try {
      const hasil = JSON.parse(isi);
      const kurang = (skema.required || []).filter((k) => !(k in hasil));
      if (kurang.length) throw new Error(`field hilang: ${kurang.join(", ")}`);
      return hasil;
    } catch (e) {
      galat = e;
      log(`   ! jawaban model tidak valid (${e.message}), mencoba lagi (${i + 1}/${percobaan})...`, "peringatan");
    }
  }
  throw new GagalModel(`Gagal setelah ${percobaan} percobaan: ${galat?.message}`);
}

// ---------------------------------------------------------------------------
// Alur (sama dengan deskripsi.py)
// ---------------------------------------------------------------------------

function potongScript(teks, maks) {
  const paragraf = teks.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  const potongan = [];
  let sekarang = "";
  for (const p of paragraf) {
    if (sekarang && sekarang.length + p.length > maks) { potongan.push(sekarang); sekarang = p; }
    else sekarang = sekarang ? `${sekarang}\n\n${p}` : p;
  }
  if (sekarang) potongan.push(sekarang);
  return potongan;
}

const normalisasiAksi = (a) => a.trim().toLowerCase().replace(/\s+/g, " ");
const rapikan = (t) => t.toLowerCase().replace(/[^\p{L}\p{N}_\s]/gu, " ").split(/\s+/).filter(Boolean).join(" ");
const kapital = (n) => n.split(" ").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");

function saringBeat(beats, teksScript) {
  const teksNorm = rapikan(teksScript);
  const lolos = [];
  for (const b of beats) {
    const kutipan = rapikan(b.kutipan);
    if (!kutipan || !teksNorm.includes(kutipan)) {
      log(`   ! beat dibuang (tidak ada di script): ${b.karakter} - ${b.aksi_dasar} / "${b.kutipan}"`, "peringatan");
      continue;
    }
    const nama = b.karakter.trim();
    const karakter = nama === nama.toLowerCase() ? kapital(nama) : nama;
    // model kecil kadang menggabung beberapa aksi ("berhenti, menoleh, tersenyum"): pecah
    const aksiList = b.aksi_dasar.split(/,|;|\blalu\b|\bkemudian\b|\bdan\b/).map((a) => a.trim()).filter(Boolean);
    for (const aksi of aksiList.length ? aksiList : [b.aksi_dasar]) lolos.push({ ...b, karakter, aksi_dasar: aksi });
  }
  return lolos;
}

function teksLatar(l) {
  const baris = [`- Lokasi: ${l.lokasi}`, `- Waktu: ${l.waktu}`, `- Suasana: ${l.suasana_dan_genre}`, "- Tokoh:"];
  for (const t of l.tokoh) baris.push(`  - ${t.sebutan}: ${t.keadaan_umum}`);
  if (l.istilah_penting.length) {
    baris.push("- Arti istilah:");
    for (const x of l.istilah_penting) baris.push(`  - "${x.asli}" = ${x.arti}`);
  }
  return "Latar adegan:\n" + baris.join("\n");
}

const blokScript = (judul, isi) => `${judul}:\n"""\n${isi}\n"""`;

async function cekBeats(beats, latar) {
  const lolos = [];
  const dilihat = new Set();
  const dikenal = Object.fromEntries(latar.tokoh.map((t) => [t.sebutan.toLowerCase(), t.sebutan]));
  for (let i = 0; i < beats.length; i++) {
    let b = beats[i];
    const kunci = JSON.stringify([b.karakter, normalisasiAksi(b.aksi_dasar), b.kutipan]);
    if (dilihat.has(kunci)) continue;
    dilihat.add(kunci);
    status(`Cek beat ${i + 1}/${beats.length}: ${b.karakter} - ${b.aksi_dasar}`);
    const user = teksLatar(latar) + "\n\n" + blokScript("Cuplikan cerita", b._paragraf) + "\n\n" +
      `Beat yang diperiksa:\nTokoh: ${b.karakter}\nAksi: ${b.aksi_dasar}\n` +
      `Kutipan script: "${b.kutipan}"\nKonteks: ${b.konteks}`;
    const h = await panggilModel(P.prompt.cek, user, P.skema.cek, 0.0);
    if (h.aksi_fisik_terlihat) {
      const pelaku = dikenal[h.pelaku_sebenarnya.trim().toLowerCase()];
      if (pelaku && pelaku !== b.karakter) {
        log(`   ~ pelaku dibetulkan: "${b.kutipan}" ${b.karakter} -> ${pelaku}`, "redup");
        b = { ...b, karakter: pelaku };
      }
      lolos.push(b);
    } else {
      log(`   ! beat dibuang (bukan gerakan tubuh): "${b.kutipan}" — ${h.alasan}`, "peringatan");
    }
  }
  return lolos;
}

function muatKamus() {
  try { return JSON.parse(localStorage.getItem(KUNCI_KAMUS)) || {}; } catch { return {}; }
}
function simpanKamus(k) { localStorage.setItem(KUNCI_KAMUS, JSON.stringify(k)); perbaruiInfoKamus(); }

function status(teks) { $("status").textContent = teks; log(teks); }

async function proses(teks, cek) {
  const kamus = muatKamus();

  status("[0/3] Membaca latar adegan...");
  const latar = await panggilModel(P.prompt.latar, blokScript("Script", teks.slice(0, 6000)), P.skema.latar, 0.1);
  log(`      -> ${latar.lokasi} | tokoh: ${latar.tokoh.map((t) => t.sebutan).join(", ")}`);

  let beats = [];
  const potongan = potongScript(teks, P.maks_karakter_potongan);
  for (let i = 0; i < potongan.length; i++) {
    status(`[1/3] Memecah script jadi beat (${i + 1}/${potongan.length})...`);
    const user = teksLatar(latar) + "\n\n" + blokScript("Script", potongan[i]);
    const h = await panggilModel(P.prompt.ekstraksi, user, P.skema.ekstraksi, 0.1);
    beats.push(...saringBeat(h.beats, potongan[i]).map((b) => ({ ...b, _paragraf: potongan[i] })));
  }
  log(`      -> ${beats.length} beat ditemukan`);
  if (cek) {
    beats = await cekBeats(beats, latar);
    log(`      -> ${beats.length} beat lolos pengecekan`);
  }
  if (!beats.length) throw new GagalModel("Tidak ada beat yang ditemukan. Coba tulis aksi fisiknya lebih jelas.");

  const unik = [...new Set(beats.map((b) => normalisasiAksi(b.aksi_dasar)))].sort();
  const baru = unik.filter((a) => !(a in kamus));
  for (let i = 0; i < baru.length; i++) {
    status(`[2/3] Mendefinisikan aksi '${baru[i]}' (${i + 1}/${baru.length})...`);
    const h = await panggilModel(P.prompt.kamus, `Aksi: ${baru[i]}`, P.skema.kamus);
    h.aksi = baru[i];
    kamus[baru[i]] = h;
    simpanKamus(kamus);
  }
  if (!baru.length) log("[2/3] Semua aksi sudah ada di kamus, dilewati.");

  const hasilBeats = [];
  const terakhir = {};
  for (let i = 0; i < beats.length; i++) {
    const b = beats[i];
    const aksi = normalisasiAksi(b.aksi_dasar);
    status(`[3/3] Detail beat ${i + 1}/${beats.length}: ${b.karakter} - ${aksi}`);
    const user = teksLatar(latar) + "\n\n" + blokScript("Cuplikan cerita", b._paragraf) + "\n\n" +
      `Definisi standar aksi '${aksi}':\n${JSON.stringify(kamus[aksi])}\n\n` +
      `Aksi sebelumnya oleh ${b.karakter}: ${terakhir[b.karakter] ?? "awal adegan"}\n\n` +
      `Beat sekarang:\n- Karakter: ${b.karakter}\n- Kutipan script: ${b.kutipan}\n- Konteks: ${b.konteks}`;
    const detail = await panggilModel(P.prompt.beat, user, P.skema.beat);
    const { _paragraf, ...bersih } = b;
    hasilBeats.push({ urutan: i + 1, ...bersih, aksi_dasar: aksi, ...detail });
    terakhir[b.karakter] = `${aksi} (${b.konteks})`;
    tampilkan({ latar, beats: hasilBeats, kamus_aksi: pilihKamus(kamus, unik) }, false);
  }

  return {
    model: mesinTerpilih() === "webllm" ? $("webllm-model").value : $("ollama-model").value,
    dibuat: new Date().toISOString().slice(0, 19).replace("T", " "),
    latar, beats: hasilBeats, kamus_aksi: pilihKamus(kamus, unik),
  };
}

const pilihKamus = (kamus, unik) => Object.fromEntries(unik.map((a) => [a, kamus[a]]));

// ---------------------------------------------------------------------------
// Output: HTML di halaman, Markdown & JSON untuk diunduh
// ---------------------------------------------------------------------------

function keMarkdown(h) {
  const md = ["# Deskripsi Animasi", ""];
  if (h.latar) md.push("## Latar Adegan", "", teksLatar(h.latar).split("\n").slice(1).join("\n"), "");
  md.push("## Urutan Beat");
  for (const b of h.beats) {
    md.push("", `### ${b.urutan}. ${b.karakter} — ${b.aksi_dasar}`, `> "${b.kutipan}"`, "",
      b.deskripsi_kontekstual, "",
      `- **Emosi:** ${b.emosi}`, `- **Ekspresi wajah:** ${b.ekspresi_wajah}`,
      `- **Tempo / durasi:** ${b.tempo}, ±${b.durasi_detik} detik`,
      `- **Pose awal:** ${b.pose_awal}`, `- **Pose akhir:** ${b.pose_akhir}`,
      `- **Transisi:** ${b.transisi_dari_sebelumnya}`);
    if (b.objek_terlibat.length) md.push(`- **Objek:** ${b.objek_terlibat.join(", ")}`);
    if (b.beda_dari_gerakan_standar.length) {
      md.push("- **Beda dari gerakan standar:**", ...b.beda_dari_gerakan_standar.map((x) => `  - ${x}`));
    }
  }
  md.push("", "## Kamus Aksi Dasar");
  for (const [aksi, k] of Object.entries(h.kamus_aksi)) {
    md.push("", `### ${aksi}`, `**${aksi}** = ${k.definisi}`, "",
      `*Kategori:* ${k.kategori} · *Berulang:* ${k.berulang_siklus ? "ya" : "tidak"} · *Durasi umum:* ±${k.durasi_umum_detik} detik`,
      "", "**Bagian tubuh:**", ...k.bagian_tubuh.map((x) => `- *${x.bagian}*: ${x.gerakan}`),
      "", "**Fase gerak:**", ...k.fase.map((x) => `1. *${x.nama}* (${x.porsi_durasi_persen}%): ${x.deskripsi}`));
    if (k.kesalahan_umum_animasi.length) {
      md.push("", "**Kesalahan umum saat menganimasikan:**", ...k.kesalahan_umum_animasi.map((x) => `- ${x}`));
    }
  }
  return md.join("\n") + "\n";
}

function tampilkan(h, selesai = true) {
  const l = h.latar;
  let html = `<h2>Latar adegan</h2><div class="kartu latar"><dl>
    <dt>Lokasi</dt><dd>${esc(l.lokasi)}</dd><dt>Waktu</dt><dd>${esc(l.waktu)}</dd>
    <dt>Suasana</dt><dd>${esc(l.suasana_dan_genre)}</dd>
    <dt>Tokoh</dt><dd>${l.tokoh.map((t) => `<b>${esc(t.sebutan)}</b>: ${esc(t.keadaan_umum)}`).join("<br>")}</dd>
    ${l.istilah_penting.length ? `<dt>Istilah</dt><dd>${l.istilah_penting.map((x) => `“${esc(x.asli)}” = ${esc(x.arti)}`).join("<br>")}</dd>` : ""}
  </dl></div>`;

  html += `<h2>Urutan beat <span class="jumlah">${h.beats.length}${selesai ? "" : " (berjalan...)"}</span></h2>`;
  for (const b of h.beats) {
    html += `<article class="kartu beat">
      <header><span class="no">${b.urutan}</span><b>${esc(b.karakter)}</b> — ${esc(b.aksi_dasar)}
        <span class="tempo">${esc(b.tempo)} · ±${esc(b.durasi_detik)} dtk</span></header>
      <blockquote>“${esc(b.kutipan)}”</blockquote>
      <p>${esc(b.deskripsi_kontekstual)}</p>
      <dl>
        <dt>Emosi</dt><dd>${esc(b.emosi)}</dd><dt>Ekspresi wajah</dt><dd>${esc(b.ekspresi_wajah)}</dd>
        <dt>Pose awal</dt><dd>${esc(b.pose_awal)}</dd><dt>Pose akhir</dt><dd>${esc(b.pose_akhir)}</dd>
        <dt>Transisi</dt><dd>${esc(b.transisi_dari_sebelumnya)}</dd>
        ${b.objek_terlibat.length ? `<dt>Objek</dt><dd>${esc(b.objek_terlibat.join(", "))}</dd>` : ""}
      </dl>
      ${b.beda_dari_gerakan_standar.length ? `<div class="beda"><b>Beda dari gerakan standar</b><ul>${b.beda_dari_gerakan_standar.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
    </article>`;
  }

  if (selesai) {
    html += `<h2>Kamus aksi dasar</h2>`;
    for (const [aksi, k] of Object.entries(h.kamus_aksi)) {
      html += `<details class="kartu kamus"><summary><b>${esc(aksi)}</b>
          <span class="redup">${esc(k.kategori)} · ${k.berulang_siklus ? "berulang" : "sekali"} · ±${esc(k.durasi_umum_detik)} dtk</span></summary>
        <p><b>${esc(aksi)}</b> = ${esc(k.definisi)}</p>
        <h4>Bagian tubuh</h4><ul>${k.bagian_tubuh.map((x) => `<li><i>${esc(x.bagian)}</i>: ${esc(x.gerakan)}</li>`).join("")}</ul>
        <h4>Fase gerak</h4><ol>${k.fase.map((x) => `<li><i>${esc(x.nama)}</i> (${esc(x.porsi_durasi_persen)}%): ${esc(x.deskripsi)}</li>`).join("")}</ol>
        ${k.kesalahan_umum_animasi.length ? `<h4>Kesalahan umum</h4><ul>${k.kesalahan_umum_animasi.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      </details>`;
    }
  }
  $("hasil").innerHTML = html;
}

function unduh(nama, isi, tipe) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([isi], { type: tipe }));
  a.download = nama;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---------------------------------------------------------------------------
// UI
// ---------------------------------------------------------------------------

const mesinTerpilih = () => document.querySelector('input[name="mesin"]:checked').value;

function perbaruiMesin() {
  const m = mesinTerpilih();
  $("panel-webllm").hidden = m !== "webllm";
  $("panel-ollama").hidden = m !== "ollama";
  localStorage.setItem("deskriptor-animasi:mesin", m);
}

function perbaruiInfoKamus() {
  const n = Object.keys(muatKamus()).length;
  $("info-kamus").textContent = `${n} aksi tersimpan di kamus browser ini`;
}

async function jalankan() {
  if (sedangJalan) return;
  const teks = $("script").value.trim();
  if (!teks) { alert("Tempel script cerita dulu."); return; }
  sedangJalan = true;
  $("tombol-proses").disabled = true;
  $("unduhan").hidden = true;
  $("log").textContent = "";
  $("hasil").innerHTML = "";
  const mulai = Date.now();
  try {
    const hasil = await proses(teks, $("pakai-cek").checked);
    tampilkan(hasil);
    window.hasilTerakhir = hasil;
    $("unduhan").hidden = false;
    status(`Selesai dalam ${Math.round((Date.now() - mulai) / 1000)} detik.`);
  } catch (e) {
    const pesan = e instanceof GagalModel ? e.message : `Terjadi kesalahan: ${e.message}`;
    log(`Gagal: ${pesan}`, "galat");
    $("status").textContent = `Gagal: ${pesan}`;
    if (!(e instanceof GagalModel)) console.error(e);
  } finally {
    sedangJalan = false;
    $("tombol-proses").disabled = false;
  }
}

async function init() {
  P = await (await fetch("prompts.json")).json();
  document.querySelectorAll('input[name="mesin"]').forEach((r) => r.addEventListener("change", perbaruiMesin));
  const simpanan = localStorage.getItem("deskriptor-animasi:mesin");
  if (simpanan) document.querySelector(`input[name="mesin"][value="${simpanan}"]`).checked = true;
  // navigator.gpu bisa ada walaupun tidak ada GPU yang bisa dipakai: cek adapter-nya juga
  (navigator.gpu ? navigator.gpu.requestAdapter().catch(() => null) : Promise.resolve(null))
    .then((adapter) => { if (!adapter) $("peringatan-webgpu").hidden = false; });
  $("asal-halaman").textContent = location.origin;
  // petunjuk OLLAMA_ORIGINS harus memakai alamat situs ini, di mana pun situsnya di-hosting
  document.querySelectorAll("pre").forEach((el) => {
    el.textContent = el.textContent.replaceAll("https://aarongho.github.io", location.origin);
  });
  perbaruiMesin();
  perbaruiInfoKamus();

  $("tombol-proses").addEventListener("click", jalankan);
  $("tombol-contoh").addEventListener("click", async () => {
    $("script").value = await (await fetch("contoh_script.txt")).text();
  });
  $("file-script").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (f) $("script").value = await f.text();
  });
  $("unduh-json").addEventListener("click", () =>
    unduh("hasil.json", JSON.stringify(window.hasilTerakhir, null, 2), "application/json"));
  $("unduh-md").addEventListener("click", () =>
    unduh("hasil.md", keMarkdown(window.hasilTerakhir), "text/markdown"));
  $("unduh-kamus").addEventListener("click", () =>
    unduh("kamus_aksi.json", JSON.stringify(muatKamus(), null, 2), "application/json"));
  $("hapus-kamus").addEventListener("click", () => {
    if (confirm("Hapus semua definisi aksi yang tersimpan di browser ini?")) simpanKamus({});
  });
  $("tombol-proses").disabled = false;
}

init().catch((e) => { $("status").textContent = `Gagal memuat halaman: ${e.message}`; });

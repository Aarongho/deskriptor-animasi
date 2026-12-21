# Deskriptor Animasi

Masukkan **script cerita**, keluar **deskripsi gerakan selengkap mungkin** untuk setiap aksi karakter,
supaya animator (atau model animasi berikutnya) tahu persis cara menggerakkan tubuh karakter.

Contoh potongan hasil:

> **jalan** = Jalan adalah aksi berpindah tempat di mana manusia menggerakkan kedua kaki secara
> bergantian sehingga selalu ada minimal satu kaki yang menapak tanah. Berat badan dipindahkan…
>
> - *telapak kaki*: kontak dengan tumit, telapak rata saat menahan beban, dorongan dari ujung jari…
> - *lengan*: berayun dari bahu berlawanan dengan kaki…
>
> **Di adegan ini (Budi, sedih, hujan):** langkah lebih pendek, kepala menunduk ±30°, tangan di saku
> jadi lengan tidak berayun, bahu sedikit membungkuk…

## Pakai langsung di browser

**https://deskriptor-animasi.vercel.app**

Tanpa instalasi: model AI diunduh sekali ke browser dan berjalan di GPU komputermu (Chrome/Edge terbaru).
Kalau sudah punya Ollama, halaman itu juga bisa memakai Ollama di komputermu (petunjuknya ada di halaman).
Kode versi web ada di folder `docs/` (di-hosting di Vercel sebagai situs statis: cukup unggah isi
`docs/` apa adanya, tanpa build). Prompt-nya diekspor dari `deskripsi.py` lewat
`python tools/ekspor_prompt.py`, jadi versi web dan versi Python selalu memakai prompt yang sama.

## Versi baris perintah (Python)

**Gratis & offline**: memakai model AI open-source yang jalan di komputermu sendiri lewat
[Ollama](https://ollama.com). Tidak ada biaya per pemakaian dan tidak perlu API key.

---

## Cara Kerja

```
script cerita
   │
   ├─ 0. Latar      → seluruh script dibaca sekali: lokasi, waktu, suasana, keadaan tiap tokoh, dan
   │                  arti istilah penting ("railing" = pagar kapal). Dipakai di semua langkah berikutnya.
   │
   ├─ 1. Ekstraksi  → dipecah jadi "beat": satu aksi fisik oleh satu karakter, berurutan
   │                  ("Budi berhenti, menoleh, lalu tersenyum" = 3 beat; dialog = beat "berbicara").
   │                  Script diproses per paragraf. Tiap beat wajib menyertakan kutipan persis dari
   │                  script; beat yang kutipannya tidak ada di script (karangan model) otomatis dibuang.
   │
   ├─ 1b. Cek       → tiap beat ditanya ulang: "apakah ini gerakan tubuh yang terlihat di layar?"
   │                  Keterangan waktu, suara alam, keadaan benda, dan narasi dibuang.
   │
   ├─ 2. Kamus      → tiap aksi dasar (berjalan, berlari, menoleh…) dijelaskan lengkap: definisi,
   │                  gerakan tiap bagian tubuh, fase gerak + persen durasi, kesalahan umum.
   │                  Disimpan di kamus_aksi.json, jadi "berjalan" cukup dijelaskan SEKALI.
   │
   └─ 3. Detail     → tiap beat dijelaskan sesuai konteks cerita: emosi, ekspresi wajah,
                      tempo, durasi, pose awal/akhir, apa bedanya dari gerakan standar,
                      dan transisi dari beat sebelumnya.
```

Output:
- `hasil.json` → terstruktur, untuk dibaca program, game engine, atau model animasi
- `hasil.md` → enak dibaca manusia

---

## Instalasi (sekali saja)

1. **Ambil programnya** dari GitHub, pilih salah satu:
   - Tanpa git: buka https://github.com/Aarongho/deskriptor-animasi, klik tombol hijau **Code**, lalu
     **Download ZIP**, dan ekstrak.
   - Dengan git:
     ```bash
     git clone https://github.com/Aarongho/deskriptor-animasi.git
     cd deskriptor-animasi
     ```
2. **Pasang Ollama** dari https://ollama.com/download (Windows / Mac / Linux), lalu buka aplikasinya.
3. **Unduh model** (±4,7 GB) lewat terminal:
   ```bash
   ollama pull qwen2.5:7b
   ```
4. Pastikan **Python 3.9+** sudah ada (Windows: unduh dari https://python.org, centang
   "Add Python to PATH" saat instalasi). Tidak perlu `pip install` apa pun.

Kalau mau memperbarui program ke versi terbaru: `git pull` (atau download ZIP lagi).

## Pemakaian

```bash
python deskripsi.py contoh_script.txt
```

Pilihan lain:

```bash
python deskripsi.py cerita_saya.txt --model qwen2.5:14b --out bab1
```

| Opsi | Arti |
|---|---|
| `--model` | model Ollama yang dipakai (default `qwen2.5:7b`) |
| `--out` | nama file output tanpa ekstensi (default `hasil`) |
| `--host` | alamat Ollama kalau bukan `http://localhost:11434` |
| `--tanpa-dataset` | jangan mencatat hasil ke `dataset.jsonl` |
| `--tanpa-cek` | lewati langkah cek (lebih cepat, tapi beat keliru bisa lolos) |

### Memilih model sesuai komputer

| Spesifikasi | Model | Catatan |
|---|---|---|
| RAM 8 GB, tanpa GPU | `qwen2.5:3b` | cepat, tapi detailnya kurang |
| RAM 16 GB / GPU 6–8 GB | `qwen2.5:7b` | **default**, seimbang |
| GPU 12 GB+ / RAM 32 GB | `qwen2.5:14b` | jauh lebih detail & konsisten |

Model lain yang bagus untuk bahasa Indonesia: `gemma3:12b` dan `llama3.1:8b`. Ganti saja `--model`.

Lihat `contoh_hasil_qwen7b.md` untuk hasil asli dari `qwen2.5:7b`. Strukturnya rapi dan aksi utamanya
benar, tapi model 7B kadang masih menambah detail yang tidak diminta atau salah urutan transisi.
Kalau komputermu kuat, `qwen2.5:14b` memberi hasil yang jauh lebih teliti.

---

## Tips Supaya Hasilnya Bagus

- **Script boleh berbahasa Inggris.** Kutipan tetap disalin dalam bahasa aslinya, hasilnya tetap
  berbahasa Indonesia. Tapi model kecil bisa salah menerjemahkan istilah (lihat
  `hasil_cerita_amazon.md`: "railing" sempat jadi "rel kereta").
- **Script yang jelas menghasilkan deskripsi yang jelas.** Tulis aksi fisiknya secara eksplisit
  ("Budi menoleh ke kiri dengan kaget") daripada hanya implisit ("Budi kaget").
- **Kamus bisa kamu edit sendiri.** Buka `kamus_aksi.json`, perbaiki definisi yang kurang tepat,
  dan semua cerita berikutnya otomatis memakai versi perbaikanmu.
- Kalau ada aksi yang hasilnya jelek, hapus entri itu dari `kamus_aksi.json` lalu jalankan ulang,
  atau pakai model yang lebih besar.

---

## Nanti: Melatih Model Sendiri (opsional)

Setiap kali program dijalankan, pasangan input→output dicatat ke `dataset.jsonl` dalam format chat
standar (`messages: system / user / assistant`). Setelah terkumpul beberapa ratus contoh **yang sudah
kamu periksa dan perbaiki**, file ini bisa langsung dipakai untuk fine-tune (LoRA) model kecil,
misalnya dengan [Unsloth](https://github.com/unslothai/unsloth) di Google Colab gratis. Hasilnya:
model kecil yang cepat, khusus untuk gaya deskripsi animasimu, dan tetap gratis dijalankan di Ollama.

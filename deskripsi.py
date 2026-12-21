#!/usr/bin/env python3
"""
Deskriptor Animasi: ubah script cerita jadi deskripsi gerakan yang detail
supaya animator (atau model animasi) tahu persis cara menggerakkan karakter.

Jalan 100% lokal & gratis memakai Ollama (https://ollama.com).
Tidak butuh library tambahan: cukup Python 3.9+ standar.

Cara pakai:
    python deskripsi.py contoh_script.txt
    python deskripsi.py cerita.txt --model qwen2.5:7b --out hasil
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_HOST = "http://localhost:11434"
KAMUS_PATH = HERE / "kamus_aksi.json"      # cache definisi aksi dasar
DATASET_PATH = HERE / "dataset.jsonl"      # pasangan input/output untuk fine-tune nanti


# ---------------------------------------------------------------------------
# Skema JSON: memaksa model selalu menjawab dengan struktur yang sama
# ---------------------------------------------------------------------------

SKEMA_LATAR = {
    "type": "object",
    "properties": {
        "lokasi": {"type": "string"},
        "waktu": {"type": "string"},
        "suasana_dan_genre": {"type": "string"},
        "tokoh": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "sebutan": {"type": "string"},
                    "keadaan_umum": {"type": "string"},
                },
                "required": ["sebutan", "keadaan_umum"],
            },
        },
        "istilah_penting": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "asli": {"type": "string"},
                    "arti": {"type": "string"},
                },
                "required": ["asli", "arti"],
            },
        },
    },
    "required": ["lokasi", "waktu", "suasana_dan_genre", "tokoh", "istilah_penting"],
}

SKEMA_EKSTRAKSI = {
    "type": "object",
    "properties": {
        "beats": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "karakter": {"type": "string"},
                    "kutipan": {"type": "string"},
                    "aksi_dasar": {"type": "string"},
                    "konteks": {"type": "string"},
                },
                "required": ["karakter", "kutipan", "aksi_dasar", "konteks"],
            },
        }
    },
    "required": ["beats"],
}

SKEMA_KAMUS = {
    "type": "object",
    "properties": {
        "aksi": {"type": "string"},
        "definisi": {"type": "string"},
        "kategori": {
            "type": "string",
            "enum": ["lokomosi", "manipulasi_objek", "ekspresi_wajah",
                     "gestur", "postur", "interaksi", "lainnya"],
        },
        "bagian_tubuh": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "bagian": {"type": "string"},
                    "gerakan": {"type": "string"},
                },
                "required": ["bagian", "gerakan"],
            },
        },
        "fase": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "nama": {"type": "string"},
                    "deskripsi": {"type": "string"},
                    "porsi_durasi_persen": {"type": "number"},
                },
                "required": ["nama", "deskripsi", "porsi_durasi_persen"],
            },
        },
        "berulang_siklus": {"type": "boolean"},
        "durasi_umum_detik": {"type": "number"},
        "kesalahan_umum_animasi": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["aksi", "definisi", "kategori", "bagian_tubuh", "fase",
                 "berulang_siklus", "durasi_umum_detik", "kesalahan_umum_animasi"],
}

SKEMA_BEAT = {
    "type": "object",
    "properties": {
        "deskripsi_kontekstual": {"type": "string"},
        "emosi": {"type": "string"},
        "ekspresi_wajah": {"type": "string"},
        "tempo": {"type": "string", "enum": ["sangat lambat", "lambat", "normal", "cepat", "sangat cepat"]},
        "durasi_detik": {"type": "number"},
        "pose_awal": {"type": "string"},
        "pose_akhir": {"type": "string"},
        "objek_terlibat": {"type": "array", "items": {"type": "string"}},
        "beda_dari_gerakan_standar": {"type": "array", "items": {"type": "string"}},
        "transisi_dari_sebelumnya": {"type": "string"},
    },
    "required": ["deskripsi_kontekstual", "emosi", "ekspresi_wajah", "tempo",
                 "durasi_detik", "pose_awal", "pose_akhir", "objek_terlibat",
                 "beda_dari_gerakan_standar", "transisi_dari_sebelumnya"],
}


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------

PROMPT_LATAR = """Kamu adalah sutradara animasi yang baru membaca sebuah script. Sebelum adegan
dipecah, catat LATAR ADEGAN supaya semua animator punya gambaran yang sama. Tulis dalam bahasa
Indonesia dan hanya berdasarkan isi script.

- lokasi: tempat kejadian sejelas mungkin (mis. "dek terbuka sebuah kapal feri tua di laut").
- waktu: waktu dan perubahan waktunya (mis. "sore hari, lalu malam").
- suasana_dan_genre: nuansa cerita (mis. "komedi ringan", "tegang, horor pelan-pelan").
- tokoh: setiap tokoh yang muncul. "sebutan" singkat dalam bahasa Indonesia ("Pak Tua", "Penjaga
  Toko"); tokoh "you" dalam sudut pandang orang kedua disebut "Kamu". "keadaan_umum" = posisi dan
  kondisi tubuhnya sepanjang adegan bila disebut (mis. "duduk di kursi roda", "berbaring di
  ranjang"), atau "tidak disebutkan".
- istilah_penting: kata benda atau ungkapan di script yang perlu diterjemahkan dengan tepat agar
  tidak salah arti (mis. "porch" = "teras rumah", "bunk" = "ranjang susun", "lean on" =
  "bersandar pada"). Sertakan semua benda tempat tokoh berinteraksi.
"""

PROMPT_EKSTRAKSI = """Kamu adalah asisten sutradara animasi. Tugasmu memecah script cerita
menjadi daftar "beat": setiap aksi fisik yang TERTULIS di script dan harus dianimasikan, berurutan.

Aturan:
- Satu beat = satu aksi fisik oleh satu karakter. Satu kalimat bisa berisi beberapa beat:
  "Sari berlari dan melambaikan tangan" adalah DUA beat (berlari, melambaikan tangan).
- "kutipan" = potongan kata PERSIS dari script yang menyebut aksi itu, disalin apa adanya dalam
  bahasa asli script (JANGAN diterjemahkan, walaupun script berbahasa Inggris).
- "karakter" = SIAPA YANG MELAKUKAN aksi itu (subjek kalimatnya), bukan siapa yang diajak bicara.
  Kata ganti ("he", "she", "dia", "ia") dirujuk ke tokoh yang dimaksud, mis. "he" = "Pak Tua".
  Tokoh tanpa nama diberi sebutan singkat dalam bahasa Indonesia ("Pak Tua", "Awak Kapal").
  Bila cerita memakai sudut pandang orang kedua ("you" / "kamu"), tokoh "you" disebut "Kamu".
- "aksi_dasar" = kata kerjanya saja dalam bahasa Indonesia (terjemahkan bila script berbahasa
  lain), huruf kecil, tanpa keterangan cara (contoh: "berjalan", "berlari", "menoleh", "melambaikan tangan", "membuka payung").
- "konteks" = cara aksi itu dilakukan menurut script: kecepatan, emosi, arah, objek, cuaca, dan
  gerakan kecil yang menyertai (mis. "sambil menunduk", "tangan di saku"). Gerakan yang
  menyertai cukup masuk konteks, bukan beat terpisah.
- JANGAN menambahkan aksi yang tidak tertulis, termasuk reaksi karakter lain yang tidak disebut.
- Dialog menjadi beat "berbicara" (atau "berteriak", "berbisik") supaya mulut dan gestur ikut
  dianimasikan; kutipannya adalah kalimat dialognya, konteksnya nada bicara.
- BUKAN beat: suasana dan suara alam ("the wind howls"), deskripsi benda, pikiran atau perasaan
  tanpa gerakan, dan kalimat narator yang ditujukan ke pembaca.
- Kondisi tubuh yang terlihat tetap beat (mis. "slumped against the wall" = beat
  "bersandar lemas"; "eyes half closed" masuk konteksnya).
- "Latar adegan" berisi daftar tokoh dan arti istilah: pakai sebutan tokoh yang sama persis, dan
  pakai arti istilah dari latar saat menerjemahkan aksi_dasar dan konteks.

Contoh script:
\"\"\"Malam itu Rina duduk lesu di sofa. Ia meraih remote, lalu menyalakan TV sambil menguap.
Doni masuk tergesa-gesa. "Kak, lihat ini!"\"\"\"

Contoh jawaban:
{"beats": [
 {"karakter": "Rina", "kutipan": "duduk lesu di sofa", "aksi_dasar": "duduk", "konteks": "lesu, di sofa, malam hari"},
 {"karakter": "Rina", "kutipan": "meraih remote", "aksi_dasar": "meraih", "konteks": "meraih remote TV dari posisi duduk"},
 {"karakter": "Rina", "kutipan": "menyalakan TV sambil menguap", "aksi_dasar": "menyalakan TV", "konteks": "menekan tombol remote sambil menguap, mengantuk"},
 {"karakter": "Doni", "kutipan": "masuk tergesa-gesa", "aksi_dasar": "masuk", "konteks": "tergesa-gesa, bersemangat ingin menunjukkan sesuatu"},
 {"karakter": "Doni", "kutipan": "Kak, lihat ini!", "aksi_dasar": "berteriak", "konteks": "bersemangat, memanggil kakaknya"}]}
(Perhatikan: Rina tidak diberi beat menoleh ke Doni karena itu tidak tertulis.)

Contoh script berbahasa Inggris dengan sudut pandang "you":
\"\"\"You wait alone on the empty platform. A woman in a red coat walks up beside you and smiles.
"Train's late," she says. The wind howls through the station. You check your watch, then turn
to answer her.\"\"\"

Contoh jawaban:
{"beats": [
 {"karakter": "Kamu", "kutipan": "wait alone on the empty platform", "aksi_dasar": "menunggu", "konteks": "sendirian, berdiri di peron kosong"},
 {"karakter": "Wanita Bermantel Merah", "kutipan": "walks up beside you", "aksi_dasar": "berjalan", "konteks": "mendekat dan berhenti di samping Kamu"},
 {"karakter": "Wanita Bermantel Merah", "kutipan": "smiles", "aksi_dasar": "tersenyum", "konteks": "ramah, ke arah Kamu"},
 {"karakter": "Wanita Bermantel Merah", "kutipan": "Train's late", "aksi_dasar": "berbicara", "konteks": "santai, sambil menatap Kamu"},
 {"karakter": "Kamu", "kutipan": "check your watch", "aksi_dasar": "melihat jam tangan", "konteks": "mengangkat pergelangan tangan"},
 {"karakter": "Kamu", "kutipan": "turn to answer her", "aksi_dasar": "menoleh", "konteks": "ke arah wanita itu, hendak menjawab"}]}
(Perhatikan: "The wind howls" bukan beat karena tidak ada tokoh yang bergerak. Ucapan wanita itu
milik "Wanita Bermantel Merah", bukan "Kamu".)
"""

SKEMA_CEK = {
    "type": "object",
    "properties": {
        "alasan": {"type": "string"},          # ditulis dulu, supaya model menimbang sebelum memutuskan
        "pelaku_sebenarnya": {"type": "string"},
        "aksi_fisik_terlihat": {"type": "boolean"},
    },
    "required": ["alasan", "pelaku_sebenarnya", "aksi_fisik_terlihat"],
}

PROMPT_CEK = """Kamu memeriksa daftar beat untuk animator. Untuk SATU beat, putuskan apakah kutipan itu
menggambarkan gerakan atau postur TUBUH tokoh tersebut yang terlihat di layar dan perlu dianimasikan.

YA (true): berjalan, duduk, menunjuk, membungkuk, memeluk orang lain, berbicara atau mengucapkan
dialog (mulut bergerak), tersenyum, berbaring.
TIDAK (false): suara alam atau benda ("angin berdesir", "the clock ticks"), keadaan benda ("pintunya
terkunci", "the cup is empty"), keterangan waktu ("keesokan paginya", "later that night"), keadaan
pakaian atau rambut ("rambutnya basah"), fakta atau pikiran tanpa gerakan ("tidak ada yang tahu",
"she wonders why"), kalimat narator untuk pembaca, dan "tokoh" yang bukan makhluk hidup
(gunung, angin, rumah).

Pakai cuplikan cerita untuk memahami kutipan: kutipan yang menggambarkan BENDA (mis. "tied tight"
tentang tas yang diikat) bukan gerakan tokoh. "pelaku_sebenarnya" = sebutan tokoh (dari daftar
tokoh di latar) yang benar-benar melakukan aksi atau mengucapkan dialog itu menurut cuplikan.

Tulis alasan satu kalimat, tulis pelaku sebenarnya, lalu putuskan.
"""

PROMPT_KAMUS = """Kamu adalah ahli biomekanika dan animator senior. Jelaskan sebuah aksi dasar
manusia selengkap mungkin, supaya animator pemula bisa menganimasikannya tanpa referensi lain.
Tulis dalam bahasa Indonesia.

Isi:
- definisi: satu paragraf lengkap: apa aksinya, tujuan, dan mekanisme gerak seluruh tubuh.
- bagian_tubuh: setiap bagian yang terlibat (kepala, bahu, lengan atas, siku, tangan, jari,
  dada, pinggul, paha, lutut, pergelangan kaki, telapak kaki, dll.) dan gerakannya secara spesifik
  (arah, sudut kira-kira, urutan, siapa yang bergerak duluan).
- fase: urutan fase gerak (antisipasi, aksi utama, follow-through, dll.) dengan porsi durasi (%),
  totalnya 100.
- kategori: "ekspresi_wajah" HANYA untuk gerakan wajah (tersenyum, mengernyit); gerakan tangan
  atau kepala yang punya makna (melambai, mengangguk, menunjuk) adalah "gestur".
- berulang_siklus: true bila gerakan berulang atau bolak-balik (jalan, lari, melambai,
  mengangguk, menggeleng), false bila sekali jadi (duduk, menoleh, membuka pintu).
- durasi_umum_detik: durasi satu siklus/satu kali gerakan dalam kondisi normal.
- kesalahan_umum_animasi: kesalahan yang sering dibuat animator untuk gerakan ini.

Contoh (aksi "jalan"):
{"aksi": "jalan",
 "definisi": "Jalan adalah aksi berpindah tempat di mana manusia menggerakkan kedua kaki secara bergantian sehingga selalu ada minimal satu kaki yang menapak tanah. Berat badan dipindahkan dari satu kaki ke kaki lain: kaki depan mendarat dengan tumit, menahan beban, lalu tubuh bergulir ke depan di atasnya sementara kaki belakang mendorong lewat ujung jari dan berayun ke depan. Lengan berayun berlawanan dengan kaki untuk menjaga keseimbangan, pinggul dan bahu berputar sedikit ke arah berlawanan, dan kepala naik-turun halus mengikuti pusat massa.",
 "kategori": "lokomosi",
 "bagian_tubuh": [
  {"bagian": "kaki (paha, lutut)", "gerakan": "Bergantian: kaki ayun diangkat dari pinggul, lutut menekuk ~60 derajat saat melewati kaki tumpu, lalu lurus kembali sebelum tumit menyentuh tanah."},
  {"bagian": "telapak kaki", "gerakan": "Kontak dengan tumit, telapak rata saat menahan beban, terakhir dorongan dari ujung jari kaki."},
  {"bagian": "pinggul", "gerakan": "Turun sedikit ke sisi kaki ayun dan berputar ke depan bersama kaki yang melangkah; titik terendah tubuh saat kaki mendarat (down pose), tertinggi saat melewati kaki tumpu (passing pose)."},
  {"bagian": "lengan", "gerakan": "Berayun dari bahu berlawanan dengan kaki (kaki kiri maju, lengan kanan maju), siku sedikit menekuk, ayunan lebih kecil dari langkah kaki."},
  {"bagian": "bahu & dada", "gerakan": "Berputar sedikit berlawanan arah dengan pinggul."},
  {"bagian": "kepala", "gerakan": "Tetap menghadap tujuan, naik-turun mengikuti tubuh dengan sedikit delay."}],
 "fase": [
  {"nama": "contact", "deskripsi": "Tumit kaki depan menyentuh tanah, kedua kaki terentang, lengan pada ayunan terjauh.", "porsi_durasi_persen": 25},
  {"nama": "down", "deskripsi": "Lutut depan menekuk menyerap beban, tubuh pada titik terendah.", "porsi_durasi_persen": 25},
  {"nama": "passing", "deskripsi": "Kaki belakang berayun melewati kaki tumpu, tubuh pada titik tertinggi.", "porsi_durasi_persen": 25},
  {"nama": "up", "deskripsi": "Kaki tumpu mendorong lewat ujung jari, tubuh condong ke depan siap kontak berikutnya.", "porsi_durasi_persen": 25}],
 "berulang_siklus": true,
 "durasi_umum_detik": 1.0,
 "kesalahan_umum_animasi": ["Kaki meluncur (foot sliding) karena kaki tumpu tidak dikunci di tanah", "Tubuh tidak naik-turun sehingga terlihat melayang", "Lengan berayun searah dengan kaki", "Langkah terlalu simetris dan robotik"]}
"""

PROMPT_BEAT = """Kamu adalah sutradara animasi. Kamu diberi latar adegan, cuplikan cerita,
definisi standar sebuah aksi, dan satu beat dari cerita. Jelaskan BAGAIMANA aksi itu harus dianimasikan di momen ini secara spesifik:
apa yang berubah dari gerakan standar karena emosi, kecepatan, objek, dan situasi cerita.
Tulis dalam bahasa Indonesia, konkret dan bisa langsung dipraktikkan animator.

- deskripsi_kontekstual: paragraf lengkap tentang gerakan di momen ini: postur, arah pandang,
  perpindahan berat badan (weight shift) dari kaki ke kaki, dan gerakan tiap bagian tubuh.
- beda_dari_gerakan_standar: poin-poin perubahan dibanding definisi standar (mis. "langkah lebih
  pendek", "kepala menunduk ~30 derajat", "lengan tidak berayun karena tangan di saku").
- pose_awal / pose_akhir: posisi tubuh karakter INI saja di awal dan akhir beat.
- transisi_dari_sebelumnya: bagaimana gerakan ini tersambung dari aksi sebelumnya karakter yang
  sama (atau "awal adegan" bila belum ada).
- objek_terlibat: benda di luar tubuh (payung, tas, pintu). Kosongkan bila tidak ada.

Definisi standar hanya referensi: ambil bagian yang relevan untuk momen ini saja, jangan salin
semua poinnya.

WAJIB mengikuti latar adegan: lokasi, posisi dan keadaan tokoh (mis. bila tokoh berbaring, jangan
tulis berdiri), arti istilah, dan suasana cerita. Suasana (mis. horor, sedih) harus terasa di
gerakan, tempo, dan ekspresi.

DILARANG:
- Mengarang ciri fisik karakter (berat, tinggi, rambut, umur, pakaian) yang tidak disebut.
- Mengarang karakter, benda, atau kejadian yang tidak ada di beat.
- Memindahkan pose atau kondisi karakter lain ke karakter ini.
"""


# ---------------------------------------------------------------------------
# Pemanggilan Ollama
# ---------------------------------------------------------------------------

class OllamaError(RuntimeError):
    pass


def panggil_ollama(host: str, model: str, system: str, user: str, skema: dict,
                   suhu: float = 0.3, percobaan: int = 3) -> dict:
    """Kirim satu permintaan ke Ollama dan kembalikan JSON yang sudah divalidasi."""
    payload = {
        "model": model,
        "stream": False,
        "format": skema,  # structured output: Ollama memaksa jawaban sesuai skema
        "options": {"temperature": suhu, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    data = json.dumps(payload).encode("utf-8")
    galat_terakhir = None
    for i in range(percobaan):
        req = urllib.request.Request(f"{host}/api/chat", data=data,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            pesan = e.read().decode("utf-8", "replace")
            if e.code == 404 and "not found" in pesan:
                raise OllamaError(
                    f"Model '{model}' belum diunduh. Jalankan dulu: ollama pull {model}") from e
            raise OllamaError(f"Ollama error {e.code}: {pesan}") from e
        except urllib.error.URLError as e:
            raise OllamaError(
                f"Tidak bisa terhubung ke Ollama di {host}. Pastikan Ollama sudah terpasang "
                f"dan berjalan (buka aplikasi Ollama, atau jalankan: ollama serve).") from e
        except (http.client.HTTPException, OSError) as e:
            # koneksi putus / timeout di tengah jalan: coba lagi
            galat_terakhir = e
            print(f"   ! koneksi ke Ollama terputus ({e}), mencoba lagi ({i + 1}/{percobaan})...",
                  file=sys.stderr)
            time.sleep(3)
            continue

        isi = body.get("message", {}).get("content", "")
        try:
            hasil = json.loads(isi)
            kurang = [k for k in skema.get("required", []) if k not in hasil]
            if kurang:
                raise ValueError(f"field hilang: {kurang}")
            return hasil
        except (json.JSONDecodeError, ValueError) as e:
            galat_terakhir = e
            print(f"   ! jawaban model tidak valid ({e}), mencoba lagi ({i + 1}/{percobaan})...",
                  file=sys.stderr)
    raise OllamaError(f"Gagal setelah {percobaan} percobaan: {galat_terakhir}")


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def potong_script(teks: str, maks_karakter: int = 350) -> list[str]:
    """Pecah script per paragraf, digabung sampai ~maks_karakter supaya muat di model kecil."""
    paragraf = [p.strip() for p in re.split(r"\n\s*\n", teks) if p.strip()]
    potongan, sekarang = [], ""
    for p in paragraf:
        if sekarang and len(sekarang) + len(p) > maks_karakter:
            potongan.append(sekarang)
            sekarang = p
        else:
            sekarang = f"{sekarang}\n\n{p}" if sekarang else p
    if sekarang:
        potongan.append(sekarang)
    return potongan


def saring_beat(beats: list[dict], teks_script: str) -> list[dict]:
    """Buang beat karangan: kutipannya harus benar-benar ada di script."""
    teks_norm = " ".join(re.sub(r"[^\w\s]", " ", teks_script.lower()).split())
    lolos = []
    for b in beats:
        kutipan = " ".join(re.sub(r"[^\w\s]", " ", b["kutipan"].lower()).split())
        if not kutipan or kutipan not in teks_norm:
            print(f"   ! beat dibuang (tidak ada di script): {b['karakter']} - {b['aksi_dasar']}"
                  f" / \"{b['kutipan']}\"", file=sys.stderr)
            continue
        nama = b["karakter"].strip()
        b["karakter"] = nama.title() if nama.islower() else nama
        # model kecil kadang menggabung beberapa aksi ("berhenti, menoleh, tersenyum"): pecah
        aksi_list = [a.strip() for a in re.split(r",|;|\blalu\b|\bkemudian\b|\bdan\b",
                                                  b["aksi_dasar"]) if a.strip()]
        for aksi in aksi_list or [b["aksi_dasar"]]:
            lolos.append({**b, "aksi_dasar": aksi})
    return lolos


def buat_latar(teks: str, host: str, model: str, catat_dataset: bool) -> dict:
    """Baca seluruh script sekali: lokasi, waktu, suasana, tokoh, dan arti istilah."""
    user = f"Script:\n\"\"\"\n{teks[:6000]}\n\"\"\""
    latar = panggil_ollama(host, model, PROMPT_LATAR, user, SKEMA_LATAR, suhu=0.1)
    if catat_dataset:
        simpan_dataset("latar", PROMPT_LATAR, user, latar)
    return latar


def teks_latar(latar: dict) -> str:
    baris = [f"- Lokasi: {latar['lokasi']}", f"- Waktu: {latar['waktu']}",
             f"- Suasana: {latar['suasana_dan_genre']}", "- Tokoh:"]
    baris += [f"  - {t['sebutan']}: {t['keadaan_umum']}" for t in latar["tokoh"]]
    if latar["istilah_penting"]:
        baris.append("- Arti istilah:")
        baris += [f"  - \"{x['asli']}\" = {x['arti']}" for x in latar["istilah_penting"]]
    return "Latar adegan:\n" + "\n".join(baris)


def cek_beats(beats: list[dict], host: str, model: str, catat_dataset: bool,
              latar: dict | None = None) -> list[dict]:
    """Tanya model satu per satu: apakah beat ini benar-benar gerakan tubuh yang terlihat?"""
    lolos, dilihat = [], set()
    for i, b in enumerate(beats, 1):
        kunci = (b["karakter"], normalisasi_aksi(b["aksi_dasar"]), b["kutipan"])
        if kunci in dilihat:
            continue
        dilihat.add(kunci)
        print(f"[cek] {i}/{len(beats)}: {b['karakter']} - {b['aksi_dasar']}")
        user = ((teks_latar(latar) + "\n\n") if latar else "") \
            + (f"Cuplikan cerita:\n\"\"\"\n{b['_paragraf']}\n\"\"\"\n\n" if b.get("_paragraf") else "") \
            + (f"Beat yang diperiksa:\nTokoh: {b['karakter']}\nAksi: {b['aksi_dasar']}\n"
               f"Kutipan script: \"{b['kutipan']}\"\nKonteks: {b['konteks']}")
        hasil = panggil_ollama(host, model, PROMPT_CEK, user, SKEMA_CEK, suhu=0.0)
        if catat_dataset:
            simpan_dataset("cek", PROMPT_CEK, user, hasil)
        if hasil["aksi_fisik_terlihat"]:
            # betulkan pelaku bila model yakin tokoh lain yang melakukannya (dan tokoh itu dikenal)
            dikenal = {t["sebutan"].lower(): t["sebutan"] for t in (latar or {}).get("tokoh", [])}
            pelaku = dikenal.get(hasil["pelaku_sebenarnya"].strip().lower())
            if pelaku and pelaku != b["karakter"]:
                print(f"   ~ pelaku dibetulkan: \"{b['kutipan']}\" {b['karakter']} -> {pelaku}",
                      file=sys.stderr)
                b = {**b, "karakter": pelaku}
            lolos.append(b)
        else:
            print(f"   ! beat dibuang (bukan gerakan tubuh): \"{b['kutipan']}\" — {hasil['alasan']}",
                  file=sys.stderr)
    return lolos


def normalisasi_aksi(aksi: str) -> str:
    return re.sub(r"\s+", " ", aksi.strip().lower())


def muat_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def simpan_dataset(tugas: str, system: str, user: str, output: dict) -> None:
    """Setiap hasil dicatat, nanti bisa dipakai untuk fine-tune model sendiri."""
    baris = {"tugas": tugas, "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
        {"role": "assistant", "content": json.dumps(output, ensure_ascii=False)},
    ]}
    with DATASET_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(baris, ensure_ascii=False) + "\n")


def proses(teks: str, host: str, model: str, catat_dataset: bool = True,
           cek: bool = True) -> dict:
    kamus: dict = muat_json(KAMUS_PATH, {})

    # 0) Latar adegan: dibaca sekali dari seluruh script, dipakai di semua langkah berikutnya
    print("[0/3] Membaca latar adegan...")
    latar = buat_latar(teks, host, model, catat_dataset)
    print(f"      -> {latar['lokasi']} | tokoh: {', '.join(t['sebutan'] for t in latar['tokoh'])}")

    # 1) Ekstraksi beat
    beats = []
    potongan = potong_script(teks)
    for i, bagian in enumerate(potongan, 1):
        print(f"[1/3] Memecah script jadi beat ({i}/{len(potongan)})...")
        user = teks_latar(latar) + f"\n\nScript:\n\"\"\"\n{bagian}\n\"\"\""
        hasil = panggil_ollama(host, model, PROMPT_EKSTRAKSI, user, SKEMA_EKSTRAKSI, suhu=0.1)
        if catat_dataset:
            simpan_dataset("ekstraksi", PROMPT_EKSTRAKSI, user, hasil)
        # simpan paragraf sumbernya, dipakai sebagai konteks saat cek & detail
        beats.extend({**b, "_paragraf": bagian} for b in saring_beat(hasil["beats"], bagian))
    print(f"      -> {len(beats)} beat ditemukan")
    if cek:
        beats = cek_beats(beats, host, model, catat_dataset, latar)
        print(f"      -> {len(beats)} beat lolos pengecekan")

    # 2) Kamus aksi dasar (di-cache, jadi "jalan" cukup dijelaskan sekali)
    unik = sorted({normalisasi_aksi(b["aksi_dasar"]) for b in beats})
    baru = [a for a in unik if a not in kamus]
    for i, aksi in enumerate(baru, 1):
        print(f"[2/3] Mendefinisikan aksi '{aksi}' ({i}/{len(baru)})...")
        user = f"Aksi: {aksi}"
        hasil = panggil_ollama(host, model, PROMPT_KAMUS, user, SKEMA_KAMUS)
        hasil["aksi"] = aksi
        kamus[aksi] = hasil
        KAMUS_PATH.write_text(json.dumps(kamus, ensure_ascii=False, indent=2), encoding="utf-8")
        if catat_dataset:
            simpan_dataset("kamus", PROMPT_KAMUS, user, hasil)
    if not baru:
        print("[2/3] Semua aksi sudah ada di kamus, dilewati.")

    # 3) Detail per beat sesuai konteks cerita
    hasil_beats = []
    terakhir: dict[str, str] = {}  # aksi terakhir per karakter, supaya pose tidak tertukar
    for i, b in enumerate(beats, 1):
        aksi = normalisasi_aksi(b["aksi_dasar"])
        print(f"[3/3] Detail beat {i}/{len(beats)}: {b['karakter']} - {aksi}")
        standar = kamus[aksi]
        user = (
            f"{teks_latar(latar)}\n\n"
            f"Cuplikan cerita:\n\"\"\"\n{b['_paragraf']}\n\"\"\"\n\n"
            f"Definisi standar aksi '{aksi}':\n{json.dumps(standar, ensure_ascii=False)}\n\n"
            f"Aksi sebelumnya oleh {b['karakter']}: {terakhir.get(b['karakter'], 'awal adegan')}\n\n"
            f"Beat sekarang:\n- Karakter: {b['karakter']}\n- Kutipan script: {b['kutipan']}\n"
            f"- Konteks: {b['konteks']}"
        )
        detail = panggil_ollama(host, model, PROMPT_BEAT, user, SKEMA_BEAT)
        if catat_dataset:
            simpan_dataset("beat", PROMPT_BEAT, user, detail)
        bersih = {k: v for k, v in b.items() if not k.startswith("_")}
        hasil_beats.append({"urutan": i, **bersih, "aksi_dasar": aksi, **detail})
        terakhir[b["karakter"]] = f"{aksi} ({b['konteks']})"

    return {
        "model": model,
        "dibuat": time.strftime("%Y-%m-%d %H:%M:%S"),
        "latar": latar,
        "beats": hasil_beats,
        "kamus_aksi": {a: kamus[a] for a in unik},
    }


# ---------------------------------------------------------------------------
# Output yang enak dibaca manusia
# ---------------------------------------------------------------------------

def ke_markdown(hasil: dict) -> str:
    md = ["# Deskripsi Animasi", ""]
    if hasil.get("latar"):
        md += ["## Latar Adegan", "", teks_latar(hasil["latar"]).split("\n", 1)[1], ""]
    md.append("## Urutan Beat")
    for b in hasil["beats"]:
        md += [
            "",
            f"### {b['urutan']}. {b['karakter']} — {b['aksi_dasar']}",
            f"> \"{b['kutipan']}\"",
            "",
            b["deskripsi_kontekstual"],
            "",
            f"- **Emosi:** {b['emosi']}",
            f"- **Ekspresi wajah:** {b['ekspresi_wajah']}",
            f"- **Tempo / durasi:** {b['tempo']}, ±{b['durasi_detik']} detik",
            f"- **Pose awal:** {b['pose_awal']}",
            f"- **Pose akhir:** {b['pose_akhir']}",
            f"- **Transisi:** {b['transisi_dari_sebelumnya']}",
        ]
        if b["objek_terlibat"]:
            md.append(f"- **Objek:** {', '.join(b['objek_terlibat'])}")
        if b["beda_dari_gerakan_standar"]:
            md.append("- **Beda dari gerakan standar:**")
            md += [f"  - {x}" for x in b["beda_dari_gerakan_standar"]]

    md += ["", "## Kamus Aksi Dasar"]
    for aksi, k in hasil["kamus_aksi"].items():
        md += ["", f"### {aksi}", f"**{aksi}** = {k['definisi']}", "",
               f"*Kategori:* {k['kategori']} · *Berulang:* {'ya' if k['berulang_siklus'] else 'tidak'}"
               f" · *Durasi umum:* ±{k['durasi_umum_detik']} detik", "", "**Bagian tubuh:**"]
        md += [f"- *{x['bagian']}*: {x['gerakan']}" for x in k["bagian_tubuh"]]
        md += ["", "**Fase gerak:**"]
        md += [f"1. *{x['nama']}* ({x['porsi_durasi_persen']}%): {x['deskripsi']}" for x in k["fase"]]
        if k["kesalahan_umum_animasi"]:
            md += ["", "**Kesalahan umum saat menganimasikan:**"]
            md += [f"- {x}" for x in k["kesalahan_umum_animasi"]]
    return "\n".join(md) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Ubah script cerita jadi deskripsi gerakan animasi.")
    ap.add_argument("script", help="file .txt berisi script cerita")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"model Ollama (default: {DEFAULT_MODEL})")
    ap.add_argument("--host", default=DEFAULT_HOST, help=f"alamat Ollama (default: {DEFAULT_HOST})")
    ap.add_argument("--out", default="hasil", help="nama file output tanpa ekstensi (default: hasil)")
    ap.add_argument("--tanpa-dataset", action="store_true", help="jangan catat ke dataset.jsonl")
    ap.add_argument("--tanpa-cek", action="store_true",
                    help="lewati pengecekan beat (lebih cepat, tapi beat keliru bisa lolos)")
    args = ap.parse_args()

    teks = Path(args.script).read_text(encoding="utf-8")
    try:
        hasil = proses(teks, args.host, args.model, catat_dataset=not args.tanpa_dataset,
                       cek=not args.tanpa_cek)
    except OllamaError as e:
        print(f"\nGagal: {e}", file=sys.stderr)
        return 1

    out_json, out_md = Path(f"{args.out}.json"), Path(f"{args.out}.md")
    out_json.write_text(json.dumps(hasil, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(ke_markdown(hasil), encoding="utf-8")
    print(f"\nSelesai! -> {out_json} (untuk program/animasi) dan {out_md} (untuk dibaca)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

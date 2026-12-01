# spacetone.github.io — Spacetone Public App Directory, Legal & Support Portal

Repositori publik organisasi **Spacetone** (`github.com/spacetone`) untuk halaman daftar project, halaman resmi tiap aplikasi, Kebijakan Privasi, `app-ads.txt` terpusat, dan kepatuhan lisensi pihak ketiga (seperti **LGPL-2.1+**) — terpisah dari repositori source code utama aplikasi yang berstatus *private*.

## Struktur Multi-Project
```text
spacetone.github.io/
├── .nojekyll                   # Nonaktifkan pemrosesan Jekyll di GitHub Pages
├── 404.html                    # Halaman fallback 404 dengan navigasi kembali
├── favicon.svg                 # Ikon situs untuk tab browser
├── index.html                  # Halaman utama Spacetone (daftar semua project & kontak support)
├── app-ads.txt.example         # Template app-ads.txt (salin ke app-ads.txt di root saat AdMob Live)
├── README.md
└── daovert/                    # Sub-folder terisolasi khusus Daovert (dev.spacetone.daovert)
    ├── index.html              # Halaman portal Daovert (https://spacetone.github.io/daovert/)
    ├── privacy-policy.html     # Privacy Policy Daovert (https://spacetone.github.io/daovert/privacy-policy.html)
    ├── lgpl-sources.html       # Pemberitahuan & source LGPL-2.1+ (https://spacetone.github.io/daovert/lgpl-sources.html)
    └── lgpl/                   # Skrip build & JNI glue untuk FFmpeg 7.1 + libmpv v0.39.0
```

### Menambah Project Baru di Masa Depan
1. Buat sub-folder baru `/<nama-app>/` berisi `index.html` dan `privacy-policy.html` (serta file compliance lain bila diperlukan).
2. Tambahkan satu kartu project di `index.html` root yang mengarah ke `./<nama-app>/`.
3. Folder project lama (`daovert/`, dll.) tidak perlu diubah sehingga URL Play Store yang sudah terbit tetap aman.

## Langkah Publish ke GitHub Pages
1. Preview lokal terlebih dahulu dengan membuka `index.html` di browser.
2. Di organisasi **`https://github.com/spacetone`**, buat repository publik baru bernama **`spacetone.github.io`**.
3. Inisialisasi git di folder ini & push ke `main`:
   ```powershell
   cd C:\Zero\Projects\Spacetone\Git\spacetone.github.io
   git init -b main
   git add .
   git commit -m "docs: initial Spacetone portal and Daovert legal pages"
   git remote add origin https://github.com/spacetone/spacetone.github.io.git
   git push -u origin main
   ```
4. Di GitHub repo **Settings → Pages**, pastikan **Source** diatur ke **Deploy from a branch** (`main` / `/ (root)`).
5. Buka dan uji URL berikut tanpa login:
   - `https://spacetone.github.io/`
   - `https://spacetone.github.io/daovert/`
   - `https://spacetone.github.io/daovert/privacy-policy.html`
   - `https://spacetone.github.io/daovert/lgpl-sources.html`
6. Buat **GitHub Release** dengan prefix nama aplikasi (mis. tag `daovert-lgpl-v1.0`) pada repo ini dan lampirkan arsip source code exact untuk **FFmpeg `n7.1`**, **mpv `v0.39.0`**, **libplacebo `v7.349.0`**, **FriBidi `v1.0.15`**, **LAME `3.100`**, serta **FreeType `VER-2-13-3`**.
7. Saat beralih ke **Live AdMob** (Phase 4), salin `app-ads.txt.example` menjadi `app-ads.txt` di root repo, isi Publisher ID asli (`pub-xxxxxxxxxxxxxxxx`), dan push ke `main` (di Play Console, arahkan *Developer Website* ke `https://spacetone.github.io/`).

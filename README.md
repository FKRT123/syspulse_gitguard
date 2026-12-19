# SysPulse & GitGuard

> **12. Hafta — Grup 10 Sunum Projesi**  
> VirtualBox üzerinde çalışan **Ubuntu 26.04 (Debian/Ubuntu tabanlı)** Linux terminalleri için geliştirilmiş, sıfır harici Python bağımlılıklı (**saf Python 3 standart kütüphanesi**) etkileşimli **sistem performans analizi** ve **Git / GitHub yönetim & raporlama** aracı.

---

## Projenin Amacı

Linux sunucu ve geliştirme ortamlarında sistem yöneticileri ile geliştiriciler; çekirdek hataları, servis günlükleri, CPU/RAM darboğazları, disk G/Ç yoğunluğu ve Git depo durumunu incelemek için çok sayıda farklı komutu ayrı ayrı çalıştırmak zorunda kalır. Ayrıca eksik paketler veya `sudo` yetki kısıtları otomasyon betiklerinin beklenmedik şekilde çökmesine yol açar.

**SysPulse & GitGuard** bu sorunu tek bir etkileşimli terminal menüsünde çözer:
- 5 temel Linux izleme aracını (**`vmstat`**, **`iotop`**, **`htop`**, **`dmesg`**, **`journalctl`**) tek akışta analiz eder, darboğazları yorumlar ve terminalde hizalanmış ASCII tablolarla sunar.
- **Git & GitHub** depo kontrolü, `git init`, durum (`git status -s`), dal oluşturma/geçiş (`git branch` / `git checkout -b`), son 10 commit grafiği (`git log --oneline --graph -n 10`), boş mesaj engelli commit, hedef dal onaylı push ve branch/commit/merge raporlamasını tek merkezde birleştirir.
- Her komutu `shutil.which()` ile önceden kontrol eder; eksik araç veya root/sudo yetki reddi durumunda **çökmeden** anlaşılır Türkçe uyarı, kurulum komutu (`sudo apt install ...`) ve mümkün olduğunda **alternatif/kısıtlı çıktı** üretir.
- Çıktıları `reports/` klasöründe zaman damgalı **Markdown (`.md`)** raporu ve kullanıcı onayıyla `logs/` klasöründe timestamp'li **düz metin log (`.log`)** dosyası olarak saklar.

---

## Kullanılan Linux Araçları (SysPulse)

| Araç | Analiz Kapsamı | Yetki / Eksik Paket Dayanıklılığı |
| --- | --- | --- |
| **`vmstat`** | `vmstat 1 3` ile CPU kuyruğu (`r`), I/O bekleyen süreç (`b`), bellek/cache, aktif swap (`si`/`so`), CPU dağılımı (`us`/`sy`/`id`/`wa`) ve sanal makine steal (`st`) analizi. | Eksikse `sudo apt install -y procps` önerir; `/proc/meminfo`, `/proc/vmstat` ve `/proc/loadavg` üzerinden kısıtlı özet gösterir. |
| **`iotop`** | `iotop -b -n 2 -o -qqq` ile süreç bazlı anlık disk okuma/yazma ve `%IO` analizi. | Root yetkisi yoksa veya kurulu değilse (`sudo apt install -y iotop`) çökmeden uyarır; `/proc/diskstats`, `/proc/vmstat`, varsa `iostat -dx` ve D-durumu süreç tablosunu yedek olarak sunar. |
| **`htop`** | `shutil.which("htop")` ile kurulum/sürüm kontrolü, `/proc` + `ps` (+ `top -b -n 1`) ile RAM/Swap/Load Average ve en yoğun CPU/RAM süreç tabloları; ayrıca menüden **canlı `htop`** başlatma. | `htop` kurulu değilse `sudo apt install -y htop` önerisi verip `/proc` ve `ps` üzerinden analiz üretmeye devam eder. |
| **`dmesg`** | `dmesg -T --level=emerg,alert,crit,err,warn` ile çekirdek hata/uyarıları, OOM killer, disk I/O hataları ve VirtualBox (`vboxguest`) izleri. | `kernel.dmesg_restrict=1` nedeniyle root yetkisi yoksa çökmeden uyarır; `/proc/version`, `/proc/cmdline`, DMI model, `journalctl -k` veya `/var/log/kern.log` kısıtlı çıktısını gösterir. |
| **`journalctl`** | `journalctl -b -p err..emerg` ve `-p warning` ile mevcut açılıştaki servis hataları, en çok hata üreten bileşenler ve `systemctl --failed` tespiti. | Yetki kısıtlıysa `systemd-journal` / `adm` grup önerisi verir; `journalctl --user -b` veya `/var/log/syslog` yedeğini sunar. |

---

## Git & GitHub Yönetimi (GitGuard)

- **Depo Kontrolü & `git init`**: Bulunulan veya seçilen klasörde Git deposu yoksa `git init` başlatma seçeneği sunar.
- **Durum (`git status -s`)**: Staged, değiştirilmiş, izlenmeyen ve çakışmalı dosyaları Türkçe açıklamalı tablo olarak gösterir.
- **Branch İşlemleri (`git branch` / `git checkout -b`)**: Yerel/uzak dalları listeler, dal adı formatını doğrulayarak yeni dal oluşturup geçer veya mevcut dala geçiş yapar.
- **Son 10 Commit Geçmişi (`git log --oneline --graph -n 10`)**: Grafikli commit geçmişini çerçeveli biçimde gösterir.
- **Stage + Commit + Push Akışı**:
  - Tüm veya seçili dosyaları stage eder (`git add`).
  - **Boş commit mesajını engeller.**
  - Remote (`origin`) yoksa anında GitHub URL ekleme seçeneği sunar.
  - **Push öncesi hangi remote ve branch'e gönderileceğini özet tabloyla gösterip açık kullanıcı onayı alır.**
- **Hata Yönetimi**: Tüm Git komutları `subprocess` (`shell=False`, `timeout`, `encoding="utf-8"`, `errors="replace"`, `GIT_TERMINAL_PROMPT=0`) ile çalışır; hata durumunda `stderr` temizlenerek anlaşılır Türkçeye çevrilir.

---

## VirtualBox Ubuntu 26.04 Kurulum ve Çalıştırma Adımları

### 1. Sistem Paketlerini Kurun

Harici Python (`pip`) paketi gerekmez; yalnızca standart kütüphane kullanılır. VirtualBox üzerindeki **Ubuntu 26.04** terminalinde gerekli sistem araçlarını kurun:

```bash
sudo apt update && sudo apt install -y python3 htop iotop procps util-linux systemd git
```

*(İsteğe bağlı olarak disk yedek çıktısında `iostat` görmek için `sysstat` paketi de kurulabilir: `sudo apt install -y sysstat`)*

### 2. Projeyi Hazırlayın ve Git Kimliğini Ayarlayın (İlk Kurulum)

```bash
cd ~/syspulse_gitguard
git config --global user.name "Adınız Soyadınız"
git config --global user.email "eposta@ornek.com"
```

### 3. Birim Testlerini Çalıştırın (`unittest`)

Tüm testler `unittest.mock.patch` ile izole edilmiştir; gerçek araçlara veya ağa bağımlı olmadan çalışır:

```bash
python3 -m unittest discover -s tests -v
```

Beklenen sonuç: tüm testlerin **`OK`** olarak geçmesi.

### 4. Uygulamayı Çalıştırın

- **Standart kullanıcı ile** (yetkisiz ortamda Türkçe uyarı ve alternatif/kısıtlı çıktıları görmek için):
  ```bash
  python3 main.py
  ```
- **Yönetici (`sudo`) yetkisiyle** (`dmesg`, sistem geneli `journalctl` ve `iotop` için tam erişim — **sunum ve üretim kullanımı için önerilir**):
  ```bash
  sudo python3 main.py
  ```

---

## Etkileşimli Menü Özeti

1. **Tam Rapor Oluştur (SysPulse + GitGuard)** — Sistem + Git analizlerini tek raporda birleştirir.
2. **SysPulse — Tüm Sistem Analizleri** — `dmesg`, `journalctl`, `htop`, `vmstat`, `iotop`.
3. **SysPulse — Tekil Sistem Analizi Seç / Canlı `htop`** — İstediğiniz tek aracı çalıştırır veya canlı `htop` açar.
4. **GitGuard — Git & GitHub Yönetimi ve Analizi** — `git init`, `status -s`, `branch`/`checkout -b`, son 10 commit grafiği, `stage + commit + push`, remote yönetimi ve tam Git raporu.
5. **Araç & Yetki Ön Kontrolü** — `shutil.which()` ile kurulu/eksik araç tablosu ve eksik paketler için tek satırlık `apt` komutu.
6. **Üretilen Markdown Raporlarını Listele ve Önizle (`reports/`)**
7. **Kaydedilen Timestamp'li Log Dosyalarını Listele ve Önizle (`logs/`)**

---

## Proje Klasör Yapısı ve Modül Özeti

```text
syspulse_gitguard/
├── main.py                       # Ana giriş noktası; etkileşimli terminal menüsünü başlatır
├── README.md                     # Proje dokümantasyonu, Ubuntu 26.04 kurulum ve kullanım rehberi
├── PRESENTATION_NOTES.md         # 12. Hafta Grup 10 canlı demo akışı, kavram notları ve S&C rehberi
├── requirements.txt              # Harici Python bağımlılığı olmadığını belirten bilgi dosyası
├── reports/                      # Üretilen zaman damgalı Markdown analiz raporları (*.md)
├── logs/                         # Kullanıcı isteğiyle kaydedilen timestamp'li terminal logları (*.log)
├── syspulse_gitguard/
│   ├── __init__.py               # Uygulama adı ve sürüm meta bilgileri
│   ├── models.py                 # AnalysisStatus rozetleri, CommandResult, SectionTable ve AnalysisSection
│   ├── runner.py                 # Güvenli subprocess yürütücü (shutil.which, timeout, UTF-8, sudo -n, istisna yakalama)
│   ├── syspulse.py               # dmesg, journalctl, htop, vmstat, iotop analizleri ve yetkisiz fallback'ler
│   ├── gitguard.py               # Git/GitHub etkileşimli işlemleri, branch/commit/merge analizi ve Türkçe stderr çevirisi
│   ├── reporter.py               # reports/ Markdown üretici, terminal ASCII tablo biçimlendirici ve logs/ kaydedici
│   └── menu.py                   # Renkli etkileşimli ana menü ve SysPulse / GitGuard alt menüleri
└── tests/
    ├── __init__.py               # Birim test paketi
    ├── test_runner.py            # Komut yürütücü, FileNotFoundError, PermissionError, timeout ve sudo testleri
    ├── test_syspulse.py          # dmesg, journalctl, htop, vmstat, iotop izole mock testleri
    ├── test_gitguard.py          # Git/GitHub akış, boş commit/onaysız push engeli ve Türkçe hata çeviri testleri
    └── test_reporter.py          # Markdown rapor, ASCII tablo ve logs/ kayıt dayanıklılık testleri
```

---

## Sunum Materyali

Canlı demo sırası, anlatılacak Linux/Git kavramları ve olası jüri soruları için [PRESENTATION_NOTES.md](PRESENTATION_NOTES.md) dosyasına bakın.

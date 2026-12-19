# SysPulse & GitGuard — 12. Hafta Grup 10 Sunum & Canlı Demo Notları

Bu belge, **VirtualBox üzerinde çalışan Ubuntu 26.04** terminalinde gerçekleştirilecek canlı sunum için adım adım akışı, teknik kavram anlatım noktalarını ve olası soru-cevapları içerir.

---

## 1. Sunum Öncesi Hazırlık Kontrol Listesi (2 Dakika)

Sunuma başlamadan hemen önce VirtualBox Ubuntu 26.04 terminalinde aşağıdakileri doğrulayın:

- [ ] Terminal yazı tipi boyutunu arkadan rahat okunacak şekilde büyütün (`Ctrl` + `+`).
- [ ] Paketlerin kurulu olduğunu kontrol edin:
  ```bash
  sudo apt update && sudo apt install -y python3 htop iotop procps util-linux systemd git
  ```
- [ ] Birim testlerinin temiz geçtiğini bir kez doğrulayın:
  ```bash
  python3 -m unittest discover -s tests -v
  ```
- [ ] Git demo için proje klasörünün veya örnek bir `/tmp/demo_repo` klasörünün hazır olduğundan emin olun (`git config --global user.name` ve `user.email` ayarlı olmalı).
- [ ] İsteğe bağlı olarak boş bir `/tmp/bos_klasor` oluşturun (`mkdir -p /tmp/bos_klasor`) — `git init` özelliğini canlı göstermek için idealdir.

---

## 2. Canlı Demo Akışı (Önerilen Sıra — ~8-10 Dakika)

### Aşama 1: Açılış ve Otomatik Birim Testleri (~1 dk)
1. Projenin amacını 2 cümleyle tanıtın:
   - *“SysPulse & GitGuard, yalnızca Python 3 standart kütüphanesiyle yazılmış, Ubuntu 26.04 üzerinde Linux performans analizini ve Git/GitHub iş akışını tek etkileşimli terminal menüsünde birleştiren, eksik araç ve yetki hatalarında çökmeyen bir araçtır.”*
2. Terminalde birim testlerini çalıştırın:
   ```bash
   python3 -m unittest discover -s tests -v
   ```
3. **Vurgulayın:** Testlerin tamamı `unittest.mock.patch` ile izole edilmiştir; gerçek Linux araçlarına, root yetkisine veya internete bağımlı olmadan eksik paket (`FileNotFoundError`) ve yetki hatası (`PermissionError`) dahil tüm senaryoları doğrular.

---

### Aşama 2: Standart Kullanıcı ile Dayanıklılık ve Yetkisiz Fallback Demosu (~1.5 dk)
1. Uygulamayı özellikle `sudo` **olmadan** başlatın:
   ```bash
   python3 main.py
   ```
2. **Menü `[5]` — Araç & Yetki Ön Kontrolü** seçeneğini açın:
   - `shutil.which()` ile 6 aracın (`dmesg`, `journalctl`, `htop`, `vmstat`, `iotop`, `git`) kurulu durumu, yolu ve ilgili `apt` paketinin tablo halinde gösterildiğini vurgulayın.
   - Root olmayan kullanıcı için gösterilen bilgilendirme uyarısına dikkat çekin.
3. **Menü `[3]` -> `[6]` (`iotop`)** veya **`[3]` -> `[1]` (`dmesg`)** çalıştırın:
   - Programın **çökmediğini**, `[YETKİ GEREKLİ]` rozetiyle anlaşılır Türkçe uyarı (`sudo python3 main.py`) verdiğini ve aynı ekranda **alternatif/kısıtlı çıktıyı** (`dmesg` için `/proc/version`, `kernel.dmesg_restrict`, VirtualBox DMI; `iotop` için `/proc/diskstats` ve `/proc/vmstat`) gösterdiğini vurgulayın.
4. `0` ile çıkın.

---

### Aşama 3: `sudo` ile Tam SysPulse Performans Analizi (~3 dk)
1. Uygulamayı yönetici yetkisiyle başlatın:
   ```bash
   sudo python3 main.py
   ```
2. **Menü `[2]` — SysPulse: Tüm Sistem Analizleri** seçeneğini çalıştırın:
   - İlerleme satırlarıyla sırayla `dmesg`, `journalctl`, `htop/ps`, `vmstat 1 3` ve `iotop` analizlerinin toplandığını izletin.
   - Ekranda oluşan **Genel Durum Özeti** ve her modülün **hizalanmış ASCII metrik/veri tablolarını** kısaca gezdirin.
   - Analiz sonunda `reports/syspulse_raporu_...md` dosyasının otomatik kaydedildiğini gösterin.
   - **"Çıktıyı timestamp'li log dosyasına (`logs/`) kaydetmek ister misiniz? [e/H]:"** sorusuna **`e`** yazarak `logs/` klasörüne timestamp'li `.log` kaydı oluşturun!
3. İsteğe bağlı olarak **Menü `[3]` -> `[4]` (`htop` Canlı)** açıp 3-5 saniye canlı CPU/RAM izleme ekranını gösterip `q` ile menüye zarifçe geri dönün.

---

### Aşama 4: GitGuard — Git & GitHub Etkileşimli Akışı (~3 dk)
1. **Menü `[4]` — GitGuard: Git & GitHub Yönetimi ve Analizi** seçeneğine girin.
2. *(Opsiyonel 20 sn)* Önce `/tmp/bos_klasor` yolunu girerek **"Bu klasörde Git deposu bulunamadı, `git init` başlatılsın mı?"** akışını gösterin (veya doğrudan mevcut proje/demo deposuyla devam edin).
3. GitGuard alt menüsünde sırasıyla şu seçenekleri gösterin:
   - **`[1]` Mevcut Durum (`git status -s`)**: Çalışma ağacındaki dosyaların Türkçe durum açıklamalarıyla tablo olarak görünmesi.
   - **`[2]` Branch Listele / Yeni Branch Oluştur & Geç**:
     - Yerel/uzak dallar tablosunu gösterin.
     - `[1]` ile `demo/grup10` gibi yeni bir branch oluşturup (`git checkout -b demo/grup10`) geçiş yapın.
   - **`[3]` Son 10 Commit Geçmişi (`git log --oneline --graph -n 10`)**: Grafikli commit geçmişini gösterin.
   - **`[4]` Stage + Commit + Push Akışı**:
     - Küçük bir değişiklik varsa (veya yeni bir dosya oluşturulduysa) `[1]` (`git add -A`) ile stage edin.
     - **Canlı Güvenlik Gösterisi 1 (Boş Mesaj Engeli):** Commit mesajı sorulduğunda önce **boş Enter** basın -> programın bunu kırmızı uyarıyla engellediğini gösterin! Sonra anlamlı bir mesaj (örn. `docs: grup 10 demo kaydi`) yazarak commit'i tamamlayın.
     - **Canlı Güvenlik Gösterisi 2 (Push Öncesi Dal Onayı):** Push sorusuna `e` deyin -> **Push Onay Özeti** tablosunun (remote adı, GitHub URL, gönderilecek branch ve çalıştırılacak `git push` komutu) çıktığını ve onay olmadan gönderim yapmadığını gösterin. *(İnternet/token hazırsa `e` ile gönderin, değilse `h` ile güvenli iptali gösterin.)*
   - **`[6]` Tam GitGuard Analiz Raporu**: Branch, Commit ve Merge analizlerinin tek seferde raporlandığını gösterin.

---

### Aşama 5: Üretilen Rapor ve Logların Önizlenmesi (~1 dk)
1. Ana menüden **`[6]` Üretilen Markdown Raporlarını Listele ve Önizle (`reports/`)** ile az önce oluşan `.md` raporunu açın.
2. Ana menüden **`[7]` Kaydedilen Log Dosyalarını Listele ve Önizle (`logs/`)** ile timestamp'li `.log` dosyasını gösterip `0` ile sunumu tamamlayın.

---

## 3. Sunumda Anlatılacak Linux & Git Kavramları (Konuşma Kartları)

### A) CPU & RAM Darboğazı (`vmstat` & `htop`)
- **`r` (Runnable Processes):** CPU çekirdek sayısından büyükse süreçler işlemci sırası bekliyor demektir (CPU darboğazı).
- **`b` (Blocked / Uninterruptible Sleep):** Disk veya G/Ç yanıtı bekleyen süreç sayısı; yüksekse depolama gecikmesi işaretidir.
- **`si` / `so` (Swap In / Swap Out):** Sıfırdan büyük sürekli değerler fiziksel RAM'in yetersiz kaldığını ve diske yoğun sayfalama (thrashing) yapıldığını gösterir.
- **`us` / `sy` / `id` / `wa` / `st`:**
  - `us`: Kullanıcı uygulamaları CPU yüzdesi.
  - `sy`: Çekirdek (kernel) sistem çağrıları yüzdesi.
  - `id`: Boşta (idle) kalan CPU.
  - `wa`: CPU'nun disk I/O beklerken harcadığı zaman (`%20+` disk darboğazı uyarısı).
  - `st` (Steal Time): **VirtualBox gibi sanallaştırılmış ortamlarda** ana makinenin (host) fiziksel CPU'yu başka işlere ayırması nedeniyle VM'nin beklediği oran.
- **`vmstat 1 3` İnceliği:** İlk satır sistem açılışından itibaren ortalamayı verir; bu yüzden kodumuz anlık darboğaz yorumlamasında **2. ve 3. örnekleri** esas alır.
- **`htop` ve `/proc`:** `htop` ncurses tabanlı etkileşimli bir TUI aracıdır; rapor ve tablo üretimi için `/proc/meminfo` (`MemAvailable`), `/proc/loadavg`, `/proc/uptime` ve `ps --sort=-%cpu / -%mem` kullanılır; isteyen kullanıcı menüden canlı `htop` açabilir.

### B) Disk I/O Analizi (`iotop`)
- **`iotop` Neden Root İster?** Süreç bazlı disk okuma/yazma verisini çekirdeğin `taskstats` / `netlink` arayüzünden okur; güvenlik nedeniyle Linux bu erişimi root (`CAP_NET_ADMIN`) ile sınırlar.
- **Yetkisiz Alternatif (Fallback):** Root yetkisi yoksa program çökmez; herkese açık `/proc/diskstats` blok aygıt sayaçlarını (okuma/yazma MiB), `/proc/vmstat` (`pgpgin`/`pgpgout`), varsa `iostat -dx` ve `ps` üzerinden `D` durumundaki süreçleri gösterir.

### C) Çekirdek (Kernel) Mesajları (`dmesg`)
- **Ring Buffer:** Linux çekirdeği donanım algılama, sürücü hataları, bellek yetersizliği (**OOM Killer**) ve disk I/O hatalarını bellek içi dairesel tamponda (ring buffer) tutar.
- **`kernel.dmesg_restrict=1`:** Ubuntu/Debian sistemlerinde standart kullanıcıların çekirdek adres ve bellek bilgilerini görmesini engellemek için varsayılan olarak etkindir.
- **Analizimizin Değeri:** Hata/uyarı seviyelerini (`--level=emerg,alert,crit,err,warn`) filtreler, OOM ve disk I/O hatalarına özel çözüm önerisi üretir ve VirtualBox `vboxguest` izlerini saptar. Yetki yoksa `/proc/version`, `dmesg_restrict`, DMI model ve okunabilen `journalctl -k` / `/var/log/kern.log` bilgilerini yedek olarak sunar.

### D) Systemd Günlükleri (`journalctl`)
- **Merkezi İkili Günlük (Journal):** Modern Ubuntu'da servisler, çekirdek ve kullanıcı oturumu günlükleri `systemd-journald` altında toplanır.
- **`-b -p err..emerg`:** Yalnızca mevcut açılıştaki (`-b`) hata ve kritik düzeydeki kayıtları getirir; kodumuz en çok hata üreten servis/bileşenleri sayar ve `systemctl --failed` ile çökmüş servisleri listeler.
- **Kısıtlı Görünürlük Tespiti:** Standart kullanıcıda `journalctl` çıkış kodu `0` dönse bile `stderr`'de *"not seeing messages from other users"* uyarısı verir; kodumuz bunu yakalayarak `systemd-journal` / `adm` grup önerisi üretir.

### E) Git Branch / Commit / Merge & GitHub Akışı (`GitGuard`)
- **Depo Yaşam Döngüsü:** Klasörde `.git` yoksa `git init` başlatma, `git status -s` ile kısa durum kodlarını (`??`, `M `, ` M`, `UU`) Türkçeye çevirme.
- **Dal (Branch) Güvenliği:** `git check-ref-format --branch` ile geçersiz dal adları engellenir; `git checkout -b` ile izole çalışma dalı açılır.
- **Commit & Push Korumaları:** Boş commit mesajı hem arayüzde hem iş mantığında reddedilir; push öncesi `remote`, `URL`, `branch` ve `git push -u` komutu özet tabloda gösterilip açık onay alınır.
- **Merge & Çakışma Analizi:** `MERGE_HEAD` varlığı, `git diff --diff-filter=U` çakışan dosyalar ve `git branch --no-merged` birleştirilmemiş dallar otomatik raporlanır.

---

## 4. Olası Soru-Cevaplar (Jüri / Hoca Hazırlığı)

**S1: Neden `psutil`, `rich` veya `GitPython` gibi harici kütüphaneler kullanmadınız?**  
**C:** Proje kuralımız minimum bağımlılık ve yüksek taşınabilirlikti. Yalnızca Python 3 standart kütüphanesi (`subprocess`, `shutil`, `pathlib`, `re`, `dataclasses`, `unittest`) kullanarak `pip` veya sanal ortam (venv) kurulumuna gerek kalmadan herhangi bir Ubuntu/Debian makinede doğrudan `python3 main.py` ile çalışmasını sağladık.

**S2: `subprocess` çağrılarında güvenliği ve kararlılığı nasıl sağladınız?**  
**C:** Hiçbir yerde `shell=True` kullanmadık; tüm argümanlar liste olarak geçilir (komut enjeksiyonuna karşı korumalı). Her çağrıda `timeout`, `encoding='utf-8'`, `errors='replace'` ve tutarlı ayrıştırma için `LC_ALL=C` kullanıyoruz. `FileNotFoundError`, `PermissionError`, `TimeoutExpired`, `SubprocessError` ve `OSError` yakalanarak çökme tamamen engellendi.

**S3: `git push` HTTPS parola sorarsa `subprocess` neden kilitlenmiyor?**  
**C:** Git komutlarını `GIT_TERMINAL_PROMPT=0` ortam değişkeniyle çalıştırıyoruz. Kimlik bilgisi eksikse Git sonsuza kadar beklemeden hemen hata döner; `translate_git_error()` fonksiyonumuz bu `stderr` çıktısını temizleyip kullanıcıya PAT / SSH yapılandırma önerisini Türkçe olarak gösterir.

**S4: `htop` etkileşimli bir ekran aracı, bunun çıktısını Markdown rapora nasıl aldınız?**  
**C:** `htop` ncurses tabanlı olduğu için doğrudan stdout tablosu vermez. Biz iki katmanlı çözdük: (1) Rapor ve tablo üretimi için `shutil.which("htop")` ve `htop --version` kontrolünün yanında `/proc/meminfo`, `/proc/loadavg`, `/proc/uptime`, `ps` ve `top -b -n 1` ile `htop` eşdeğeri kaynak/süreç tabloları ürettik; (2) menüye doğrudan canlı `htop` oturumu başlatan ayrı bir seçenek ekledik.

**S5: `iotop` veya `dmesg` yetki hatası verdiğinde neden boş ekran yerine başka veriler çıkıyor?**  
**C:** Sistem yöneticisinin araç yetkisiz olsa bile elinin boş dönmemesi için iki aşamalı tasarım yaptık: Durumu dürüstçe `[YETKİ GEREKLİ]` olarak işaretliyoruz, Türkçe `sudo` çözümünü veriyoruz ve ek olarak root gerektirmeyen alternatif kaynaklardan (`/proc/diskstats`, `/proc/vmstat`, `/proc/version`, `dmesg_restrict`, `journalctl -k/--user`) kısıtlı özet sunuyoruz.

**S6: `reports/` ile `logs/` arasındaki fark nedir?**  
**C:** `reports/` klasörü proje gereksinimi olarak her analizde zengin GitHub Flavored **Markdown (`.md`)** raporları (tablolar, daraltılabilir `<details>` ham çıktılar) üretir. `logs/` klasörü ise kullanıcının analiz sonunda kendi tercihiyle (`[e/H]`) kaydedebildiği, ANSI renk kodundan arındırılmış, terminalde `less`/`grep` ile kolayca incelenebilen timestamp'li **düz metin (`.log`)** kayıtları içindir.

**S7: Birim testleriniz gerçek `vmstat`, `iotop` veya `git` kurulu olmayan bir bilgisayarda çalışır mı?**  
**C:** Evet. `tests/` altındaki 4 test modülünün tamamı (`test_runner.py`, `test_syspulse.py`, `test_gitguard.py`, `test_reporter.py`) `unittest.mock.patch` ile izole edilmiştir. Gerçek sistem araçlarına, root yetkisine veya internete ihtiyaç duymadan `python3 -m unittest discover -s tests -v` ile her ortamda deterministik olarak çalışır.

**S8: Projeyi geliştirseydiniz bir sonraki adım ne olurdu?**  
**C:** (1) Belirli aralıklarla otomatik rapor üreten `cron`/`systemd timer` modu, (2) iki farklı zaman damgalı rapor arasında CPU/RAM/disk eğilim karşılaştırması (diff), (3) kritik OOM veya merge çakışması durumunda webhook/e-posta bildirimi eklenebilir.

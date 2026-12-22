# SysPulse — journalctl Günlük Analiz Raporu

> **Oluşturan:** SysPulse & GitGuard v1.0.0  
> **Oluşturulma Zamanı:** 2026-12-22 15:15:25

## Sistem Bağlamı

| Alan | Değer |
| --- | --- |
| Sunucu (Hostname) | fikret-arda-konya-VirtualBox |
| İşletim Sistemi | Ubuntu 26.04.1 LTS |
| Çekirdek (Kernel) | 7.0.0-48-generic |
| Mimari | x86_64 |
| Kullanıcı / Yetki | root (sudo) |
| Python Sürümü | 3.14.4 |

## Genel Durum Özeti

| Kategori | Modül | Durum | Özet |
| --- | --- | --- | --- |
| SysPulse | Systemd Günlük Analizi (journalctl) | [UYARI] | Mevcut açılışta 35 hata kaydı, 30 uyarı kaydı ve 0 başarısız servis tespit edildi. |

---

## 1. SysPulse — Systemd Günlük Analizi (journalctl)

- **Durum:** `[UYARI]` (Uyarı)
- **Özet:** Mevcut açılışta 35 hata kaydı, 30 uyarı kaydı ve 0 başarısız servis tespit edildi.
- **Zaman:** 2026-12-22 15:15:25
- **Kullanılan Komut:** `journalctl -b -p err..emerg --no-pager -n 50`

### Temel Metrikler

| Metrik | Değer |
| --- | --- |
| Hata/Kritik Kayıt (err..emerg) | 35 |
| Uyarı Kaydı (warning) | 30 |
| Başarısız Systemd Servisi | 0 |
| Görünürlük | Tam |

### Uyarılar

- Mevcut açılışta 35 adet hata/kritik (err..emerg) kaydı bulundu.

### Öneriler

- Hata üreten servisleri incelemek için: journalctl -u <servis_adı> -b

#### En Çok Hata Üreten Servisler / Bileşenler

| Servis / Bileşen | Hata Sayısı |
| --- | --- |
| kernel | 14 |
| systemd | 13 |
| gdm-password] | 4 |
| gdm-autologin] | 1 |
| rsyslogd | 1 |
| gdm3 | 1 |
| chronyd | 1 |

#### Son Hata Kayıtları (err..emerg)

| # | Günlük Satırı |
| --- | --- |
| 1 | Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-resolved.service: Watchdog timeout (limit 3min)! |
| 2 | Dec 22 14:56:56 fikret-arda-konya-VirtualBox rsyslogd[1276]: get tty for session '2' failed with [61]:No data available  [v8.2512.0] |
| 3 | Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-oomd.service: Watchdog timeout (limit 3min)! |
| 4 | Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-logind.service: Watchdog timeout (limit 3min)! |
| 5 | Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: snapd.service: Watchdog timeout (limit 5min)! |
| 6 | Dec 22 14:56:56 fikret-arda-konya-VirtualBox kernel: watchdog: BUG: soft lockup - CPU#2 stuck for 308s! [swapper/2:0] |
| 7 | Dec 22 14:57:05 fikret-arda-konya-VirtualBox gdm-password][11680]: gkr-pam: unable to locate daemon control file |
| 8 | Dec 22 14:57:05 fikret-arda-konya-VirtualBox gdm3[1507]: GLib: Source ID 96 was not found when attempting to remove it |
| 9 | Dec 22 14:57:07 fikret-arda-konya-VirtualBox systemd[1549]: Failed to start update-notifier-crash.service - Notification regarding a crash report. |
| 10 | Dec 22 15:09:22 fikret-arda-konya-VirtualBox gdm-password][15477]: gkr-pam: unable to locate daemon control file |
| 11 | Dec 22 15:09:23 fikret-arda-konya-VirtualBox systemd[1549]: Failed to start app-gnome-snap\x2duserd\x2dautostart-15866.scope - Application launched by gnome-ses |
| 12 | Dec 22 15:13:08 fikret-arda-konya-VirtualBox chronyd[1324]: Could not connect to [2620:2d:4000:1::2123]:4460 (1.ntp.ubuntu.com) : Connection refused |

### Ham Çıktı Özetleri

<details>
<summary>journalctl -b -p err..emerg (son 20 satır)</summary>

```text
... (15 satır kısaltıldı)
Dec 22 14:01:16 fikret-arda-konya-VirtualBox kernel: rcu: RCU grace-period kthread stack dump:
Dec 22 14:01:16 fikret-arda-konya-VirtualBox kernel: rcu: Stack dump where RCU GP kthread last ran:
Dec 22 14:05:00 fikret-arda-konya-VirtualBox gdm-password][5270]: gkr-pam: unable to locate daemon control file
Dec 22 14:05:04 fikret-arda-konya-VirtualBox systemd[1549]: Failed to start update-notifier-crash.service - Notification regarding a crash report.
Dec 22 14:14:46 fikret-arda-konya-VirtualBox gdm-password][8642]: gkr-pam: unable to locate daemon control file
Dec 22 14:14:47 fikret-arda-konya-VirtualBox systemd[1549]: Failed to start app-gnome-snap\x2duserd\x2dautostart-9041.scope - Application launched by gnome-session-service.
Dec 22 14:56:56 fikret-arda-konya-VirtualBox kernel: watchdog: BUG: soft lockup - CPU#3 stuck for 307s! [snapd:1312]
Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-udevd.service: Watchdog timeout (limit 3min)!
Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-resolved.service: Watchdog timeout (limit 3min)!
Dec 22 14:56:56 fikret-arda-konya-VirtualBox rsyslogd[1276]: get tty for session '2' failed with [61]:No data available  [v8.2512.0]
Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-oomd.service: Watchdog timeout (limit 3min)!
Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: systemd-logind.service: Watchdog timeout (limit 3min)!
Dec 22 14:56:56 fikret-arda-konya-VirtualBox systemd[1]: snapd.service: Watchdog timeout (limit 5min)!
Dec 22 14:56:56 fikret-arda-konya-VirtualBox kernel: watchdog: BUG: soft lockup - CPU#2 stuck for 308s! [swapper/2:0]
Dec 22 14:57:05 fikret-arda-konya-VirtualBox gdm-password][11680]: gkr-pam: unable to locate daemon control file
Dec 22 14:57:05 fikret-arda-konya-VirtualBox gdm3[1507]: GLib: Source ID 96 was not found when attempting to remove it
Dec 22 14:57:07 fikret-arda-konya-VirtualBox systemd[1549]: Failed to start update-notifier-crash.service - Notification regarding a crash report.
Dec 22 15:09:22 fikret-arda-konya-VirtualBox gdm-password][15477]: gkr-pam: unable to locate daemon control file
Dec 22 15:09:23 fikret-arda-konya-VirtualBox systemd[1549]: Failed to start app-gnome-snap\x2duserd\x2dautostart-15866.scope - Application launched by gnome-session-service.
Dec 22 15:13:08 fikret-arda-konya-VirtualBox chronyd[1324]: Could not connect to [2620:2d:4000:1::2123]:4460 (1.ntp.ubuntu.com) : Connection refused
```

</details>

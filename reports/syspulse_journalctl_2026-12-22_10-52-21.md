# SysPulse — journalctl Günlük Analiz Raporu

> **Oluşturan:** SysPulse & GitGuard v1.0.0  
> **Oluşturulma Zamanı:** 2026-12-22 10:52:21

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
| SysPulse | Systemd Günlük Analizi (journalctl) | [UYARI] | Mevcut açılışta 4 hata kaydı, 31 uyarı kaydı ve 0 başarısız servis tespit edildi. |

---

## 1. SysPulse — Systemd Günlük Analizi (journalctl)

- **Durum:** `[UYARI]` (Uyarı)
- **Özet:** Mevcut açılışta 4 hata kaydı, 31 uyarı kaydı ve 0 başarısız servis tespit edildi.
- **Zaman:** 2026-12-22 10:52:21
- **Kullanılan Komut:** `journalctl -b -p err..emerg --no-pager -n 50`

### Temel Metrikler

| Metrik | Değer |
| --- | --- |
| Hata/Kritik Kayıt (err..emerg) | 4 |
| Uyarı Kaydı (warning) | 31 |
| Başarısız Systemd Servisi | 0 |
| Görünürlük | Tam |

### Uyarılar

- Mevcut açılışta 4 adet hata/kritik (err..emerg) kaydı bulundu.

### Öneriler

- Hata üreten servisleri incelemek için: journalctl -u <servis_adı> -b

#### En Çok Hata Üreten Servisler / Bileşenler

| Servis / Bileşen | Hata Sayısı |
| --- | --- |
| kernel | 3 |
| gdm-autologin] | 1 |

#### Son Hata Kayıtları (err..emerg)

| # | Günlük Satırı |
| --- | --- |
| 1 | Dec 22 10:38:56 fikret-arda-konya-VirtualBox kernel: vmwgfx 0000:00:02.0: [drm] *ERROR* vmwgfx seems to be running on an unsupported hypervisor. |
| 2 | Dec 22 10:38:56 fikret-arda-konya-VirtualBox kernel: vmwgfx 0000:00:02.0: [drm] *ERROR* This configuration is likely broken. |
| 3 | Dec 22 10:38:56 fikret-arda-konya-VirtualBox kernel: vmwgfx 0000:00:02.0: [drm] *ERROR* Please switch to a supported graphics device to avoid problems. |
| 4 | Dec 22 10:38:59 fikret-arda-konya-VirtualBox gdm-autologin][1511]: gkr-pam: couldn't unlock the login keyring. |

### Ham Çıktı Özetleri

<details>
<summary>journalctl -b -p err..emerg (son 20 satır)</summary>

```text
Dec 22 10:38:56 fikret-arda-konya-VirtualBox kernel: vmwgfx 0000:00:02.0: [drm] *ERROR* vmwgfx seems to be running on an unsupported hypervisor.
Dec 22 10:38:56 fikret-arda-konya-VirtualBox kernel: vmwgfx 0000:00:02.0: [drm] *ERROR* This configuration is likely broken.
Dec 22 10:38:56 fikret-arda-konya-VirtualBox kernel: vmwgfx 0000:00:02.0: [drm] *ERROR* Please switch to a supported graphics device to avoid problems.
Dec 22 10:38:59 fikret-arda-konya-VirtualBox gdm-autologin][1511]: gkr-pam: couldn't unlock the login keyring.
```

</details>

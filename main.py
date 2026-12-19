#!/usr/bin/env python3
"""SysPulse & GitGuard ana giriş noktası.

VirtualBox üzerinde çalışan Ubuntu/Debian Linux terminallerinde
etkileşimli menü üzerinden sistem analizi ve Git raporlaması yapar.
"""

from __future__ import annotations

import sys

from syspulse_gitguard.menu import run_interactive_menu


def main() -> int:
    """Uygulamayı güvenli biçimde başlatır."""
    try:
        run_interactive_menu()
        return 0
    except KeyboardInterrupt:
        print("\nİşlem kullanıcı tarafından iptal edildi.")
        return 0
    except Exception as exc:  # Son güvenlik ağı: beklenmeyen hatada bile çökme mesajı Türkçe olsun.
        print(f"\n[HATA] Beklenmeyen bir durum oluştu: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

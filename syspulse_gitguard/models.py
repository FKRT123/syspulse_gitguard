"""SysPulse & GitGuard veri modelleri ve durum sabitleri."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple


class AnalysisStatus(str, Enum):
    """Analiz ve komut yürütme sonuç durumları."""

    OK = "Başarılı"
    WARNING = "Uyarı"
    PERMISSION_DENIED = "Yetki Gerekli"
    MISSING_TOOL = "Komut Eksik"
    ERROR = "Hata"
    NOT_APPLICABLE = "Uygulanamaz"

    @property
    def badge(self) -> str:
        """Markdown ve terminal çıktısı için okunaklı durum rozeti."""
        badges = {
            AnalysisStatus.OK: "[BAŞARILI]",
            AnalysisStatus.WARNING: "[UYARI]",
            AnalysisStatus.PERMISSION_DENIED: "[YETKİ GEREKLİ]",
            AnalysisStatus.MISSING_TOOL: "[KOMUT EKSİK]",
            AnalysisStatus.ERROR: "[HATA]",
            AnalysisStatus.NOT_APPLICABLE: "[UYGULANAMAZ]",
        }
        return badges[self]


@dataclass
class CommandResult:
    """Güvenli komut yürütücüsünün standart dönüş nesnesi."""

    command: List[str]
    returncode: Optional[int]
    stdout: str
    stderr: str
    status: AnalysisStatus
    duration_sec: float = 0.0
    warning_tr: str = ""
    hint_tr: str = ""
    used_sudo: bool = False

    @property
    def ok(self) -> bool:
        return self.status == AnalysisStatus.OK and self.returncode == 0

    @property
    def command_str(self) -> str:
        prefix = "sudo " if self.used_sudo else ""
        return prefix + " ".join(self.command)


@dataclass
class SectionTable:
    """Markdown raporunda tablo olarak gösterilecek veri yapısı."""

    title: str
    headers: List[str]
    rows: List[List[str]] = field(default_factory=list)
    empty_message: str = "Kayıt bulunamadı."


@dataclass
class AnalysisSection:
    """Tek bir SysPulse veya GitGuard analiz modülünün yapılandırılmış sonucu."""

    key: str
    title: str
    category: str  # "SysPulse" veya "GitGuard"
    status: AnalysisStatus
    summary: str
    metrics: Dict[str, str] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    tables: List[SectionTable] = field(default_factory=list)
    raw_outputs: List[Tuple[str, str]] = field(default_factory=list)
    command_used: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

#!/usr/bin/env python3
"""CENT-S kayıt takipçisi.

CISIA'nın resmî CENT-S takvimini (testcisia.it) kontrol eder ve şu durumlarda
Mac bildirimi gönderir:
  1. Takvime yeni bir CENT-S oturumu (yeni tarih/üniversite) eklendiğinde,
  2. Bir oturumda kayıt (booking) açıldığında — yani durum "BOOKINGS CLOSED" /
     "NOT LONGER AVAILABLE" dışında bir şeye döndüğünde.

Kullanım:
  python3 izleyici.py            # bir kez kontrol et
  python3 izleyici.py --durum    # takvimdeki tüm oturumları listele
  python3 izleyici.py --test     # deneme bildirimi gönder
  python3 izleyici.py --kur      # her dakika otomatik çalıştır (launchd)
  python3 izleyici.py --kaldir   # otomatik çalıştırmayı kapat

Yalnızca Python standart kütüphanesi kullanılır.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

URL = "https://testcisia.it/calendario.php?tolc=cents&l=gb&lingua=inglese"
KAPALI = {"BOOKINGS CLOSED", "NOT LONGER AVAILABLE"}

# launchd, Masaüstü klasörüne erişemeyebilir; bu yüzden durum ve kurulu kopya burada tutulur.
# GitHub'da çalışırken VERI_YOLU ile depo klasörü verilir.
VERI_DIR = Path(os.environ.get("VERI_YOLU")
                or Path.home() / "Library" / "Application Support" / "TakvimIzleyici")
DURUM = VERI_DIR / "durum.json"
LOG = VERI_DIR / "log.txt"
ETIKET = "com.takvim-izleyici"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{ETIKET}.plist"
ARALIK_SN = 60


def log(msg):
    VERI_DIR.mkdir(parents=True, exist_ok=True)
    satir = f"{datetime.now():%Y-%m-%d %H:%M} {msg}"
    print(satir)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(satir + "\n")


def whatsapp(metin):
    """CallMeBot üzerinden WhatsApp mesajı. WA_TELEFON ve WA_APIKEY tanımlıysa çalışır."""
    tel, anahtar = os.environ.get("WA_TELEFON"), os.environ.get("WA_APIKEY")
    if not (tel and anahtar):
        return
    sorgu = urllib.parse.urlencode({"phone": tel, "text": metin, "apikey": anahtar})
    try:
        with urllib.request.urlopen(f"https://api.callmebot.com/whatsapp.php?{sorgu}", timeout=30) as r:
            cevap = r.read().decode("utf-8", errors="ignore")
        if r.status != 200 or "error" in cevap.lower():
            log(f"WhatsApp gönderilemedi: {re.sub(r'<[^>]+>', ' ', cevap)[:200]}")
    except Exception as e:
        log(f"WhatsApp gönderilemedi: {e}")


def telegram(metin):
    """Telegram botu ile mesaj. TG_TOKEN ve TG_CHAT_ID tanımlıysa çalışır."""
    token, sohbet = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT_ID")
    if not (token and sohbet):
        return
    veri = urllib.parse.urlencode({"chat_id": sohbet, "text": metin,
                                   "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage",
                                    data=veri, timeout=30) as r:
            if not json.loads(r.read()).get("ok"):
                log("Telegram gönderilemedi.")
    except Exception as e:
        log(f"Telegram gönderilemedi: {type(e).__name__}")


def bildir(baslik, mesaj):
    telegram(f"{baslik}\n{mesaj}\n{URL}")
    whatsapp(f"*{baslik}*\n{mesaj}\n{URL}")
    if sys.platform != "darwin":
        return

    def q(s):
        return s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(
        ["osascript", "-e",
         f'display notification "{q(mesaj)}" with title "{q(baslik)}" sound name "Glass"'],
        check=False,
    )


def oturumlari_cek():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        sayfa = r.read().decode("utf-8", errors="ignore")
    m = re.search(r'(?s)<table id="calendario".*?<tbody>(.*?)</table>', sayfa)
    if not m:
        raise RuntimeError("Takvim tablosu bulunamadı — sayfa yapısı değişmiş olabilir.")
    oturumlar = {}
    for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", m.group(1)):
        hucre = [html.unescape(re.sub(r"<[^>]+>", "", td)).strip()
                 for td in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
        if len(hucre) < 8:
            continue
        o = dict(zip(["format", "universite", "bolge", "sehir", "son_kayit",
                      "kontenjan", "durum", "tarih"], hucre))
        anahtar = f'{o["tarih"]}|{o["format"]}|{o["universite"]}|{o["sehir"]}'
        oturumlar[anahtar] = o
    return oturumlar


def acik_mi(o):
    return o["durum"].upper() not in KAPALI


def ozet(o):
    return f'{o["tarih"]} · {o["format"]} · {o["sehir"]} ({o["universite"]})'


def kontrol():
    try:
        yeni = oturumlari_cek()
    except Exception as e:
        log(f"HATA: {e}")
        return 1

    if not DURUM.exists():
        DURUM.parent.mkdir(parents=True, exist_ok=True)
        DURUM.write_text(json.dumps(yeni, ensure_ascii=False, indent=1), encoding="utf-8")
        acik = [o for o in yeni.values() if acik_mi(o)]
        log(f"İlk çalışma: {len(yeni)} oturum kaydedildi, {len(acik)} tanesi şu an açık.")
        if acik:
            bildir("CENT-S: kayıt açık", f"{len(acik)} oturumda kayıt şu an açık. {ozet(acik[0])}")
        return 0

    eski = json.loads(DURUM.read_text(encoding="utf-8"))
    eklenen = [o for k, o in yeni.items() if k not in eski]
    acilan = [o for k, o in yeni.items()
              if acik_mi(o) and (k not in eski or not acik_mi(eski[k]))]

    if acilan:
        bildir("CENT-S kaydı açıldı!",
               f"{len(acilan)} oturum: {ozet(acilan[0])}" + (" ve diğerleri" if len(acilan) > 1 else ""))
        for o in acilan:
            log(f"KAYIT AÇIK: {ozet(o)} — durum: {o['durum']}, kontenjan: {o['kontenjan']}, son kayıt: {o['son_kayit']}")
    yalniz_yeni = [o for o in eklenen if o not in acilan]
    if yalniz_yeni:
        bildir("CENT-S: takvime yeni oturum eklendi",
               f"{len(yalniz_yeni)} yeni oturum: {ozet(yalniz_yeni[0])}")
        for o in yalniz_yeni:
            log(f"YENİ OTURUM: {ozet(o)} — durum: {o['durum']}")
    if not acilan and not yalniz_yeni:
        log(f"Değişiklik yok ({len(yeni)} oturum).")

    DURUM.write_text(json.dumps(yeni, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def durum_yaz():
    for o in sorted(oturumlari_cek().values(),
                    key=lambda o: datetime.strptime(o["tarih"], "%d/%m/%Y")):
        print(f'{"AÇIK  " if acik_mi(o) else "kapalı"}  {ozet(o)}  — {o["durum"]}')


def kur():
    VERI_DIR.mkdir(parents=True, exist_ok=True)
    hedef = VERI_DIR / "izleyici.py"
    shutil.copy2(__file__, hedef)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{ETIKET}</string>
  <key>ProgramArguments</key>
  <array><string>/usr/bin/python3</string><string>{hedef}</string></array>
  <key>StartInterval</key><integer>{ARALIK_SN}</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{VERI_DIR / 'launchd.out'}</string>
  <key>StandardErrorPath</key><string>{VERI_DIR / 'launchd.err'}</string>
</dict>
</plist>
""", encoding="utf-8")
    subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
    subprocess.run(["launchctl", "load", str(PLIST)], check=True)
    print(f"Kuruldu: her {ARALIK_SN // 60} dakikada bir kontrol edilecek.\nKayıt: {LOG}")


def kaldir():
    if PLIST.exists():
        subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
        PLIST.unlink()
    print("Otomatik kontrol kapatıldı.")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--durum":
        durum_yaz()
    elif arg == "--test":
        bildir("Takvim izleyici", "Deneme bildirimi — sistem çalışıyor.")
    elif arg == "--kur":
        kur()
    elif arg == "--kaldir":
        kaldir()
    else:
        sys.exit(kontrol())

#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp[cli]>=1.2"]
# ///
"""
Reddit MCP sunucusu: secilen bir subreddit'in en iyi gonderilerini ceker ve
Claude'un (veya baska bir MCP istemcisinin) okuyup rapora cevirmesini saglar.

reddit_cek.py'ye dokunmaz; onu arka planda calistirir ve urettigi dosyalari
Claude'un okuyabilecegi parcalar halinde sunar.

Araclar:
  veri_cek         -> cekimi ARKA PLANDA baslatir (varsayilan: son 1 yil, en iyi 100)
  cekim_durumu     -> cekim ne durumda, son log satirlari, dosyalar
  veri_setleri     -> diskte hangi subreddit/donem verileri var
  veri_ozeti       -> sayilar, tarih araligi, aylik dagilim, etiketler, en populer basliklar
  gonderileri_oku  -> gonderileri TUM yorumlariyla puana gore sayfa sayfa okur
  gonderi_oku      -> tek gonderi; cok yorumlu gonderilerin devamini okur
  not_kaydet       -> okunan her sayfadan cikarilan notlari diske yazar
  notlari_oku      -> tum notlari + hangi gonderilerin okunmadigini dondurur
  rapor_kaydet     -> hazirlanan raporu .md olarak veri klasorune yazar

  cekim_bekle      -> cekim bitene kadar (en fazla ~45 sn) bekler; sohbetten ilerleme izlemek icin
  talimat          -> "notla" veya "raporla" asamasinin adim adim talimatini dondurur

Komutlar (prompt) - tarayicida iki sohbetli akis:
  reddit_notla     -> (Haiku ile) veriyi cek, hepsini 10'ar 10'ar oku, notla, devir linki ver
  reddit_raporla   -> (Opus / Sonnet ile) sadece notlardan saglik odakli Turkce rapor yaz

Calistirma:
  Yerel (Claude Code / Desktop):  python reddit_mcp.py            (stdio)
  Uzak  (claude.ai connector):    python reddit_mcp.py --http     (PORT, MCP_YOLU ortam degiskenleri)

Kurulum:
  pip install "mcp[cli]"
  Bu dosyayi reddit_cek.py ile AYNI klasore koy.

Istege bagli ortam degiskenleri:
  REDDIT_CEKICI   -> reddit_cek.py'nin yolu (varsayilan: bu dosyanin yani)
  REDDIT_VERI_DIR -> verilerin yazilacagi klasor (varsayilan: bu dosyanin klasoru)

ONEMLI: MCP stdio uzerinden konusur, yani bu dosyada print() KULLANMA;
stdout'a yazilan her sey protokolu bozar. Cekici script ayri surec olarak
calisir ve ciktisi cekim.log dosyasina gider.
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import threading
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote

try:  # mcp 2.x
    from mcp.server import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

BURASI = Path(__file__).resolve().parent
CEKICI = Path(os.environ.get("REDDIT_CEKICI", BURASI / "reddit_cek.py"))
VERI_DIR = Path(os.environ.get("REDDIT_VERI_DIR", BURASI))
SILINMIS = ("[deleted]", "[removed]")

mcp = _Server(
    "reddit",
    instructions=(
        "Secilen subreddit'in en iyi gonderilerini (varsayilan: son 1 yil, en iyi 100) "
        "yorumlariyla ceker ve okur. Tum araclar subreddit, gun ve top ile ayni veri "
        "setini secer; varsayilanlari degistirdiysen hepsinde ayni degerleri kullan. "
        "Kullanici bir subreddit'i notlamak/okumak isterse ONCE talimat(asama='notla'), "
        "raporlamak isterse ONCE talimat(asama='raporla') cagir ve donen talimata adim adim uy. "
        "Veri buyuk olabilir: "
        "once veri_ozeti ile genel tabloya bak, sonra gonderileri_oku ile "
        "sayfa sayfa ve 'ara' filtresiyle hedefli oku. Cekim uzun surer; "
        "veri_cek hemen doner, ilerlemeyi cekim_durumu ile izle."
    ),
)

_islemler: dict[Path, subprocess.Popen] = {}
_onbellek: dict[Path, tuple[float, list]] = {}
_not_kilidi = threading.Lock()  # paralel okuyucu ajanlar ayni dosyaya yazar


# ---------------------------------------------------------------- yardimcilar
class Hata(ValueError):
    pass


def _sub(subreddit: str) -> str:
    ad = re.sub(r"^/?r/", "", (subreddit or "").strip(), flags=re.I).strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", ad):
        raise Hata(f"Gecersiz subreddit adi: {subreddit!r} (orn. 'Rosacea' veya 'r/Rosacea')")
    return ad


def _klasor(subreddit: str, gun: int, top: int) -> Path:
    # reddit_cek.py'deki klasor_adi() ile ayni kural
    sub = _sub(subreddit).lower()
    return VERI_DIR / (f"{sub}_{gun}g_top{top}" if top > 0 else f"{sub}_{gun}g_hepsi")


def _tarih(ts) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts or 0))


def _boyut(p: Path) -> str:
    b = p.stat().st_size
    return f"{b / 1e6:.1f} MB" if b >= 1e5 else f"{b / 1e3:.0f} KB"


def _kayitlar(klasor: Path) -> list | None:
    """ham.jsonl'i yukler (puana gore sirali); dosya degismediyse onbellekten."""
    ham = klasor / "ham.jsonl"
    if not ham.exists():
        return None
    mtime = ham.stat().st_mtime
    if klasor in _onbellek and _onbellek[klasor][0] == mtime:
        return _onbellek[klasor][1]
    kayitlar = []
    with open(ham, encoding="utf-8") as f:
        for satir in f:
            try:
                kayitlar.append(json.loads(satir))
            except json.JSONDecodeError:
                pass  # yazilirken okunan yarim satir
    kayitlar.sort(key=lambda p: -(p.get("score") or 0))
    _onbellek[klasor] = (mtime, kayitlar)
    return kayitlar


def _veri_yok(klasor: Path) -> str:
    return (f"Bu veri seti henuz yok ({klasor.name}/ham.jsonl bulunamadi). Once ayni "
            f"subreddit/gun/top ile veri_cek calistir ya da veri_setleri ile mevcutlara bak.")


def _calisiyor_mu(klasor: Path) -> bool:
    p = _islemler.get(klasor)
    return p is not None and p.poll() is None


# ---------------------------------------------------------------- araclar
@mcp.tool()
def veri_cek(subreddit: str, gun: int = 365, top: int = 100, toplu: bool = False,
             min_yorum_puani: int = 1, yenile: bool = False) -> str:
    """Secilen subreddit'in gonderi + yorumlarini Arctic Shift arsivinden cekmeyi ARKA PLANDA baslatir ve hemen doner.

    Once donemdeki tum gonderilerin listesini alir, puana gore en iyi `top` tanesini
    secer, sonra sadece onlarin yorumlarini ceker. Ilerlemeyi cekim_durumu ile izle.
    Yarida kalan cekim ayni parametrelerle tekrar cagrilinca kaldigi yerden devam eder.

    subreddit: orn. "Rosacea" veya "r/Rosacea".
    gun: kac gun geriye gidilsin (365 = 1 yil). Cok buyuk subreddit'lerde
        (gunde binlerce gonderi) gonderi listesi uzun surer; gunu kucult.
    top: puana gore en iyi N gonderi (varsayilan 100; 0 = hepsi).
    toplu: donemdeki TUM yorumlari toplu ceker; sadece top=0 veya cok buyuk top icin mantikli.
    min_yorum_puani: ai_icin.txt'de bu puanin altindaki yorumlar atlanir.
    yenile: True ise bu veri setinin eski klasoru yedeklenip (silinmez, yeniden adlandirilir)
        sifirdan cekilir. Script ara dosyalari onbellekte tuttugu icin, haftalar sonra
        guncel veri istiyorsan yenile=True kullan.
    """
    try:
        sub = _sub(subreddit)
        klasor = _klasor(sub, gun, top)
    except Hata as e:
        return str(e)
    if _calisiyor_mu(klasor):
        return f"r/{sub} icin bu cekim zaten calisiyor (PID {_islemler[klasor].pid}). cekim_durumu ile izle."
    if not CEKICI.exists():
        return f"Cekici script bulunamadi: {CEKICI}. REDDIT_CEKICI ortam degiskeniyle yolunu ver."

    VERI_DIR.mkdir(parents=True, exist_ok=True)
    not_ = ""
    if yenile and klasor.exists():
        yedek = klasor.with_name(f"{klasor.name}_eski_{time.strftime('%Y%m%d_%H%M%S')}")
        shutil.move(str(klasor), str(yedek))
        _onbellek.pop(klasor, None)
        not_ = f" Eski veri yedeklendi: {yedek.name}."
    klasor.mkdir(exist_ok=True)

    komut = [sys.executable, "-u", str(CEKICI), "--sub", sub, "--gun", str(gun),
             "--top", str(top), "--min-comment-score", str(min_yorum_puani)]
    if toplu:
        komut.append("--toplu")

    log = open(klasor / "cekim.log", "a", encoding="utf-8")
    log.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} basladi: {' '.join(komut[3:])} ---\n")
    log.flush()
    ortam = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    _islemler[klasor] = subprocess.Popen(
        komut, cwd=VERI_DIR, stdout=log, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, env=ortam,
    )
    log.close()  # alt surec kendi kopyasini tutuyor
    return (f"r/{sub} cekimi baslatildi (PID {_islemler[klasor].pid}, klasor: {klasor}).{not_} "
            f"Ilerleme icin cekim_durumu(subreddit='{sub}', gun={gun}, top={top}).")


@mcp.tool()
def cekim_durumu(subreddit: str, gun: int = 365, top: int = 100, satir: int = 15) -> str:
    """Cekimin durumunu (CALISIYOR / BITTI / HAZIR / HATA), klasordeki dosyalari ve log'un son satirlarini gosterir."""
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    if not klasor.exists():
        return f"{klasor.name} klasoru yok. Ayni parametrelerle veri_cek ile baslat."

    p = _islemler.get(klasor)
    txt = klasor / "ai_icin.txt"
    log = klasor / "cekim.log"
    if p is not None and p.poll() is None:
        durum = "CALISIYOR"
    elif p is not None and p.returncode != 0:
        durum = f"HATA (cikis kodu {p.returncode}) - log'a bak; ayni veri_cek ile devam ettirilebilir"
    elif p is not None:
        durum = "BITTI - veri hazir"
    elif txt.exists():
        durum = "HAZIR (onceki bir cekimden)"
    elif log.exists() and time.time() - log.stat().st_mtime < 120:
        durum = "MUHTEMELEN CALISIYOR (baska bir oturumda baslatilmis, log guncelleniyor)"
    else:
        durum = "YARIM KALMIS - veri_cek ile ayni parametrelerle devam ettir"

    parcalar = [f"Durum: {durum}", f"Klasor: {klasor}", "Dosyalar:"]
    for f in sorted(klasor.iterdir()):
        if f.is_file():
            degisim = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))
            parcalar.append(f"  {f.name:28s} {_boyut(f):>9s}  {degisim}")
    if log.exists():
        with open(log, encoding="utf-8", errors="replace") as f:
            son = f.readlines()[-satir:]
        parcalar.append(f"\nLog (son {len(son)} satir):")
        parcalar.extend("  " + s.rstrip() for s in son)
    return "\n".join(parcalar)


@mcp.tool()
async def cekim_bekle(subreddit: str, gun: int = 365, top: int = 100, saniye: int = 45) -> str:
    """Cekim bitene kadar en fazla `saniye` kadar bekler, sonra cekim_durumu ciktisini dondurur.
    Sohbette cekimi izlerken bunu tekrar tekrar cagir (arada kullaniciya kisa ilerleme yaz)."""
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    bitis = time.monotonic() + max(5, min(saniye, 55))
    while _calisiyor_mu(klasor) and time.monotonic() < bitis:
        await asyncio.sleep(3)
    return cekim_durumu(subreddit, gun, top, satir=6)


@mcp.tool()
def talimat(asama: str, subreddit: str, gun: int = 365, top: int = 100, odak: str = "") -> str:
    """Bir asamanin adim adim talimatini dondurur; donen talimata aynen uy.
    asama: "notla" (veriyi cek, tum gonderileri oku ve notla; Haiku icin tasarlandi) veya
           "raporla" (sadece notlardan rapor yaz; Opus/Sonnet icin tasarlandi)."""
    a = asama.strip().lower()
    if a.startswith("not"):
        return _notla_metni(subreddit, str(gun), str(top), odak)
    if a.startswith("rap"):
        return _raporla_metni(subreddit, str(gun), str(top), odak)
    return "asama 'notla' veya 'raporla' olmali."


@mcp.tool()
def veri_setleri() -> str:
    """Diskte bulunan veri setlerini (subreddit, donem, top) durumu ve boyutuyla listeler."""
    if not VERI_DIR.exists():
        return "Henuz hic veri seti yok."
    desen = re.compile(r"^([a-z0-9_]+)_(\d+)g_(top(\d+)|hepsi)$")
    satirlar = []
    for k in sorted(VERI_DIR.iterdir()):
        m = desen.match(k.name)
        if not (k.is_dir() and m):
            continue
        ham, txt = k / "ham.jsonl", k / "ai_icin.txt"
        if _calisiyor_mu(k):
            durum = "CALISIYOR"
        elif txt.exists():
            durum = "hazir, " + time.strftime("%Y-%m-%d", time.localtime(txt.stat().st_mtime))
        else:
            durum = "yarim"
        boyut = _boyut(ham) if ham.exists() else "-"
        top = m.group(4) or "0"
        satirlar.append(f"  subreddit={m.group(1)} gun={m.group(2)} top={top}  [{durum}, {boyut}]")
    return ("Veri setleri:\n" + "\n".join(satirlar)) if satirlar else "Henuz hic veri seti yok."


@mcp.tool()
def veri_ozeti(subreddit: str, gun: int = 365, top: int = 100, en_iyi: int = 25) -> str:
    """Cekilen verinin genel tablosu: gonderi/yorum sayilari, tarih araligi, aylik gonderi
    dagilimi, etiket (flair) dagilimi ve en populer gonderi basliklari. Rapora baslamadan once cagir."""
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    kayitlar = _kayitlar(klasor)
    if kayitlar is None:
        return _veri_yok(klasor)
    if not kayitlar:
        return "Veri dosyasi bos."

    yorum = sum(len(p.get("comments") or []) for p in kayitlar)
    tarihler = [p.get("created_utc") or 0 for p in kayitlar]
    aylar = Counter(time.strftime("%Y-%m", time.gmtime(t)) for t in tarihler)
    etiketler = Counter(p.get("flair") or "(etiketsiz)" for p in kayitlar)

    s = [
        f"Veri seti: {klasor.name}",
        f"Donem: {_tarih(min(tarihler))} - {_tarih(max(tarihler))}",
        f"Gonderi: {len(kayitlar)} | Eslesen yorum: {yorum} | "
        f"Gonderi basina ort. yorum: {yorum / len(kayitlar):.1f}",
        "",
        "Aylik gonderi sayisi:",
    ]
    s += [f"  {ay}: {n}" for ay, n in sorted(aylar.items())]
    s += ["", "Etiketler:"]
    s += [f"  {e}: {n}" for e, n in etiketler.most_common(20)]
    s += ["", f"En populer {min(en_iyi, len(kayitlar))} gonderi (puan | yorum | tarih | etiket):"]
    for i, p in enumerate(kayitlar[:en_iyi]):
        s.append(f"  [{i}] {p.get('score')} | {len(p.get('comments') or [])} | "
                 f"{_tarih(p.get('created_utc'))} | {p.get('flair') or '-'} | {p.get('title')}")
    s.append("\n([n] = gonderileri_oku icin 'baslangic' sirasi; filtre yokken gecerli.)")
    if top > 0:
        s.append(f"Not: Bunlar donemin puana gore en iyi {top} gonderisi; aylik dagilim tum "
                 f"subreddit'i degil, bu secimi yansitir.")
    if _calisiyor_mu(klasor):
        s.append("\nUYARI: Cekim hala calisiyor, bu tablo eksik/eski olabilir.")
    return "\n".join(s)


def _yorumlar(p: dict, min_yorum_puani: int | None) -> list[dict]:
    """Gonderinin yorumlarini etiketler (c1, c2, ...) ve kime cevap olduklarini cikarir.

    Silinmis yorumlar ve AutoModerator atlanir; etiketler bu filtreden sonra verilir ve
    ayni min_yorum_puani ile her cagrida ayni kalir. ham.jsonl'deki sira derinlik oncelikli
    agac sirasidir; bir yorumun ebeveyni, kendisinden once gelen ve bir ust derinlikteki
    son yorumdur.
    """
    sonuc, yigin = [], []  # yigin[d] = d derinligindeki son yorumun etiketi
    for c in p.get("comments") or []:
        if c.get("body") in SILINMIS or c.get("author") == "AutoModerator":
            continue
        if min_yorum_puani is not None and (c.get("score") or 0) < min_yorum_puani:
            continue
        d = c.get("depth") or 0
        etiket = f"c{len(sonuc) + 1}"
        del yigin[d:]
        ebeveyn = yigin[-1] if d > 0 and yigin else None
        if d > 0 and not yigin:
            d = 0  # ebeveyni filtrelenmis/silinmis
        yigin.append(etiket)
        sonuc.append({**c, "etiket": etiket, "ebeveyn": ebeveyn, "depth": d})
    return sonuc


def _gonderi_basligi(p: dict, n: int, tam: bool = True) -> list[str]:
    satir = [f"[{n}] {p.get('title')}",
             f"Tarih: {_tarih(p.get('created_utc'))} | Puan: {p.get('score')} | "
             f"Etiket: {p.get('flair') or '-'} | {p.get('url')}"]
    govde = (p.get("selftext") or "").strip()
    if govde and govde not in SILINMIS:
        sinir = 6000 if tam else 600
        satir.append("GONDERI: " + govde[:sinir] + (" [...]" if len(govde) > sinir else ""))
    return satir


def _yorum_satiri(c: dict, yorum_max_karakter: int) -> str:
    t = (c.get("body") or "").strip().replace("\n", " ")
    if len(t) > yorum_max_karakter:
        t = t[:yorum_max_karakter] + " [...]"
    hedef = f" -> {c['ebeveyn']}'e cevap" if c["ebeveyn"] else ""
    return f"{'  ' * min(c['depth'], 6)}{c['etiket']} (puan {c.get('score')}{hedef}): {t}"


def _gonderi_metni(p: dict, n: int, yorum_baslangic: int, butce: int,
                   min_yorum_puani: int | None, yorum_max_karakter: int) -> tuple[str, int | None]:
    """Gonderiyi yorumlariyla birlikte butceye sigdigi kadar yazar.
    Donus: (metin, devam_edilecek_yorum_sirasi veya bitti ise None)."""
    yorumlar = _yorumlar(p, min_yorum_puani)
    satirlar = ["=" * 60] + _gonderi_basligi(p, n, tam=(yorum_baslangic == 0))
    if yorum_baslangic > 0:
        satirlar.insert(1, f"(DEVAM - c{yorum_baslangic + 1} ve sonrasi)")
    satirlar.append(f"YORUMLAR: {len(yorumlar)} adet" + (" (hepsi asagida)" if yorum_baslangic == 0 else ""))
    uzunluk = sum(len(x) + 1 for x in satirlar)
    for i in range(yorum_baslangic, len(yorumlar)):
        satir = _yorum_satiri(yorumlar[i], yorum_max_karakter)
        if uzunluk + len(satir) > butce and i > yorum_baslangic:
            satirlar.append(f">>> [{n}] DEVAM EDIYOR: {len(yorumlar) - i} yorum daha var. "
                            f"Not almadan once gonderi_oku(n={n}, yorum_baslangic={i}) ile bitir.")
            return "\n".join(satirlar), i
        satirlar.append(satir)
        uzunluk += len(satir) + 1
    return "\n".join(satirlar), None


@mcp.tool()
def gonderileri_oku(subreddit: str, gun: int = 365, top: int = 100,
                    baslangic: int = 0, adet: int = 25,
                    ara: str = "", etiket: str = "", min_yorum_puani: int | None = None,
                    yorum_max_karakter: int = 1500, max_karakter: int = 60000) -> str:
    """Gonderileri puana gore sirali, her biri TUM yorumlariyla birlikte sayfa sayfa dondurur.

    Her yorum gonderi icinde c1, c2... diye etiketlenir ve kime cevap oldugu yazilir;
    notlarda [gonderi_no].cN seklinde referans ver (orn. [12].c5).
    Bir gonderinin yorumlari sayfaya sigmazsa gonderi kesilir ve sonda
    gonderi_oku(n=..., yorum_baslangic=...) ile nasil devam edilecegi yazar.

    ara: virgulle ayrilmis anahtar kelimeler (buyuk/kucuk harf duyarsiz); baslik, metin
        veya yorumlarinda bunlardan BIRI gecen gonderiler gelir. Orn: "laser,ipl".
        DIKKAT: filtreliyken [n] numaralari filtrelenmis listeye goredir; not alirken filtresiz oku.
    etiket: sadece bu flair'e sahip gonderiler (kismi eslesme).
    min_yorum_puani: bos = hepsi (eksi puanlilar dahil; toplulugun reddettigi bilgiyi de gosterir).
    max_karakter: tek cevabin ust siniri (baglami korumak icin).
    """
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    kayitlar = _kayitlar(klasor)
    if kayitlar is None:
        return _veri_yok(klasor)

    kelimeler = [k.strip().lower() for k in ara.split(",") if k.strip()]
    etiket_l = etiket.strip().lower()

    def uyar(p):
        if etiket_l and etiket_l not in (p.get("flair") or "").lower():
            return False
        if not kelimeler:
            return True
        metin = " ".join([p.get("title") or "", p.get("selftext") or ""] +
                         [c.get("body") or "" for c in p.get("comments") or []]).lower()
        return any(k in metin for k in kelimeler)

    secilen = [p for p in kayitlar if uyar(p)]
    toplam = len(secilen)
    if baslangic >= toplam:
        return f"Gosterilecek gonderi yok (toplam eslesen: {toplam}, baslangic: {baslangic})."

    cikti, uzunluk, son, yarim = [], 0, baslangic - 1, None
    for i in range(baslangic, min(baslangic + adet, toplam)):
        kalan = max_karakter - uzunluk
        metin, devam = _gonderi_metni(secilen[i], i, 0, kalan if cikti else max_karakter,
                                      min_yorum_puani, yorum_max_karakter)
        if cikti and (devam is not None or len(metin) > kalan):
            break  # bu gonderi bu sayfaya tam sigmiyor; sonraki sayfada bastan baslasin
        cikti.append(metin)
        uzunluk += len(metin)
        son = i
        if devam is not None:
            yarim = i
            break

    alt = f"\n{'=' * 60}\nGosterilen: {baslangic}-{son} / toplam {'eslesen ' if (kelimeler or etiket_l) else ''}{toplam}."
    if yarim is not None:
        alt += f" [{yarim}] yarim kaldi; once gonderi_oku ile bitir."
    if son + 1 < toplam:
        alt += f" Sonraki sayfa icin baslangic={son + 1}."
    return "\n".join(cikti) + alt


@mcp.tool()
def gonderi_oku(subreddit: str, n: int, yorum_baslangic: int = 0, gun: int = 365, top: int = 100,
                min_yorum_puani: int | None = None, yorum_max_karakter: int = 1500,
                max_karakter: int = 60000) -> str:
    """Tek bir gonderiyi (filtresiz listedeki [n]) yorumlariyla dondurur. Cok yorumlu bir
    gonderinin devamini okumak icin yorum_baslangic ver (orn. c41'den devam -> yorum_baslangic=40).
    Ayrica bir iddiayi dogrulamak icin bir gonderiye geri donmekte de kullanilir."""
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    kayitlar = _kayitlar(klasor)
    if kayitlar is None:
        return _veri_yok(klasor)
    if not 0 <= n < len(kayitlar):
        return f"Gecersiz gonderi numarasi: {n} (0-{len(kayitlar) - 1})."
    metin, devam = _gonderi_metni(kayitlar[n], n, yorum_baslangic, max_karakter,
                                  min_yorum_puani, yorum_max_karakter)
    if devam is None:
        metin += f"\n>>> [{n}] TAMAMLANDI."
    return metin


@mcp.tool()
def not_kaydet(subreddit: str, baslangic: int, bitis: int, notlar: str,
               gun: int = 365, top: int = 100) -> str:
    """Filtresiz gonderileri_oku ile okunan [baslangic..bitis] gonderi araligindan cikarilan notlari kaydeder.

    Her bulguyu ilgili gonderi numaralariyla yaz, orn: "Ivermectin olumlu: [12][15][31]".
    Sonradan sayim bu numaralardan yapilir. Ayni aralik tekrar kaydedilirse eskisinin yerine gecer.
    """
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    if not klasor.exists():
        return _veri_yok(klasor)
    if bitis < baslangic:
        return "bitis, baslangic'tan kucuk olamaz."
    with _not_kilidi:
        return _not_yaz(klasor, baslangic, bitis, notlar)


def _not_yaz(klasor: Path, baslangic: int, bitis: int, notlar: str) -> str:
    dosya = klasor / "notlar.jsonl"
    kayitlar = []
    if dosya.exists():
        with open(dosya, encoding="utf-8") as f:
            for satir in f:
                try:
                    k = json.loads(satir)
                except json.JSONDecodeError:
                    continue
                if (k["baslangic"], k["bitis"]) != (baslangic, bitis):
                    kayitlar.append(k)
    kayitlar.append({"baslangic": baslangic, "bitis": bitis, "notlar": notlar,
                     "zaman": time.strftime("%Y-%m-%d %H:%M:%S")})
    kayitlar.sort(key=lambda k: k["baslangic"])
    with open(dosya, "w", encoding="utf-8") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    return f"Not kaydedildi: gonderi [{baslangic}..{bitis}]. {_kapsam(klasor, kayitlar)}"


def _devir_linki(klasor: Path) -> str:
    """Notlar tamamlaninca rapor sohbetini hazir mesajla acan link."""
    m = re.match(r"^([a-z0-9_]+)_(\d+)g_(?:top(\d+)|hepsi)$", klasor.name)
    sub, gun, top = (m.group(1), m.group(2), m.group(3) or "0") if m else (klasor.name, "365", "100")
    mesaj = f"r/{sub} raporla (gun={gun}, top={top}). Notlar hazir."
    return "https://claude.ai/new?q=" + quote(mesaj, safe="")


def _kapsam(klasor: Path, notlar: list) -> str:
    toplam = len(_kayitlar(klasor) or [])
    okunan = set()
    for k in notlar:
        okunan.update(range(k["baslangic"], k["bitis"] + 1))
    eksik = [i for i in range(toplam) if i not in okunan]
    if not eksik:
        return (f"Kapsam: {toplam}/{toplam} gonderinin hepsi notlandi. NOTLAMA TAMAM. "
                f"Rapor icin devir linki: {_devir_linki(klasor)}")
    araliklar, bas = [], eksik[0]
    for x, y in zip(eksik, eksik[1:] + [None]):
        if y != x + 1:
            araliklar.append(f"{bas}-{x}" if bas != x else str(bas))
            bas = y
    return (f"Kapsam: {toplam - len(eksik)}/{toplam} gonderi notlandi. "
            f"Notlanmamis: {', '.join(araliklar)} (devam icin baslangic={eksik[0]}).")


@mcp.tool()
def notlari_oku(subreddit: str, gun: int = 365, top: int = 100) -> str:
    """Kaydedilmis tum notlari aralik sirasiyla ve hangi gonderilerin henuz notlanmadigini dondurur.
    Rapordan once cagir; rapor bu notlardan yazilir (ozetin ozeti)."""
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    dosya = klasor / "notlar.jsonl"
    if not dosya.exists():
        return "Henuz not yok. " + (_kapsam(klasor, []) if (klasor / "ham.jsonl").exists() else _veri_yok(klasor))
    notlar = []
    with open(dosya, encoding="utf-8") as f:
        for satir in f:
            try:
                notlar.append(json.loads(satir))
            except json.JSONDecodeError:
                pass
    parcalar = [_kapsam(klasor, notlar), ""]
    for k in notlar:
        parcalar.append(f"### Gonderi [{k['baslangic']}..{k['bitis']}]  ({k['zaman']})")
        parcalar.append(k["notlar"].strip())
        parcalar.append("")
    return "\n".join(parcalar)


@mcp.tool()
def notlari_temizle(subreddit: str, gun: int = 365, top: int = 100) -> str:
    """Bu veri setinin notlarini sifirlar (dosya silinmez, yedek adiyla saklanir).
    Sadece kullanici bastan okumak isterse veya veri yenilendiyse kullan."""
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    dosya = klasor / "notlar.jsonl"
    if not dosya.exists():
        return "Zaten not yok."
    yedek = dosya.with_name(f"notlar_eski_{time.strftime('%Y%m%d_%H%M%S')}.jsonl")
    dosya.rename(yedek)
    return f"Notlar sifirlandi; eskiler {yedek.name} olarak saklandi."


@mcp.tool()
def rapor_kaydet(icerik: str, subreddit: str, gun: int = 365, top: int = 100,
                 dosya_adi: str = "rapor.md") -> str:
    """Hazirlanan raporu (markdown) ilgili veri klasorune kaydeder ve dosya yolunu dondurur.
    Ayni isimde dosya varsa uzerine yazmaz; sonuna tarih-saat ekler."""
    ad = Path(dosya_adi).name or "rapor.md"
    if not ad.lower().endswith(".md"):
        ad += ".md"
    try:
        klasor = _klasor(subreddit, gun, top)
    except Hata as e:
        return str(e)
    klasor.mkdir(parents=True, exist_ok=True)
    hedef = klasor / ad
    if hedef.exists():
        hedef = klasor / f"{hedef.stem}_{time.strftime('%Y%m%d_%H%M%S')}.md"
    hedef.write_text(icerik, encoding="utf-8")
    return f"Rapor kaydedildi: {hedef}"


# ---------------------------------------------------------------- komut
# ---------------------------------------------------------------- talimatlar
NOT_SABLONU = """Yorumlar gonderiden bagimsiz degildir. Her yorumu, ait oldugu gonderiye ve cevap
verdigi yoruma ("-> cN'e cevap") gore siniflandir: gonderiyi destekliyor mu, celisiyor /
duzeltiyor mu, gonderide olmayan yeni bilgi mi veriyor, yoksa ilgisiz mi (tesekkur, "bende de",
saka). Puanlar toplulugun tepkisini gosterir: eksi puanli yorum, toplulugun reddettigi bir
iddia olabilir.

Her gonderi icin not blogu (bos satirlari yazma). Konu disi gonderide sadece:
[n] KONU DISI: <kisa neden>

[n] <gonderinin ana iddiasi / sorusu / deneyimi - tek satir>
  Etiketler: <konu etiketleri ve yonu>
  Destekleyen: cN, cM - <neyi; kendi deneyimiyle mi>
  Celisen / duzelten: cN - <neyi, nasil; doktor/kaynak gosterdi mi>
  Yeni bilgi: cN - <gonderide olmayan bilgi> (etiketiyle, orn: "c7 - azelaic(+)")
  Riskli / kanitsiz: (gonderi veya cN) - <ne> | topluluk tepkisi: <puan, itirazlar>
  Ilgisiz yorum: <sadece sayi>

Etiket kurallari:
- Tedavi, ilac, urun, islem, tetikleyici, semptom, tani, doktor deneyimi, psikolojik etki gibi
  konulari kisa ve hep AYNI yazimla etiketle: kucuk harf, Ingilizce jenerik ad (orn. hep
  ivermectin, Soolantra degil; metronidazole, ipl, laser, alcohol, sunscreen, misdiagnosis, anxiety).
- Deneyim yonu: (+) ise yaradi / olumlu, (-) ise yaramadi / olumsuz, (~) karisik.
- Yan etki: yan-etki:<ad> (orn. yan-etki:purge, yan-etki:dryness).
- Doz, sure, maliyet bilgisi geciyorsa kisaca yaz.
Notlar kisa ama eksiksiz olsun: rapor SADECE bu notlardan yazilacak. Metinde olmayani yazma."""


def _arg(subreddit: str, gun: str, top: str) -> tuple[str, str]:
    sub = re.sub(r"^/?r/", "", subreddit.strip(), flags=re.I).strip("/")
    return sub, f"subreddit='{sub}', gun={gun}, top={top}"


def _notla_metni(subreddit: str, gun: str, top: str, odak: str) -> str:
    sub, arg = _arg(subreddit, gun, top)
    odak_satiri = f"\nOzel odak: {odak} - bununla ilgili ayrintilari ozellikle notla.\n" if odak else ""
    return f"""GOREV: r/{sub} icin NOTLAMA asamasi. Rapor YAZMA; sadece oku ve notla.
Tum araclarda ayni veri setini kullan: {arg}
{odak_satiri}
Bu asama hizli ve ucuz bir model (Haiku) icin tasarlandi. Su an baska bir model seciliyse
kullaniciya bir kez, kisaca "Bu asamada Haiku secmen onerilir" de ve devam et.

1. VERI: cekim_durumu({arg}).
   - HAZIR / BITTI degilse veri_cek({arg}) cagir. Sonra cekim_bekle({arg}) ile BITTI olana kadar
     bekle; her bekleme arasinda kullaniciya tek satir yaz ("Veri cekiliyor...").
   - HATA olursa log satirlarini goster ve veri_cek({arg}) ile bir kez daha dene.
2. NEREDEN BASLAYACAGIN: notlari_oku({arg}). "Notlanmamis" araliklarina bak; ilk eksik
   gonderiden basla. Hepsi notlandiysa 5. adima gec.
3. OKU VE NOTLA (10'ar gonderi, sirayla, atlama yapma):
   a. gonderileri_oku({arg}, baslangic=X, adet=10). Ara/etiket filtresi KULLANMA.
   b. Kesilen gonderi ("DEVAM EDIYOR") varsa gonderi_oku(n=.., yorum_baslangic=..) ile
      "TAMAMLANDI" gorene kadar oku.
   c. Sayfadaki gonderilerin HEPSI bitince TEK bir not_kaydet({arg}, baslangic=X, bitis=Y,
      notlar=<her gonderi icin bir blok>) cagir. Y = sayfada gosterilen son gonderi numarasi
      ("Gosterilen: X-Y").
   d. Cevaptaki "devam icin baslangic=" degeriyle bir sonraki sayfaya gec.
   Her 3 sayfada bir kullaniciya tek satir ilerleme yaz (orn. "40/100 notlandi").
4. Mesaj/limit sinirina takilirsan veya sohbet cok uzarsa: kullaniciya "Yeni bir sohbet acip
   'r/{sub} notlamaya devam et' yazman yeterli, kaldigim yerden devam edecegim" de. Notlar sunucuda.
5. BITIS: not_kaydet veya notlari_oku "NOTLAMA TAMAM" dediginde, cevaptaki devir linkini al ve
   kullaniciya tam olarak sunu yaz:
   "Notlama bitti. Raporu almak icin bu linke tikla: <link>
    Acilan yeni sohbette model olarak Opus'u (Free plandaysan Sonnet'i) sec ve gonder'e bas.
    Link calismazsa yeni sohbet acip sunu yaz: r/{sub} raporla"

NOT FORMATI
{NOT_SABLONU}"""


def _raporla_metni(subreddit: str, gun: str, top: str, odak: str) -> str:
    sub, arg = _arg(subreddit, gun, top)
    odak_satiri = f"\n   - Ozel odak: {odak} - ayri ve derin bir bolum" if odak else ""
    return f"""GOREV: r/{sub} icin RAPOR asamasi. Gonderileri OKUMA; sadece notlarla calis.
Tum araclarda ayni veri setini kullan: {arg}

1. notlari_oku({arg}).
   - "NOTLAMA TAMAM" yazmiyorsa: kac gonderinin eksik oldugunu soyle ve kullaniciya sor:
     notlamayi tamamlamak icin yeni bir Haiku sohbetinde "r/{sub} notla" mi yazsin, yoksa
     eksiklerle mi devam edilsin? Eksiklerle devam edilirse raporda bunu acikca belirt.
   - Hic not yoksa (veri de yoksa) kullaniciya once notlama asamasini anlat ve dur.
2. Sayimlari etiketlerden yap ve her bulgu icin iki sayi ver:
   - kac GONDERIDE gecti (KONU DISI gonderiler haric),
   - kac KISI bahsetti (gonderi sahibi + destekleyen / yeni bilgi veren yorumcular).
   Yuzdeleri konu disi olmayan gonderi sayisina gore ver. Az farkli etiket yazimlarini
   (orn. ivermectin / ivermectin cream) birlestir ve belirt.
3. Raporu Turkce, markdown olarak su yapida yaz:
   - Yonetici ozeti (5-7 madde)
   - Veri kapsami ve yontem: subreddit, donem, kac gonderi, kaci konu disi; yorumlarin tamaminin
     okundugu ve gonderiye gore siniflandirildigi
   - Semptomlar ve hastalik deneyimi
   - Tani sureci ve saglik sistemi deneyimleri
   - Tedaviler / urunler tablosu: ad | gonderi sayisi | kisi sayisi | olumlu | olumsuz | karisik |
     sik bahsedilen yan etkiler
   - Tetikleyiciler ve yasam tarzi
   - Psikolojik ve sosyal etki
   - Yorumlarin gonderilerle iliskisi: yorumlarda guclu bicimde desteklenen iddialar,
     duzeltilen / itiraz goren iddialar, sadece yorumlardan gelen onemli bilgiler
   - Toplulugun en cok sordugu sorular
   - Riskli / kanitsiz oneriler (uyari olarak, tavsiye olarak DEGIL; topluluk tepkisiyle){odak_satiri}
   - Ornek gonderiler: birkac [n] numarali gonderi, kendi cumlelerinle kisa ozet
   - Sinirliliklar: oz-bildirim; sadece en populer {top} gonderi (secilim yanliligi);
     "ise yaradi" anlatimlari anekdottur, klinik kanit degildir; notlar otomatik cikarildi
   - Son satir: "Bu rapor bir topluluk analizidir, tibbi tavsiye degildir. Tedavi kararlari
     icin hekime danisin."
   Tum sayilar notlara dayansin; tahmin ettigin yerleri belirt. Bir iddiadan emin degilsen
   gonderi_oku(n=..) ile tek gonderiye bakabilirsin, ama toplu okuma yapma.
4. Raporun TAMAMINI kullaniciya goster. Ayrica rapor_kaydet(icerik=<rapor>, {arg}) ile sunucuya kaydet."""


@mcp.prompt()
def reddit_notla(subreddit: str, gun: str = "365", top: str = "100", odak: str = "") -> str:
    """1. asama (Haiku onerilir): subreddit verisini ceker, tum gonderileri yorumlariyla 10'ar 10'ar
    okur ve notlar; bitince rapor sohbeti icin link verir."""
    return _notla_metni(subreddit, gun, top, odak)


@mcp.prompt()
def reddit_raporla(subreddit: str, gun: str = "365", top: str = "100", odak: str = "") -> str:
    """2. asama (Opus / Sonnet onerilir): sadece notlardan saglik odakli Turkce rapor yazar."""
    return _raporla_metni(subreddit, gun, top, odak)


def _calistir() -> None:
    if "--http" in sys.argv or os.environ.get("MCP_HTTP") == "1":
        gizli = re.sub(r"[^A-Za-z0-9_-]", "", os.environ.get("MCP_YOLU", ""))
        yol = f"/mcp/{gizli}" if gizli else "/mcp"
        print(f"[reddit-rapor] MCP adresi: <sunucu-adresi>{yol}", file=sys.stderr, flush=True)
        mcp.run(
            transport="streamable-http",
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8000")),
            streamable_http_path=yol,
            stateless_http=True,
            json_response=True,
        )
    else:
        mcp.run()


if __name__ == "__main__":
    _calistir()

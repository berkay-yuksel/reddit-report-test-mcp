#!/usr/bin/env python3
"""
Secilen bir subreddit'in gonderilerini ve yorumlarini ceker (surum 4).
(reddit_rosacea_cek.py'nin genellestirilmis hali.)

Veri kaynagi: Arctic Shift (herkese acik Reddit arsivi,
https://arctic-shift.photon-reddit.com). API anahtari, Reddit hesabi
veya ek paket GEREKMEZ. Sadece Python 3.8+.

NASIL CALISIR:
  1. Donemdeki tum gonderilerin listesini ceker (sadece gonderiler, hafif).
     Arctic Shift puana gore siralama sunmadigi icin "en iyi N" ancak
     boyle bulunabilir.
  2. Puana gore en iyi --top gonderiyi secer (varsayilan 100).
  3. Sadece o gonderilerin yorumlarini gonderi gonderi ceker.
  --toplu: donemdeki TUM yorumlari tarih sirasiyla toplu ceker (eski
  varsayilan). Cok sayida gonderi istiyorsan (orn. --top 0) daha hizlidir.

Kullanim ornekleri:
    python reddit_cek.py --sub Rosacea                  # son 1 yil, en iyi 100
    python reddit_cek.py --sub SkincareAddiction --gun 90 --top 100
    python reddit_cek.py --sub Rosacea --top 0 --toplu  # son 1 yil, HEPSI

Cok buyuk subreddit'lerde (gunde binlerce gonderi) 1. adim uzun surer;
--gun degerini kucult.

Yarida kesilirse ayni komutu tekrar calistir, kaldigi yerden devam eder.

Ciktilar "<sub>_<gun>g_top<N>" klasorune yazilir (orn. rosacea_365g_top100):
    gonderiler.json -> donemin tum gonderileri (ara dosya)
    yorumlar.jsonl  -> donemin tum yorumlari (ara dosya, sadece --toplu)
    ham.jsonl       -> her satir: bir gonderi + yorumlari
    ai_icin.txt     -> AI'a vermek icin sade metin
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SUB = ""  # main() icinde --sub ile ayarlanir
BASE = os.environ.get("ARCTIC_SHIFT_BASE", "https://arctic-shift.photon-reddit.com/api")
UA = "subreddit-research-script/4.0 (personal, non-commercial)"
DELAY = 0.6
COMMENT_FIELDS = "id,link_id,parent_id,body,score,created_utc,author"
POST_FIELDS = "id,title,selftext,score,num_comments,created_utc,link_flair_text,author"
POST_KEYS = ("id", "title", "selftext", "score", "num_comments",
             "created_utc", "link_flair_text", "permalink", "author")


def get(path, params):
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(8):
        time.sleep(DELAY)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.load(r)
            if data.get("error"):
                raise RuntimeError(data["error"])
            return data["data"]
        except urllib.error.HTTPError as e:
            wait = 30 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code}, {wait} sn bekleniyor...")
            time.sleep(wait)
        except Exception as e:
            print(f"  Hata: {e}; tekrar deneniyor...")
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Istek basarisiz: {url}")


def day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


# ---------------------------------------------------------------- gonderiler
def list_posts(path_file, start, end):
    if os.path.exists(path_file):
        with open(path_file, encoding="utf-8") as f:
            posts = json.load(f)
        print(f"Gonderi listesi dosyadan okundu: {len(posts)} gonderi.")
        return posts
    posts, seen, after = [], set(), start
    while True:
        batch = get("/posts/search", {"subreddit": SUB, "after": after,
                                      "before": end, "sort": "asc", "limit": 100,
                                      "fields": POST_FIELDS})
        batch = [{k: p.get(k) for k in POST_KEYS} for p in batch]
        new = [p for p in batch if p["id"] not in seen]
        if not new:
            break
        for p in new:
            seen.add(p["id"])
        posts.extend(new)
        after = max(p["created_utc"] for p in batch)
        print(f"Gonderiler: {len(posts)} (su tarihe kadar: {day(after)})")
        if len(batch) < 100:
            break
    with open(path_file, "w", encoding="utf-8") as f:
        json.dump(posts, f, ensure_ascii=False)
    return posts


# ---------------------------------------------------- yorumlar: toplu mod
def bulk_comments(path_file, start, end):
    """Donemdeki tum yorumlari tarih sirasiyla ceker; kaldigi yerden devam eder."""
    after, seen, n = start, set(), 0
    done_marker = path_file + ".tamam"
    if os.path.exists(path_file):
        with open(path_file, encoding="utf-8") as f:
            for line in f:
                try:
                    c = json.loads(line)
                except Exception:
                    continue
                seen.add(c["id"])
                after = max(after, c["created_utc"])
        n = len(seen)
        print(f"Yorum dosyasi bulundu: {n} yorum, {day(after)} tarihinden devam.")
    if os.path.exists(done_marker):
        return
    with open(path_file, "a", encoding="utf-8") as f:
        while True:
            batch = get("/comments/search", {"subreddit": SUB, "after": after,
                                             "before": end, "sort": "asc",
                                             "limit": 100, "fields": COMMENT_FIELDS})
            new = [c for c in batch if c["id"] not in seen]
            if not new:
                break
            for c in new:
                seen.add(c["id"])
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
            f.flush()
            n += len(new)
            after = max(c["created_utc"] for c in batch)
            print(f"Yorumlar: {n} (su tarihe kadar: {day(after)})")
            if len(batch) < 100:
                break
    open(done_marker, "w").close()


def group_comments(path_file, wanted_ids):
    by_post = {}
    with open(path_file, encoding="utf-8") as f:
        for line in f:
            try:
                c = json.loads(line)
            except Exception:
                continue
            pid = (c.get("link_id") or "").replace("t3_", "")
            if pid in wanted_ids:
                by_post.setdefault(pid, []).append(c)
    return by_post


# ------------------------------------------------- yorumlar: tek tek mod
def fetch_comments_one(post_id):
    comments, seen, after = [], set(), None
    while True:
        params = {"link_id": post_id, "sort": "asc", "limit": 100,
                  "fields": COMMENT_FIELDS}
        if after is not None:
            params["after"] = after
        batch = get("/comments/search", params)
        new = [c for c in batch if c["id"] not in seen]
        if not new:
            break
        for c in new:
            seen.add(c["id"])
        comments.extend(new)
        after = max(c["created_utc"] for c in batch)
        if len(batch) < 100:
            break
    return comments


# ---------------------------------------------------------------- ortak
def order_as_tree(comments, post_id):
    by_parent = {}
    for c in comments:
        by_parent.setdefault(c.get("parent_id") or "", []).append(c)
    for lst in by_parent.values():
        lst.sort(key=lambda c: -(c.get("score") or 0))
    out, placed = [], set()

    def rec(c, depth):
        placed.add(c["id"])
        return {"id": c["id"], "author": c.get("author"), "score": c.get("score"),
                "created_utc": c.get("created_utc"), "depth": depth,
                "body": c.get("body", "")}

    stack = [(c, 0) for c in reversed(by_parent.get(f"t3_{post_id}", []))]
    while stack:
        c, d = stack.pop()
        if c["id"] in placed:
            continue
        out.append(rec(c, d))
        for ch in reversed(by_parent.get(f"t1_{c['id']}", [])):
            stack.append((ch, d + 1))
    for c in comments:  # ebeveyni silinmis yorumlar
        if c["id"] not in placed:
            out.append(rec(c, 0))
    return out


def make_record(p, comments):
    return {
        "id": p["id"], "title": p.get("title"), "selftext": p.get("selftext") or "",
        "flair": p.get("link_flair_text"), "score": p.get("score"),
        "num_comments": p.get("num_comments"), "created_utc": p.get("created_utc"),
        "url": "https://www.reddit.com" + (p.get("permalink") or f"/r/{SUB}/comments/{p['id']}/"),
        "comments": order_as_tree(comments, p["id"]),
    }


def write_txt(raw_file, txt_file, min_score):
    recs = []
    with open(raw_file, encoding="utf-8") as fin:
        for line in fin:
            recs.append(json.loads(line))
    recs.sort(key=lambda p: -(p.get("score") or 0))
    with open(txt_file, "w", encoding="utf-8") as fout:
        for p in recs:
            fout.write("=" * 70 + "\n")
            fout.write(f"BASLIK: {p['title']}\n")
            fout.write(f"Tarih: {day(p['created_utc'])} | Puan: {p['score']} | Etiket: {p.get('flair') or '-'}\n")
            body = (p.get("selftext") or "").strip()
            if body and body not in ("[deleted]", "[removed]"):
                fout.write(f"\n{body}\n")
            fout.write("\nYORUMLAR:\n")
            for c in p["comments"]:
                if (c["score"] or 0) < min_score or c["body"] in ("[deleted]", "[removed]"):
                    continue
                if c.get("author") == "AutoModerator":
                    continue
                indent = "  " * min(c["depth"], 6)
                text = (c["body"] or "").strip().replace("\n", " ")
                fout.write(f"{indent}- ({c['score']}) {text}\n")
            fout.write("\n")
    mb = os.path.getsize(txt_file) / 1e6
    print(f"{txt_file} yazildi ({len(recs)} gonderi, {mb:.1f} MB).")


def klasor_adi(sub, gun, top):
    """Cikti klasorunun adi. MCP sunucusu da ayni kurali kullanir."""
    return f"{sub.lower()}_{gun}g_top{top}" if top > 0 else f"{sub.lower()}_{gun}g_hepsi"


def main():
    global SUB
    ap = argparse.ArgumentParser()
    ap.add_argument("--sub", required=True, help="Subreddit adi (orn. Rosacea veya r/Rosacea)")
    ap.add_argument("--gun", type=int, default=365, help="Kac gun geriye gidilsin (365 = 1 yil)")
    ap.add_argument("--top", type=int, default=100, help="Puana gore en iyi kac gonderi (0 = hepsi)")
    ap.add_argument("--toplu", action="store_true",
                    help="Donemdeki TUM yorumlari toplu cek (cok gonderi icin hizli)")
    ap.add_argument("--tek-tek", action="store_true", help=argparse.SUPPRESS)  # eski surumle uyum
    ap.add_argument("--min-comment-score", type=int, default=1,
                    help="AI metninde bu puanin altindaki yorumlari atla")
    args = ap.parse_args()

    SUB = re.sub(r"^/?r/", "", args.sub.strip(), flags=re.I).strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", SUB):
        sys.exit(f"Gecersiz subreddit adi: {args.sub!r}")
    tek_tek = not args.toplu

    out_dir = klasor_adi(SUB, args.gun, args.top)
    os.makedirs(out_dir, exist_ok=True)
    posts_file = os.path.join(out_dir, "gonderiler.json")
    comments_file = os.path.join(out_dir, "yorumlar.jsonl")
    raw_file = os.path.join(out_dir, "ham.jsonl")
    txt_file = os.path.join(out_dir, "ai_icin.txt")

    end = int(time.time())
    start = end - args.gun * 24 * 3600
    print(f"r/{SUB} | Donem: {day(start)} - {day(end)}  ->  klasor: {out_dir}")

    posts = list_posts(posts_file, start, end)
    posts.sort(key=lambda p: -(p.get("score") or 0))
    if args.top > 0:
        posts = posts[:args.top]
    print(f"Secilen gonderi: {len(posts)}")

    if tek_tek:
        done = set()
        if os.path.exists(raw_file):
            with open(raw_file, encoding="utf-8") as f:
                for line in f:
                    try:
                        done.add(json.loads(line)["id"])
                    except Exception:
                        pass
        todo = [p for p in posts if p["id"] not in done]
        with open(raw_file, "a", encoding="utf-8") as f:
            for i, p in enumerate(todo, 1):
                try:
                    cs = fetch_comments_one(p["id"]) if p.get("num_comments") else []
                except RuntimeError as e:
                    print(f"  Atlandi: {e}")
                    continue
                f.write(json.dumps(make_record(p, cs), ensure_ascii=False) + "\n")
                f.flush()
                print(f"[{i}/{len(todo)}] {len(cs):4d} yorum | {(p.get('title') or '')[:60]}")
    else:
        bulk_comments(comments_file, start, end)
        print("Yorumlar gonderilerle eslestiriliyor...")
        by_post = group_comments(comments_file, {p["id"] for p in posts})
        with open(raw_file, "w", encoding="utf-8") as f:
            for p in posts:
                f.write(json.dumps(make_record(p, by_post.get(p["id"], [])), ensure_ascii=False) + "\n")
        total = sum(len(v) for v in by_post.values())
        print(f"{len(posts)} gonderi, {total} yorum eslestirildi.")

    write_txt(raw_file, txt_file, args.min_comment_score)
    print("Bitti.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDurduruldu. Ayni komutu tekrar calistirirsan kaldigi yerden devam eder.")
        sys.exit(1)

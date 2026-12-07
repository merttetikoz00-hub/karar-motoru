"""Komut satırından tarama — zamanlanmış görev (Windows Görev Zamanlayıcı) ile her gün çalıştırılabilir.

    python scan.py --market BIST --horizon 20
    python scan.py --market ABD --tickers AAPL,MSFT,NVDA

Sonuçlar sinyaller/<piyasa>_<tarih>.csv dosyasına yazılır; bir önceki taramaya göre
sinyali değişen hisseler ekrana basılır.
"""
from __future__ import annotations

import argparse
import glob
import os
from datetime import date

import pandas as pd

import signals
from data import BIST_DEFAULT, US_DEFAULT

ap = argparse.ArgumentParser()
ap.add_argument("--market", choices=["BIST", "ABD"], default="BIST")
ap.add_argument("--tickers", default="")
ap.add_argument("--horizon", type=int, default=20)
ap.add_argument("--tf", choices=["Günlük", "Haftalık"], default="Günlük", help="CHoCH/BOS zaman dilimi")
ap.add_argument("--swing", type=int, default=5, help="Swing büyüklüğü (mum)")
args = ap.parse_args()

tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()] or (BIST_DEFAULT if args.market == "BIST" else US_DEFAULT)
outdir = os.path.join(os.path.dirname(__file__), "sinyaller")
os.makedirs(outdir, exist_ok=True)
prev_files = sorted(glob.glob(os.path.join(outdir, f"{args.market}_*.csv")))

rows = []
for t in tickers:
    try:
        rows.append(signals.summary_row(signals.analyze_ticker(t, args.market, args.horizon,
                                                               timeframe=args.tf, swing_n=args.swing)))
    except Exception as e:
        rows.append({"Hisse": t, "Sinyal": "VERİ YOK", "Hata": str(e)})
    print(f"{t:8s} {rows[-1].get('Sinyal', ''):6s} {rows[-1].get('Yapı', '')}")

df = pd.DataFrame(rows).sort_values("Skor", ascending=False, na_position="last")
path = os.path.join(outdir, f"{args.market}_{date.today().isoformat()}.csv")
df.to_csv(path, index=False, encoding="utf-8-sig")
print("\nKaydedildi:", path)

prev = [p for p in prev_files if p != path]
if prev:
    old = pd.read_csv(prev[-1]).set_index("Hisse")["Sinyal"]
    changed = [(h, old.get(h), s) for h, s in zip(df["Hisse"], df["Sinyal"]) if h in old and old[h] != s]
    print("\nSinyali değişenler:" if changed else "\nSinyal değişikliği yok.")
    for h, o, s in changed:
        print(f"  {h}: {o} -> {s}")

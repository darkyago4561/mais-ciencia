#!/usr/bin/env python3
"""
Worker de Irrigação MyCiência
Roda a cada 10 min (cron / Render Cron Job / GitHub Actions)
- Lê /api/ultima
- Consulta OpenWeatherMap (próximas 6h)
- Decide: irrigar = (solo > SOLO_SECO) AND (chuva_prevista == 0)
- POST /api/decisao
"""
import os
import sys
import requests
import datetime

# ────────────────── CONFIG ──────────────────
WX_ENDPOINT = os.getenv("WX_ENDPOINT", "http://localhost:8000")
OWM_API_KEY = os.getenv("OWM_API_KEY")
LAT, LON = map(float, os.getenv("LAT_LON", "-23.55,-46.63").split(","))
SOLO_SECO = int(os.getenv("SOLO_SECO", "2000"))
PREVISAO_H = 6

if not OWM_API_KEY:
    print("[ERRO] OWM_API_KEY não definida", file=sys.stderr)
    sys.exit(1)

# ────────────────── FUNÇÕES ──────────────────
def fetch_ultima():
    r = requests.get(f"{WX_ENDPOINT}/api/ultima", timeout=10)
    r.raise_for_status()
    return r.json()  # {ts, solo, chuva}

def previsao_chuva():
    """Retorna 1 se houver chuva > 0mm nas próximas PREVISAO_H horas."""
    url = (
        "https://api.openweathermap.org/data/3.0/onecall"
        f"?lat={LAT}&lon={LON}&exclude=current,minutely,daily,alerts"
        f"&appid={OWM_API_KEY}&units=metric"
    )
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    hourly = r.json()["hourly"][:PREVISAO_H]
    return 1 if any(h.get("rain", {}).get("1h", 0) > 0 for h in hourly) else 0

def decide(solo, chuva_prev):
    if solo > SOLO_SECO and chuva_prev == 0:
        return 1, f"solo seco ({solo} > {SOLO_SECO}) e sem chuva prevista"
    if chuva_prev:
        return 0, f"chuva prevista nas próximas {PREVISAO_H}h"
    return 0, f"solo úmido suficiente ({solo} <= {SOLO_SECO})"

def log_decisao(irrigou, motivo):
    r = requests.post(
        f"{WX_ENDPOINT}/api/decisao",
        json={"irrigou": irrigou, "motivo": motivo},
        timeout=5
    )
    r.raise_for_status()

# ────────────────── MAIN ──────────────────
if __name__ == "__main__":
    try:
        ult = fetch_ultima()
        chuva = previsao_chuva()
        irrigou, motivo = decide(ult["solo"], chuva)
        log_decisao(irrigou, motivo)
        print(
            f"{datetime.datetime.utcnow().isoformat()} | "
            f"solo={ult['solo']} chuva_prev={chuva} → "
            f"irrigou={irrigou} ({motivo})"
        )
    except Exception as e:
        print(f"[ERRO] {e}", file=sys.stderr)
        sys.exit(1)
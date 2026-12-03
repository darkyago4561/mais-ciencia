"""
MyCiência - FastAPI Backend
Rotas:
  POST /api/leitura     - Recebe dados do ESP32 (solo, chuva_prevista)
  GET  /api/ultima      - Última leitura
  GET  /api/resumo      - Médias/mín/máx da última hora
  POST /api/decisao     - Registra decisão de irrigação
  POST /api/ask         - Pergunta em linguagem natural → LLM
"""
import os
import json
import sqlite3
import datetime
from contextlib import closing

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from openai import OpenAI

# ────────────────── CONFIG ──────────────────
DB_PATH = os.getenv("DB_PATH", "irriga.db")
SELF_URL = os.getenv("SELF_URL", "http://localhost:8000")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

app = FastAPI(title="MyCiência API", version="1.0.0")

# ────────────────── DB INIT ──────────────────
def init_db():
    with closing(sqlite3.connect(DB_PATH)) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS leituras (
                ts TEXT PRIMARY KEY,
                solo_int INTEGER,          -- 0-4095
                chuva_prevista INTEGER     -- 0/1
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS decisoes (
                ts TEXT PRIMARY KEY,
                irrigou INTEGER,           -- 0/1
                motivo TEXT
            )
        """)
init_db()

# ────────────────── MODELS ──────────────────
class LeituraIn(BaseModel):
    solo: int
    chuva: int

class DecisaoIn(BaseModel):
    irrigou: int
    motivo: str

class AskIn(BaseModel):
    pergunta: str

# ────────────────── HELPERS ──────────────────
def fetch_json(path: str):
    try:
        r = requests.get(f"{SELF_URL}{path}", timeout=5)
        r.raise_for_status()
        return r.json()
    except Exception:
        return {}

# ────────────────── ROTAS ──────────────────
@app.post("/api/leitura")
def recebe_leitura(l: LeituraIn):
    ts = datetime.datetime.utcnow().isoformat(timespec="seconds")
    with closing(sqlite3.connect(DB_PATH)) as con:
        con.execute(
            "INSERT INTO leituras VALUES (?,?,?)",
            (ts, l.solo, l.chuva)
        )
    return {"ok": True, "ts": ts}

@app.get("/api/ultima")
def ultima_leitura():
    with closing(sqlite3.connect(DB_PATH)) as con:
        row = con.execute(
            "SELECT ts, solo_int, chuva_prevista FROM leituras ORDER BY ts DESC LIMIT 1"
        ).fetchone()
    if not row:
        raise HTTPException(404, "Sem leituras ainda")
    return {"ts": row[0], "solo": row[1], "chuva": row[2]}

@app.get("/api/resumo")
def resumo_1h():
    cutoff = (datetime.datetime.utcnow() - datetime.timedelta(hours=1)).isoformat(timespec="seconds")
    with closing(sqlite3.connect(DB_PATH)) as con:
        rows = con.execute(
            "SELECT solo_int FROM leituras WHERE ts >= ?", (cutoff,)
        ).fetchall()
    if not rows:
        raise HTTPException(404, "Sem dados na última hora")
    vals = [r[0] for r in rows]
    return {
        "count": len(vals),
        "media": round(sum(vals) / len(vals), 1),
        "min": min(vals),
        "max": max(vals),
        "ultimo": vals[-1],
    }

@app.post("/api/decisao")
def registra_decisao(d: DecisaoIn):
    ts = datetime.datetime.utcnow().isoformat(timespec="seconds")
    with closing(sqlite3.connect(DB_PATH)) as con:
        con.execute(
            "INSERT INTO decisoes VALUES (?,?,?)",
            (ts, d.irrigou, d.motivo)
        )
    return {"ok": True, "ts": ts}

# ────────────────── LLM /api/ask ──────────────────
SYSTEM_PROMPT = """
Você é o assistente da estação MyCiência (horta escolar).
Dados disponíveis no contexto (JSON):
- ultima: {ts, solo, chuva}  -- solo em ADC 0-4095 (seco ≈ 3000+, molhado ≈ 1000-)
- resumo_1h: {count, media, min, max, ultimo}
- ultima_decisao: {ts, irrigou, motivo}

Regras:
- Responda EM PORTUGUÊS, 1-2 frases, tom amigável.
- Solo "seco" = solo > 2000 (ajuste conforme calibração).
- Chuva prevista = chuva == 1.
- Bomba ligou = irrigou == 1.
- Se não houver dados, diga "ainda não tenho dados recentes".
- NÃO invente números; use apenas o contexto.
"""

@app.post("/api/ask")
async def ask(q: AskIn):
    # Coleta contexto
    ultima = fetch_json("/api/ultima")
    resumo = fetch_json("/api/resumo")
    decisao = fetch_json("/api/decisao")

    context = {
        "ultima": ultima,
        "resumo_1h": resumo,
        "ultima_decisao": decisao,
    }

    user_prompt = f"Pergunta: {q.pergunta}\nContexto: {json.dumps(context, ensure_ascii=False)}"

    if not client:
        return {"resposta": "⚠️ LLM não configurado (OPENAI_API_KEY ausente)."}

    try:
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=150,
        )
        answer = resp.choices[0].message.content.strip()
    except Exception as e:
        answer = f"⚠️ Erro no LLM: {e}"

    return {"resposta": answer}

# ────────────────── HEALTH ──────────────────
@app.get("/health")
def health():
    return {"status": "ok", "ts": datetime.datetime.utcnow().isoformat()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
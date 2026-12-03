# MyCiência - Documentação Rápida

## 📁 Estrutura do Projeto
```
myciencia/
├─ server/           # FastAPI (Render Web Service)
│   ├─ main.py
│   ├─ render.yaml
│   └─ requirements.txt
├─ worker/           # Irrigação cron (Render Cron Job / GitHub Actions)
│   ├─ irriga.py
│   └─ requirements.txt
├─ gateway/          # ESP32-S3 Arduino (Gateway BLE + Wi-Fi)
│   └─ gateway_irriga.ino
├─ bot/              # Telegram Bot (Render Background Worker)
│   ├─ telegram_bot.py
│   └─ requirements.txt
├─ microbit/         # micro:bit v2 MicroPython
│   └─ main.py
└─ README.md         # Este arquivo
```

---

## 🚀 Deploy Rápido (Render - 100% Grátis)

### 1. Crie conta no [Render.com](https://render.com) e conecte seu GitHub

### 2. Suba esta pasta como repositório público

### 3. No Render Dashboard → **New → Blueprint** → aponte para o repo
O `render.yaml` cria **3 serviços**:
| Serviço | Tipo | Função |
|---------|------|--------|
| `myciencia-api` | Web Service | FastAPI (porta 8000) |
| `myciencia-irriga` | Cron Job | Roda `worker/irriga.py` a cada 10 min |
| `myciencia-bot` | Background Worker | Bot Telegram 24/7 |

### 4. Configure as **Environment Variables** (Settings → Environment)
| Variável | Onde | Valor |
|----------|------|-------|
| `OPENAI_API_KEY` | API + Bot | `sk-...` (ou deixe vazio para testar sem LLM) |
| `OWM_API_KEY` | Worker | Chave OpenWeatherMap One Call 3.0 |
| `TG_BOT_TOKEN` | Bot | Token do @BotFather |
| `LAT_LON` | Worker | `-23.55,-46.63` (sua horta) |
| `SOLO_SECO` | Worker | `2000` (calibre depois) |
| `SELF_URL` | API + Bot | Preenchido auto pelo Render (URL do `myciencia-api`) |

### 5. Deploy → aguarde build → teste:
```
GET  https://seu-app.onrender.com/health
GET  https://seu-app.onrender.com/api/ultima
POST https://seu-app.onrender.com/api/leitura  {"solo": 2100, "chuva": 0}
POST https://seu-app.onrender.com/api/ask     {"pergunta": "como esta o solo?"}
```

---

## 🔧 Hardware & Wiring

### micro:bit v2 (controlador de sensores)
| Sensor | Pino micro:bit | Notas |
|--------|----------------|-------|
| BMP280/BME280 (I2C) | SDA=p19, SCL=p20 | 3.3V, pull-ups internos OK |
| Anemômetro | p0 (digital) | Conta pulsos |
| Pluviômetro | p2 (digital) | Conta basculamentos |
| LDR + 10kΩ | p3 (analógico) | Divisor de tensão |
| Sensor solo (opcional) | p1 (analógico) | Capacitivo 3.3V |

### ESP32-S3 DevKitC-1 (Gateway)
| Componente | GPIO | Notas |
|------------|------|-------|
| Sensor solo capacitivo | 34 (ADC1_CH6) | Apenas leitura |
| Relé bomba (5V, opto-isolado) | 25 | LOW=desliga, HIGH=liga |
| BMP280/BME280 (I2C) | SDA=21, SCL=22 | Mesmo barramento do micro:bit |
| LED status (built-in) | 2 | Opcional |

**Alimentação**: ESP32 via USB (5V) → regula 3.3V interno. Relé no 5V do USB ou fonte externa.

---

## ⚙️ Configuração no Arduino IDE (ESP32-S3)

1. **Board Manager URL**: `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
2. **Tools → Board → ESP32 Arduino** → `ESP32S3 Dev Module`
3. **Bibliotecas necessárias** (Library Manager):
   - `Adafruit BMP280 Library`
   - `ArduinoJson` (v6+)
   - `ESP32 BLE Arduino` (já incluso no core)
4. Abra `gateway/gateway_irriga.ino`
5. Edite `WIFI_SSID`, `WIFI_PASS`, `BASE_URL`
6. Upload → Monitor Serial (115200)

---

## 🧪 Testando SEM Hardware (Dados Fake)

### 1. Simular leitura do ESP32
```bash
curl -X POST https://SEU-APP.onrender.com/api/leitura \
  -H "Content-Type: application/json" \
  -d '{"solo": 2100, "chuva": 0}'
```

### 2. Rodar worker manualmente (decisão de irrigação)
```bash
# No terminal do Render (Shell) ou local com .env
python worker/irriga.py
```

### 3. Perguntar ao bot / API
```bash
curl -X POST https://SEU-APP.onrender.com/api/ask \
  -H "Content-Type: application/json" \
  -d '{"pergunta": "como esta o solo?"}'
```

### 4. Ver decisões
```bash
curl https://SEU-APP.onrender.com/api/ultima
curl https://SEU-APP.onrender.com/api/resumo
```

---

## 📱 Bot Telegram

1. Abra `@BotFather` → `/newbot` → copie **TOKEN**
2. Cole em `TG_BOT_TOKEN` no Render (serviço `myciencia-bot`)
3. Deploy → procure seu bot no Telegram → `/start`
4. Pergunte: *"Vai chover hoje?"*, *"A bomba ligou?"*, *"Qual a pressão?"*

---

## 🔄 Fluxo de Dados Completo

```
micro:bit (sensores) ──BLE 30s──► ESP32-S3 (gateway)
                                         │
                    ┌────────────────────┼────────────────────┐
                    ▼                    ▼                    ▼
              POST /api/leitura    GET /api/ultima        GET /api/ultima
              (solo, chuva=0)       (worker 10min)         (ESP32 60s)
                    │                    │                    │
                    ▼                    ▼                    ▼
              SQLite (Render)      OpenWeatherMap         Relé Bomba
              leituras table       previsão 6h            (ON/OFF)
                    │                    │
                    ▼                    ▼
              POST /api/decisao ◄───── Decisão: irrigar?
              (log)                    (solo > 2000 && chuva==0)
                    │
                    ▼
              /api/ask (LLM) ◄──── Perguntas do Telegram
                    │
                    ▼
              Resposta em PT-BR
```

---

## 🛠️ Calibração do Sensor de Solo

1. Coloque o sensor em **solo seco** → anote valor ADC (ex: 3200)
2. Coloque em **solo encharcado** → anote valor (ex: 1200)
3. Defina `SOLO_SECO` no meio: `(3200 + 1200) / 2 ≈ 2200`
4. Atualize no Render (Worker + ESP32) e redeploy

---

## 📝 Próximos Passos Sugeridos

- [ ] Adicionar dashboard web simples (Chart.js + `/api/resumo`)
- [ ] Persistir decisões em PostgreSQL (Render Postgres grátis)
- [ ] Alertas de geada/calor extremo via Telegram
- [ ] Controle manual override (botão físico no ESP32 → `/api/decisao` forçado)
- [ ] App mobile (React Native / Flutter) consumindo `/api/ask`

---

## 🆘 Troubleshooting Rápido

| Sintoma | Verifique |
|---------|-----------|
| BLE não conecta | UUIDs iguais? micro:bit advertising? Distância < 10m? |
| POST /leitura 404 | `BASE_URL` correto? Render deploy ok? |
| Worker não roda | `OWM_API_KEY` válida? Cron ativo no Render? |
| Bot não responde | `TG_BOT_TOKEN` correto? Worker `myciencia-bot` running? |
| LLM erro | `OPENAI_API_KEY` com créditos? Modelo `gpt-4o-mini` existe? |

---

## 📄 Licença
MIT - Use livremente para fins educacionais (MyCiência).
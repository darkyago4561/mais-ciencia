/*
  MyCiência - Gateway ESP32-S3 (Arduino core)
  Funções:
  - BLE Central: conecta no micro:bit, recebe JSON via notify
  - I2C: lê barômetro BMP280/BME280 (0x76 ou 0x77)
  - ADC: lê sensor de solo capacitivo (GPIO 34)
  - Relé: aciona bomba (GPIO 25)
  - Wi-Fi: POST /api/leitura, GET /api/ultima, POST /api/decisao
*/
#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#include <Wire.h>
#include <Adafruit_BMP280.h>

// ────────────────── CONFIG ──────────────────
const char* WIFI_SSID = "SUA_REDE";
const char* WIFI_PASS = "SUA_SENHA";
const char* BASE_URL  = "https://SEU-APP.onrender.com";  // ou http://IP_LOCAL:8000

// Pinos
const int PIN_SOLO = 34;      // ADC1_CH6
const int PIN_RELE = 25;      // Relé bomba
const int PIN_SDA  = 21;      // I2C SDA (BMP280)
const int PIN_SCL  = 22;      // I2C SCL

// Limiar solo (ajuste após calibração)
const int SOLO_SECO = 2000;   // ADC 0-4095

// UUIDs BLE (devem bater com micro:bit)
static BLEUUID svcUUID("0000181a-0000-1000-8000-00805f9b34fb");  // Environmental Sensing
static BLEUUID chrUUID("12345678-1234-5678-1234-56789abcdef0");  // Custom

// ────────────────── GLOBAIS ──────────────────
BLEClient* pClient = nullptr;
BLERemoteCharacteristic* pChr = nullptr;
bool bleConnected = false;
Adafruit_BMP280 bmp;  // ou Adafruit_BME280

// ────────────────── CALLBACKS BLE ──────────────────
class MyClientCB : public BLEClientCallbacks {
  void onConnect(BLEClient*) { bleConnected = true; }
  void onDisconnect(BLEClient*) { bleConnected = false; }
};

static void notifyCB(BLERemoteCharacteristic*, uint8_t* data, size_t len, bool) {
  String payload = String((char*)data, len);
  Serial.printf("[BLE] Recebido: %s\n", payload.c_str());
  // Aqui você pode parsear e armazenar localmente se quiser
  // Por simplicidade, o ESP32 só envia seu próprio /api/leitura
}

// ────────────────── SETUP ──────────────────
void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELE, OUTPUT);
  digitalWrite(PIN_RELE, LOW);

  // I2C barômetro
  Wire.begin(PIN_SDA, PIN_SCL);
  if (!bmp.begin(0x76)) {
    if (!bmp.begin(0x77)) {
      Serial.println("[ERRO] BMP280 não encontrado em 0x76/0x77");
    }
  }
  bmp.setSampling(Adafruit_BMP280::MODE_NORMAL,
                  Adafruit_BMP280::SAMPLING_X2,
                  Adafruit_BMP280::SAMPLING_X16,
                  Adafruit_BMP280::FILTER_X16,
                  Adafruit_BMP280::STANDBY_MS_500);

  // Wi-Fi
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("[WiFi] Conectando");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.printf("\n[WiFi] Conectado! IP: %s\n", WiFi.localIP().toString().c_str());

  // BLE Central
  BLEDevice::init("MyCiencia-Gateway");
  pClient = BLEDevice::createClient();
  pClient->setClientCallbacks(new MyClientCB());

  // Scan para achar micro:bit
  BLEScan* scan = BLEDevice::getScan();
  scan->setActiveScan(true);
  BLEScanResults results = scan->start(5, false);
  for (auto adv : results) {
    if (adv.haveServiceUUID() && adv.getServiceUUID().equals(svcUUID)) {
      Serial.printf("[BLE] micro:bit encontrado: %s\n", adv.getAddress().toString().c_str());
      pClient->connect(adv.getAddress());
      auto svc = pClient->getService(svcUUID);
      if (svc) {
        pChr = svc->getCharacteristic(chrUUID);
        if (pChr) {
          pChr->registerForNotify(notifyCB);
          Serial.println("[BLE] Notify registrado");
        }
      }
      break;
    }
  }
  scan->clearResults();
}

// ────────────────── LOOP ──────────────────
unsigned long lastPost = 0;
unsigned long lastDecisao = 0;

void loop() {
  // Reconexão BLE se caiu
  if (!bleConnected) {
    // Re-scan simples a cada 30s
    if (millis() - lastPost > 30000) {
      BLEScan* scan = BLEDevice::getScan();
      scan->setActiveScan(true);
      BLEScanResults results = scan->start(3, false);
      for (auto adv : results) {
        if (adv.haveServiceUUID() && adv.getServiceUUID().equals(svcUUID)) {
          pClient->connect(adv.getAddress());
          auto svc = pClient->getService(svcUUID);
          if (svc) {
            pChr = svc->getCharacteristic(chrUUID);
            if (pChr) pChr->registerForNotify(notifyCB);
          }
          break;
        }
      }
      scan->clearResults();
      lastPost = millis();
    }
  }

  // 1️⃣ Lê sensores próprios (solo + barômetro) a cada 60s
  if (millis() - lastPost > 60000) {
    int solo = analogRead(PIN_SOLO);           // 0-4095
    float press = bmp.readPressure() / 100.0;  // hPa
    float temp = bmp.readTemperature();        // °C

    // Monta chuva_prevista: 0 (o worker no servidor decide via OWM)
    // O ESP32 só reporta o que mede; a decisão de chuva vem do worker.
    int chuva_prev = 0;

    // POST /api/leitura
    if (WiFi.status() == WL_CONNECTED) {
      HTTPClient http;
      http.begin(String(BASE_URL) + "/api/leitura");
      http.addHeader("Content-Type", "application/json");
      String body = "{\"solo\":" + String(solo) + ",\"chuva\":" + String(chuva_prev) + "}";
      int code = http.POST(body);
      if (code > 0) {
        Serial.printf("[HTTP] POST /leitura → %d\n", code);
      } else {
        Serial.printf("[HTTP] Falha: %s\n", http.errorToString(code).c_str());
      }
      http.end();
    }
    lastPost = millis();
  }

  // 2️⃣ Pede decisão do servidor a cada 60s (ou após POST)
  if (millis() - lastDecisao > 60000) {
    if (WiFi.status() == WL_CONNECTED) {
      HTTPClient http;
      http.begin(String(BASE_URL) + "/api/ultima");
      int code = http.GET();
      if (code == 200) {
        DynamicJsonDocument doc(512);
        deserializeJson(doc, http.getString());
        int solo = doc["solo"];
        int chuva = doc["chuva"];  // gravado pelo worker
        int irrigou = (solo > SOLO_SECO && chuva == 0) ? 1 : 0;
        digitalWrite(PIN_RELE, irrigou);

        // POST /api/decisao (log)
        http.begin(String(BASE_URL) + "/api/decisao");
        http.addHeader("Content-Type", "application/json");
        String motivo = irrigou ? "solo seco sem chuva" : (chuva ? "chuva prevista" : "solo umido");
        String body = "{\"irrigou\":" + String(irrigou) + ",\"motivo\":\"" + motivo + "\"}";
        http.POST(body);
        http.end();
      }
      http.end();
    }
    lastDecisao = millis();
  }

  delay(100);
}
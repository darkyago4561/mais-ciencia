# MyCiência - micro:bit v2 (MicroPython)
# Lê sensores internos + I2C (BMP280/BME280) + pinos analógicos
# Envia JSON via BLE Notify a cada 30s
#
# Wiring:
#   BMP280/BME280: SDA=p19, SCL=p20
#   Sensor solo (opcional no micro:bit): p1
#   Anemômetro: p0 (pulso)
#   Pluviômetro: p2 (pulso)
#   LDR: p3 (analógico)

from microbit import *
import bluetooth
import ujson
import struct
import utime

# ────────────────── BLE SETUP ──────────────────
ble = bluetooth.BLE()
ble.active(True)

# UUIDs (devem bater com ESP32 gateway)
SVC_UUID = bluetooth.UUID(0x181A)  # Environmental Sensing
CHR_UUID = bluetooth.UUID("12345678-1234-5678-1234-56789abcdef0")  # Custom

# Registra serviço
ble.gatts_register_services((
    (SVC_UUID, ((CHR_UUID, bluetooth.FLAG_NOTIFY),)),
))
chr_handle = ble.gatts_get_handle(CHR_UUID)

conn_handle = None

def on_irq(event, data):
    global conn_handle
    if event == 1:        # _IRQ_CENTRAL_CONNECT
        conn_handle, _, _ = data
        print("BLE conectado")
    elif event == 2:      # _IRQ_CENTRAL_DISCONNECT
        conn_handle = None
        print("BLE desconectado")

ble.irq(on_irq)

# Advertising
adv_data = bytes([
    0x02, 0x01, 0x06,                    # Flags
    0x0B, 0x09, *b'MyCiencia-Station',  # Nome completo
])
ble.gap_advertise(100_000, adv_data)
print("Advertising BLE...")

# ────────────────── SENSORES I2C (BMP280/BME280) ──────────────────
# Driver mínimo para BMP280 (endereço 0x76 ou 0x77)
class BMP280:
    def __init__(self, i2c, addr=0x76):
        self.i2c = i2c
        self.addr = addr
        self._load_calibration()

    def _load_calibration(self):
        # Lê registradores de calibração (0x88..0xA1)
        data = self.i2c.readfrom_mem(self.addr, 0x88, 24)
        self.dig_T1 = struct.unpack('<H', data[0:2])[0]
        self.dig_T2 = struct.unpack('<h', data[2:4])[0]
        self.dig_T3 = struct.unpack('<h', data[4:6])[0]
        self.dig_P1 = struct.unpack('<H', data[6:8])[0]
        self.dig_P2 = struct.unpack('<h', data[8:10])[0]
        self.dig_P3 = struct.unpack('<h', data[10:12])[0]
        self.dig_P4 = struct.unpack('<h', data[12:14])[0]
        self.dig_P5 = struct.unpack('<h', data[14:16])[0]
        self.dig_P6 = struct.unpack('<h', data[16:18])[0]
        self.dig_P7 = struct.unpack('<h', data[18:20])[0]
        self.dig_P8 = struct.unpack('<h', data[20:22])[0]
        self.dig_P9 = struct.unpack('<h', data[22:24])[0]

    def read_raw(self):
        # Inicia medição forçada
        self.i2c.writeto_mem(self.addr, 0xF4, b'\x2F')  # temp + press, forced mode
        utime.sleep_ms(50)
        data = self.i2c.readfrom_mem(self.addr, 0xF7, 6)
        adc_P = (data[0] << 12) | (data[1] << 4) | (data[2] >> 4)
        adc_T = (data[3] << 12) | (data[4] << 4) | (data[5] >> 4)
        return adc_T, adc_P

    def compensate(self, adc_T, adc_P):
        # Temperatura
        var1 = (((adc_T >> 3) - (self.dig_T1 << 1)) * self.dig_T2) >> 11
        var2 = (((((adc_T >> 4) - self.dig_T1) * ((adc_T >> 4) - self.dig_T1)) >> 12) * self.dig_T3) >> 14
        t_fine = var1 + var2
        temp = (t_fine * 5 + 128) >> 8  # em 0.01 °C

        # Pressão
        var1 = t_fine - 128000
        var2 = var1 * var1 * self.dig_P6
        var2 = var2 + ((var1 * self.dig_P5) << 17)
        var2 = var2 + (self.dig_P4 << 35)
        var1 = ((var1 * var1 * self.dig_P3) >> 8) + ((var1 * self.dig_P2) << 12)
        var1 = (((1 << 47) + var1) * self.dig_P1) >> 33
        if var1 == 0:
            return temp / 100.0, 0
        p = 1048576 - adc_P
        p = (((p << 31) - var2) * 3125) // var1
        var1 = (self.dig_P9 * (p >> 13) * (p >> 13)) >> 25
        var2 = (self.dig_P8 * p) >> 19
        p = ((p + var1 + var2) >> 8) + (self.dig_P7 << 4)
        press = p / 256.0  # em Pa
        return temp / 100.0, press / 100.0  # °C, hPa

# Inicializa I2C e BMP280
i2c = i2c_init = I2C(0, sda=pin19, scl=pin20, freq=100000)
bmp = None
for addr in (0x76, 0x77):
    try:
        bmp = BMP280(i2c, addr)
        print(f"BMP280 encontrado em 0x{addr:02X}")
        break
    except:
        pass

if not bmp:
    print("AVISO: BMP280 não encontrado - usando valores simulados")

# ────────────────── LOOP PRINCIPAL ──────────────────
INTERVALO_MS = 30_000  # 30 segundos
last_send = 0

def ler_sensores():
    """Retorna dict com leituras."""
    # Temperatura interna do nRF52833
    temp_int = temperature()

    # BMP280
    if bmp:
        adc_T, adc_P = bmp.read_raw()
        temp_bmp, press = bmp.compensate(adc_T, adc_P)
    else:
        temp_bmp = temp_int
        press = 1013.25

    # Umidade simulada (micro:bit não tem sensor de umidade nativo)
    # Se tiver DHT22 no p1, implemente aqui
    hum = 60

    # Luminosidade (LDR no p3)
    lux = pin3.read_analog()  # 0-1023

    # Vento (anemômetro no p0 - contagem de pulsos)
    # Simplificado: retorna valor aleatório para demo
    wind = 2.5

    # Chuva (pluviômetro no p2)
    rain = 0

    return {
        "t_int": round(temp_int, 1),
        "t_bmp": round(temp_bmp, 1),
        "p": round(press, 1),
        "h": hum,
        "lux": lux,
        "wind": wind,
        "rain": rain,
    }

print("MyCiência micro:bit iniciado - loop principal")

while True:
    now = utime.ticks_ms()
    if utime.ticks_diff(now, last_send) >= INTERVALO_MS:
        dados = ler_sensores()
        payload = ujson.dumps(dados)

        if conn_handle is not None:
            try:
                ble.gatts_notify(conn_handle, chr_handle, payload)
                print(f"Enviado: {payload}")
            except Exception as e:
                print(f"Erro BLE notify: {e}")
        else:
            print(f"Sem conexão BLE - dados: {payload}")

        last_send = now

    utime.sleep_ms(100)
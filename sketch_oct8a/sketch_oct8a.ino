#include <ESP8266WiFi.h>
#include <Firebase_ESP_Client.h>
#include <DHT.h>
#include <time.h>
#include <ArduinoJson.h>


// ==== WiFi ====
#define WIFI_SSID "PBL4"
#define WIFI_PASSWORD "12345687"

// ==== Firebase ====
#define FIREBASE_HOST "https://quanlycaytrong-e0b15-default-rtdb.firebaseio.com/"
#define FIREBASE_API_KEY "AIzaSyA18SKorPrKkn7LmzadzZ4rxIa671Yq8Mc"

// ==== DHT22 ====
#define DHTPIN D2
#define DHTTYPE DHT22
DHT dht(DHTPIN, DHTTYPE);

// ==== Firebase Client ====
FirebaseAuth auth;      
FirebaseConfig config;
FirebaseData fbdo;
bool firebaseLoggedIn = false;

// ==== Soil moisture ====
#define SOIL_PIN A0

// === May Bom ====
#define PUMP_PIN D1

// ====NTP====
const char* ntpServer = "pool.ntp.org";
const long gmtOffset_sec = 7*3600; // GMT+7
const int daylightOffset_sec = 0;

//  =====Send data realtime ====

unsigned long long getTimeStampJS() {
  time_t now_sec;
  time(&now_sec);           
  return (unsigned long long)now_sec * 1000ULL;
}

String getTimeString() {
  struct tm timeinfo;
  if (!getLocalTime(&timeinfo)) return "00:00:00 01-01-1970";

  char buffer[20];
  sprintf(buffer, "%02d:%02d:%02d %02d-%02d-%04d",
          timeinfo.tm_hour,
          timeinfo.tm_min,
          timeinfo.tm_sec,
          timeinfo.tm_mday,
          timeinfo.tm_mon + 1,
          timeinfo.tm_year + 1900);
  return String(buffer);
}

void sendDataToFirebase(float temp, float hum, float soilPercent) {
  if (!firebaseLoggedIn) return;

  FirebaseJson dataSensor;
  dataSensor.set("temperature", temp);
  dataSensor.set("humidity", hum);
  dataSensor.set("soilMoisture", soilPercent);
  dataSensor.set("lastUpdate", getTimeStampJS());  
  if (Firebase.RTDB.setJSON(&fbdo, "/data_realtime", &dataSensor)) {
    Serial.println("Đã gửi dữ liệu realtime!");
  } else {
    Serial.print("Lỗi gửi dữ liệu: ");
  }
}



// Timestamp and sensor

bool sendSensorTimestamp(float temperature, float humidity, float soilPercent) {
  unsigned long long ts = getTimeStampJS();
  String path = "/sensor_data/" + String(ts);

  FirebaseJson json;
  json.set("temp", temperature);
  json.set("humi_air", humidity);
  json.set("soil_mois", soilPercent);
  json.set("timestamp", getTimeString());

  if (Firebase.RTDB.setJSON(&fbdo, path.c_str(), &json)) {
    Serial.println("Đã gửi dữ liệu: " + path);

    return true;
  } else {
    Serial.print("Lỗi gửi dữ liệu: ");
    Serial.println(fbdo.errorReason());
    return false;
  }
}

void checkAndSendEvery10Minutes(float temperature, float humidity, float soilPercent) {
  struct tm timeinfo;
  if (!getLocalTime(&timeinfo)) return;  

  int minute = timeinfo.tm_min;

  static int lastMinuteSent = -1;


  if (minute % 10 == 0  && minute != lastMinuteSent) {
    sendSensorTimestamp(temperature, humidity, soilPercent); 
    lastMinuteSent = minute;
    Serial.printf("✅ Sent data at %02d:%02d\n", timeinfo.tm_hour, minute);
  }
}



/// ==== Pump ============
float getMaxSoilThreshold(){
  float result = -1;
  if(Firebase.RTDB.getFloat(&fbdo,"/threshold/max_soil")){
    result = fbdo.floatData();
    Serial.print("Max soil ");
    Serial.println(result);
  }else{
    Serial.println("Get data that bai");
  }
  return result;
} 

float getMinSoilThreshold(){
  float result = -1;
  if(Firebase.RTDB.getFloat(&fbdo,"/threshold/min_soil")){
    result = fbdo.floatData();
    Serial.print("Min soil ");
    Serial.println(result);
  }else{
    Serial.println("Get data that bai");
  }
  return result;
}


void handlePumpControl(float soilPercent) {
  String mode, pumpState;

  // Đọc chế độ
  if (Firebase.RTDB.getString(&fbdo, "/controlPump/mode")) {
    mode = fbdo.stringData();
  } else {
    Serial.println("Lỗi đọc chế độ bơm!");
    return;
  }

  float minSoil = getMinSoilThreshold();
  float maxSoil = getMaxSoilThreshold();
  if(minSoil == -1 || maxSoil == -1){
    Serial.println("Khong doc duoc du lieu nguong...");
    return;
  }

  if (mode == "auto") {
    if (soilPercent < minSoil) {
      digitalWrite(PUMP_PIN, HIGH);
      Firebase.RTDB.setString(&fbdo, "/controlPump/pump", "ON");
      Serial.println("💧 Bơm tự động BẬT!");
    } 
    else if (soilPercent > maxSoil) {
      digitalWrite(PUMP_PIN, LOW);
      Firebase.RTDB.setString(&fbdo, "/controlPump/pump", "OFF");
      Serial.println("🪴 Bơm tự động TẮT!");
    }
  }

  // --- Chế độ thủ công ---
   if (mode == "manual") {
    if (Firebase.RTDB.getString(&fbdo, "/controlPump/pump")) {
      pumpState = fbdo.stringData();
      if (pumpState == "ON") {
        digitalWrite(PUMP_PIN, HIGH);
      } else {
        digitalWrite(PUMP_PIN, LOW);
      }
      Serial.print("🚿 Bơm thủ công: ");
      Serial.println(pumpState);
    }
  }
}




// ===== SETUP ====
void setup() {
  Serial.begin(9600);
  pinMode(PUMP_PIN, OUTPUT);
  dht.begin();

  // Kết nối WiFi
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED){
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi connected");

  // Cấu hình Firebase
  config.api_key = FIREBASE_API_KEY;
  config.database_url = FIREBASE_HOST;

  // Đăng nhập ẩn danh
  Serial.println("Signing up anonymously...");
  if (Firebase.signUp(&config, &auth, "", "")) { // để trống email/password
    Serial.println("Sign up successful");
    firebaseLoggedIn = true;
  } else {
    Serial.printf("Sign up failed: %s\n", config.signer.signupError.message.c_str());
    firebaseLoggedIn = false;
  }

  Firebase.begin(&config, &auth);
  Firebase.reconnectWiFi(true);

  //NTP
  configTime(gmtOffset_sec, daylightOffset_sec, ntpServer);
}

void loop() {
  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();
  int soilRaw = analogRead(SOIL_PIN);

  // Chuyển soilMoisture sang %
  float soilPercent = map(soilRaw, 1023, 0, 0, 100); // 1023 khô, 0 ướt
  soilPercent = constrain(soilPercent, 0, 100);

  if (isnan(temperature) || isnan(humidity)) {
    Serial.println("Error reading DHT22!");
    delay(2000);
    return;
  }


  sendDataToFirebase(temperature, humidity, soilPercent);
  checkAndSendEvery10Minutes(temperature, humidity, soilPercent);
  handlePumpControl(soilPercent);

  delay(200);
}

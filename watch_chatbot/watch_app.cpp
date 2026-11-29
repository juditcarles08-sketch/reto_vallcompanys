#include "watch_app.h"

HWCDC USBSerial;
I2SClass i2s;
Preferences preferences;

Arduino_DataBus *displayBus = new Arduino_ESP32QSPI(
  LCD_CS, LCD_SCLK, LCD_SDIO0, LCD_SDIO1,
  LCD_SDIO2, LCD_SDIO3
);

Arduino_GFX *gfx = new Arduino_CO5300(
  displayBus, LCD_RESET,
  0, LCD_WIDTH, LCD_HEIGHT,
  22, 0, 0, 0
);
Arduino_CO5300 *amoled = static_cast<Arduino_CO5300 *>(gfx);

const char *const DEVICE_ID = "raton11";

const char *const DEFAULT_WIFI_SSID = "HackEPS11";
const char *const DEFAULT_WIFI_PASS = "reto.vallcompanys11";
const char *const SERVER_URL = "https://7557-147-161-191-26.ngrok-free.app/";

const char *const FIRMWARE_TAG = "AudioSD32";
const char *const SPAIN_TZ = "CET-1CEST,M3.5.0/2,M10.5.0/3";
const char *const REMINDER_PENDING_PATH = "/watch/reminders/pending";
const char *const REMINDER_SHOWN_PATH = "/watch/reminders/shown";
const char *const REMINDER_DISMISS_PATH = "/watch/reminders/dismiss";
const uint32_t REMINDER_POLL_INTERVAL_MS = 15000;

const int RECORD_BUTTON_PIN = 0;
const uint32_t BUTTON_DEBOUNCE_MS = 40;
const uint32_t BUTTON_VOLUME_HOLD_START_MS = 650;
const uint32_t BUTTON_VOLUME_REPEAT_MS = 300;

const uint32_t AUDIO_SAMPLE_RATE = 16000;
const uint8_t AUDIO_BITS_PER_SAMPLE = 16;
const size_t WAV_HEADER_SIZE = 44;
const size_t AUDIO_CHUNK_BYTES = 256;
const size_t RECORDING_FLUSH_INTERVAL_BYTES = 16 * 1024;
const uint32_t AUDIO_READ_TIMEOUT_MS = 80;
const uint32_t MIN_UPLOAD_AUDIO_MS = 200;
const uint32_t MIN_RECORDING_STOP_MS = 500;
const uint32_t RECORDING_PROGRESS_LOG_MS = 1000;
const bool PLAY_AUDIO_PREVIEW_BEFORE_UPLOAD = false;
const char *const RECORDING_FILE_PATH = "/watch_audio.wav";
const char *const RESPONSE_AUDIO_FILE_PATH = "/reply_audio.wav";
const char *const DEFAULT_REMINDER_TONE_NAME = "tono1";
const char *const REMINDER_TONE_DIR = "/sounds/";
const uint32_t REMINDER_TONE_REPEAT_DELAY_MS = 2000;

const uint8_t PMU_I2C_ADDRESS = 0x34;
const uint8_t PMU_REG_STATUS1 = 0x00;
const uint8_t PMU_REG_STATUS2 = 0x01;
const uint8_t PMU_REG_CHIP_ID = 0x03;
const uint8_t PMU_REG_ADC_CHANNEL_CTRL = 0x30;
const uint8_t PMU_REG_ADC_DATA0 = 0x34;
const uint8_t PMU_REG_BAT_DET_CTRL = 0x68;
const uint8_t PMU_REG_BATTERY_PERCENT = 0xA4;
const uint8_t PMU_CHIP_ID_AXP2101 = 0x4A;
const uint32_t BATTERY_REFRESH_MS = 60000;
const int BATTERY_WIDGET_WIDTH = 110;
const int BATTERY_WIDGET_HEIGHT = 24;
const int BATTERY_WIDGET_MARGIN = 10;

const int CHAT_HISTORY_MAX = 20;
const int CHAT_TEXT_SIZE = 3;
const int CHAT_LINE_HEIGHT = 30;
const int CHAT_BUBBLE_MAX_CHARS = 16;
const int CHAT_SPLIT_MAX_LINES = 28;
const int CHAT_AREA_TOP = 48;
const int CHAT_AREA_BOTTOM_MARGIN = 58;
const int CHAT_SCROLL_STEP_PX = CHAT_LINE_HEIGHT;
const int CHAT_BUBBLE_SIDE_MARGIN = 18;
const int CHAT_BUBBLE_TEXT_PADDING_X = 18;
const int CHAT_BUBBLE_PADDING_Y = 34;

const uint8_t TOUCH_I2C_ADDRESS_PRIMARY = 0x38;
const uint8_t TOUCH_I2C_ADDRESS_SECONDARY = 0x39;
const uint8_t TOUCH_REG_TOUCH_COUNT = 0x02;
const uint8_t TOUCH_REG_P1_XH = 0x03;
const uint8_t TOUCH_REG_P1_XL = 0x04;
const uint8_t TOUCH_REG_P1_YH = 0x05;
const uint8_t TOUCH_REG_P1_YL = 0x06;
const uint8_t TOUCH_TOUCH_COUNT_MASK = 0x0F;
const uint8_t TOUCH_COORD_HIGH_MASK = 0x0F;
const uint32_t TOUCH_POLL_MS = 35;
const uint32_t TOUCH_SWIPE_COOLDOWN_MS = 220;
const int TOUCH_SWIPE_THRESHOLD_PX = 34;
const int TOUCH_HOLD_MOVE_TOLERANCE_PX = 18;

const uint32_t SCREEN_DIM_TIMEOUT_MS = 10000;
const uint32_t DEEP_SLEEP_TIMEOUT_MS = 60000;
const uint32_t WIFI_CONNECT_RETRY_MS = 15000;
const uint8_t DISPLAY_ACTIVE_BRIGHTNESS = 146;
const uint8_t DISPLAY_BRIGHTNESS_MIN = 24;
const uint8_t DISPLAY_BRIGHTNESS_MAX = 160;
const uint8_t DISPLAY_BRIGHTNESS_STEP = 8;
const uint8_t DISPLAY_SLEEP_BRIGHTNESS = 0;

const int AUDIO_I2S_BCLK = 41;
const int AUDIO_I2S_WS = 45;
const int AUDIO_I2S_DOUT = 40;
const int AUDIO_I2S_DIN = 42;
const int AUDIO_I2S_MCLK = 16;
const int AUDIO_ENABLE_PIN = 46;
const unsigned int AUDIO_I2C_PORT = 0;
const int AUDIO_VOLUME_DEFAULT = 70;
const int AUDIO_VOLUME_MIN = 5;
const int AUDIO_VOLUME_MAX = 100;
const int AUDIO_VOLUME_STEP = 5;
const char *const WIFI_PREF_NAMESPACE = "watchwifi";
const char *const WIFI_PREF_SSID_KEY = "ssid";
const char *const WIFI_PREF_PASS_KEY = "pass";
const char *const WIFI_PREF_FIRMWARE_KEY = "firmware_md5";
const char *const CHAT_PREF_NAMESPACE = "watchchat";
const char *const CHAT_PREF_KEY = "history";
const int WIFI_SCAN_MAX_RESULTS = 10;
const int WIFI_LIST_TOP = 74;
const int WIFI_LIST_ROW_HEIGHT = 34;
const int WIFI_ACTION_BAR_HEIGHT = 54;
const int WIFI_KEYBOARD_TOP = 176;
const int WIFI_KEY_HEIGHT = 44;
const int WIFI_KEY_GAP = 4;
const es8311_mic_gain_t AUDIO_MIC_GAIN = static_cast<es8311_mic_gain_t>(3);
const es7210_gain_t AUDIO_ES7210_GAIN = ES7210_GAIN_24DB;

void DebouncedButton::begin() {
  pinMode(pin, INPUT_PULLUP);
  stableState = digitalRead(pin);
  lastReading = stableState;
  lastChangeMs = millis();
  pressedEvent = false;
  releasedEvent = false;
}

void DebouncedButton::update() {
  pressedEvent = false;
  releasedEvent = false;
  const int reading = digitalRead(pin);
  if (reading != lastReading) {
    lastReading = reading;
    lastChangeMs = millis();
  }
  if ((millis() - lastChangeMs) >= debounceMs && stableState != lastReading) {
    stableState = lastReading;
    if (stableState == activeLevel) {
      pressedEvent = true;
    } else {
      releasedEvent = true;
    }
  }
}

bool DebouncedButton::isPressed() const {
  return stableState == activeLevel;
}

void DebouncedLevelButton::begin(int initialState) {
  stableState = initialState;
  lastReading = initialState;
  lastChangeMs = millis();
  pressedEvent = false;
  releasedEvent = false;
}

void DebouncedLevelButton::update(int reading) {
  pressedEvent = false;
  releasedEvent = false;
  if (reading != lastReading) {
    lastReading = reading;
    lastChangeMs = millis();
  }
  if ((millis() - lastChangeMs) >= debounceMs && stableState != lastReading) {
    stableState = lastReading;
    if (stableState == activeLevel) {
      pressedEvent = true;
    } else {
      releasedEvent = true;
    }
  }
}

bool DebouncedLevelButton::isPressed() const {
  return stableState == activeLevel;
}

DebouncedButton recordButton = {RECORD_BUTTON_PIN, LOW, BUTTON_DEBOUNCE_MS, HIGH, HIGH, 0, false, false};
DebouncedLevelButton powerButton = {HIGH, BUTTON_DEBOUNCE_MS, LOW, LOW, 0, false, false};

AppState appState = STATE_IDLE;
AudioInputCodec audioInputCodec = AUDIO_INPUT_CODEC_NONE;
es8311_handle_t es8311Codec = nullptr;
es7210_handle_t es7210Codec = nullptr;
bool audioReady = false;
bool sdCardReady = false;
bool wireStarted = false;
bool i2sStarted = false;
bool batteryMonitorReady = false;
bool touchReady = false;
bool touchInitAttempted = false;
i2s_slot_mode_t audioSlotMode = I2S_SLOT_MODE_MONO;
uint8_t audioChannelCount = 1;
uint8_t touchAddress = TOUCH_I2C_ADDRESS_PRIMARY;
uint8_t es8311CodecAddress = ES8311_ADDRRES_0;
uint8_t es7210CodecAddress = ES7210_ADDRESS_00;
String audioPathLabel = "";
String lastAudioError = "";
String audioInitStep = "";
int batteryPercent = -1;
bool batteryCharging = false;
bool batteryUsbPresent = false;
uint16_t batteryVoltageMv = 0;
uint32_t lastBatteryUpdateMs = 0;
UiMode uiMode = UI_MODE_CHAT;
ChatMessage chatHistory[CHAT_HISTORY_MAX];
int chatHistoryCount = 0;
int chatScrollOffset = 0;
String statusText = "Pulsa BOOT para hablar";
uint16_t statusColor = RGB565_GREEN;
uint32_t buttonPressStartedMs = 0;
uint32_t powerButtonPressStartedMs = 0;
uint32_t lastTouchPollMs = 0;
uint32_t lastTouchSwipeMs = 0;
uint32_t lastBootVolumeStepMs = 0;
uint32_t lastPowerVolumeStepMs = 0;
uint32_t touchPressStartedMs = 0;
uint16_t lastTouchX = 0;
uint16_t lastTouchY = 0;
uint16_t touchPressStartX = 0;
uint16_t touchPressStartY = 0;
int speakerVolumePercent = AUDIO_VOLUME_DEFAULT;
uint8_t displayBrightnessLevel = DISPLAY_ACTIVE_BRIGHTNESS;
bool touchDown = false;
bool bootVolumeAdjustActive = false;
bool powerVolumeAdjustActive = false;
bool displayDimmed = false;
bool screenLocked = false;
bool buttonsBlockedAfterWake = false;
bool wifiBackgroundStarted = false;
bool wifiConnectAttemptInProgress = false;
bool wifiSelectionNeedsRescan = false;
bool wifiKeyboardUppercase = false;
bool wifiKeyboardSymbols = false;
bool wifiUiTouchDown = false;
uint16_t wifiUiTouchStartX = 0;
uint16_t wifiUiTouchStartY = 0;
uint16_t wifiUiLastX = 0;
uint16_t wifiUiLastY = 0;
int wifiNetworkCount = 0;
int wifiSelectedNetworkIndex = -1;
uint32_t lastWifiConnectAttemptMs = 0;
uint32_t lastReminderPollMs = 0;
String configuredWifiSsid = "";
String configuredWifiPass = "";
String wifiPasswordInput = "";
String wifiStatusMessage = "";
String wifiNetworkSsids[WIFI_SCAN_MAX_RESULTS];
int32_t wifiNetworkRssi[WIFI_SCAN_MAX_RESULTS];
File recordingFile;
size_t recordedPcmBytes = 0;
size_t pendingFileFlushBytes = 0;
uint32_t recordingStartedMs = 0;
uint32_t lastRecordingProgressLogMs = 0;
uint32_t lastInteractionMs = 0;
bool timeSyncConfigured = false;
int lastRenderedClockMinute = -1;
uint8_t audioScratch[AUDIO_CHUNK_BYTES];
UploadResult uploadTaskResult = {false, "Error HTTP", "", "", "", false, 0};
ReminderOverlayState reminderOverlay = {false, "", "", "", ""};
uint32_t lastReminderTonePlayedMs = 0;
TaskHandle_t uploadTaskHandle = nullptr;
volatile bool uploadTaskRunning = false;
volatile bool uploadTaskResultReady = false;

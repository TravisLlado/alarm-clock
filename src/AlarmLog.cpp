#include "AlarmLog.h"

#include <Preferences.h>
#include <esp_attr.h>
#include <esp_system.h>
#include <stdarg.h>

#include "config.h"

namespace {

constexpr uint32_t RECORD_MAGIC {0xA1A70001};
constexpr uint32_t RTC_MAGIC    {0x5AFE7135};

// Times before this are an unset clock
constexpr time_t CLOCK_VALID_AFTER {1600000000};

AlarmLog::Record s_current;
AlarmLog::Record s_last;
uint16_t         s_carryFrom {0};  // first entry added after finish()
bool             s_dirty {false};
uint32_t         s_lastSaveMs {0};
bool             s_saveFailed {false};
const char*      s_resetReason {"?"};
uint32_t         s_lastAliveBeforeBoot {0};

// Survives a reset (crash, watchdog, brownout, software restart) but not a
// power loss
RTC_NOINIT_ATTR uint32_t s_rtcMagic;
RTC_NOINIT_ATTR uint32_t s_rtcLastAlive;

Preferences s_prefs;

void save(const char* key, const AlarmLog::Record& r) {
  s_prefs.begin(ALARMLOG_NAMESPACE, false);
  if (s_prefs.putBytes(key, &r, sizeof(r)) != sizeof(r)) s_saveFailed = true;
  s_prefs.end();
}

void saveCurrent() {
  save("cur", s_current);
  s_dirty = false;
  s_lastSaveMs = millis();
}

void load(const char* key, AlarmLog::Record& r) {
  if (s_prefs.getBytesLength(key) == sizeof(r)) s_prefs.getBytes(key, &r, sizeof(r));
  if (r.magic != RECORD_MAGIC || r.count > AlarmLog::MAX_ENTRIES || r.stage > AlarmLog::DONE) {
    r = AlarmLog::Record{};
  }
  r.alarm[sizeof(r.alarm) - 1] = '\0';
  r.outcome[sizeof(r.outcome) - 1] = '\0';
}

const char* resetReasonText(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:   return "power on";
    case ESP_RST_EXT:       return "external reset pin";
    case ESP_RST_SW:        return "software restart";
    case ESP_RST_PANIC:     return "crash (panic)";
    case ESP_RST_INT_WDT:   return "interrupt watchdog";
    case ESP_RST_TASK_WDT:  return "task watchdog";
    case ESP_RST_WDT:       return "other watchdog";
    case ESP_RST_DEEPSLEEP: return "deep sleep wake";
    case ESP_RST_BROWNOUT:  return "brownout (power dip)";
    case ESP_RST_SDIO:      return "SDIO";
    default:                return "unknown";
  }
}

void addV(const char* fmt, va_list args) {
  AlarmLog::Record& r{s_current};
  if (r.stage == AlarmLog::NONE) return;
  size_t slot{r.count};
  if (slot >= AlarmLog::MAX_ENTRIES) {
    slot = AlarmLog::MAX_ENTRIES - 1;  // keep the latest in the last slot
    r.dropped++;
  } else {
    r.count++;
  }
  AlarmLog::Entry& e{r.entries[slot]};
  const time_t now{time(nullptr)};
  e.time = now > CLOCK_VALID_AFTER ? (uint32_t)now : 0;
  e.uptimeMs = millis();
  vsnprintf(e.text, sizeof(e.text), fmt, args);
  s_dirty = true;
}

}  // namespace

namespace AlarmLog {

void begin() {
  const esp_reset_reason_t reason{esp_reset_reason()};
  s_resetReason = resetReasonText(reason);
  if (reason != ESP_RST_POWERON && s_rtcMagic == RTC_MAGIC) {
    s_lastAliveBeforeBoot = s_rtcLastAlive;
  }
  s_rtcMagic = RTC_MAGIC;
  s_rtcLastAlive = 0;

  s_prefs.begin(ALARMLOG_NAMESPACE, true);
  load("cur", s_current);
  s_carryFrom = s_current.count;
  load("last", s_last);
  s_prefs.end();
}

void loop() {
  const time_t now{time(nullptr)};
  if (now > CLOCK_VALID_AFTER) s_rtcLastAlive = (uint32_t)now;
  if (s_dirty && millis() - s_lastSaveMs >= LOG_SAVE_INTERVAL_MS) saveCurrent();
}

void arm(time_t at, const char* alarm) {
  static Record old;  // ~3 KB: keep it off the loop task's stack
  old = s_current;
  const uint16_t from{old.stage == DONE ? s_carryFrom : old.count};
  s_current = Record{};
  for (uint16_t i{from}; i < old.count; i++) s_current.entries[s_current.count++] = old.entries[i];
  s_current.magic = RECORD_MAGIC;
  s_current.alarmAt = (uint32_t)at;
  s_current.stage = WAITING;
  strlcpy(s_current.alarm, alarm, sizeof(s_current.alarm));
  saveCurrent();
}

void retarget(time_t at, const char* alarm) {
  s_current.alarmAt = (uint32_t)at;
  strlcpy(s_current.alarm, alarm, sizeof(s_current.alarm));
  saveCurrent();
}

void setStage(Stage stage) {
  s_current.stage = stage;
  saveCurrent();
}

void add(const char* fmt, ...) {
  va_list args;
  va_start(args, fmt);
  addV(fmt, args);
  va_end(args);
}

void addv(const char* fmt, va_list args) { addV(fmt, args); }

void finish(const char* fmt, ...) {
  if (s_current.stage == NONE) return;
  va_list args;
  va_start(args, fmt);
  vsnprintf(s_current.outcome, sizeof(s_current.outcome), fmt, args);
  va_end(args);
  s_current.stage = DONE;
  s_carryFrom = s_current.count;
  s_last = s_current;
  save("last", s_last);
  saveCurrent();
}

const Record& current() { return s_current; }
const Record& last() { return s_last; }

const char* resetReason() { return s_resetReason; }
uint32_t    lastAliveBeforeBoot() { return s_lastAliveBeforeBoot; }
bool        saveFailed() { return s_saveFailed; }

}  // namespace AlarmLog

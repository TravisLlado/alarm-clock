#pragma once

// AlarmLog - a debug record of what happened with an alarm, and why
//
// One record follows the next scheduled alarm from the moment it becomes the
// next one until it's over: schedule changes and reboots before it, the bed
// reading and the decision at alarm time, every change in the bed count,
// every getting-up / back-in-bed decision with its timing, the volume, and
// how it ended. When it's over the record becomes the "last" record and a
// new one starts for the alarm after.
//
// Both records are saved to flash, so they survive reboots and power loss.
// The current record is saved at most every LOG_SAVE_INTERVAL_MS, so a crash
// loses at most the last few seconds. Nothing is printed by this module; the
// console's `debug` command shows the records.
//
// Loop task only.

#include <Arduino.h>
#include <time.h>

namespace AlarmLog {

  enum Stage : uint8_t {
    NONE,     // no record
    WAITING,  // alarm not due yet
    RUNNING,  // alarm went off, session in progress
    DONE,     // over; `outcome` says how
  };

  struct Entry {
    uint32_t time;      // Unix seconds, 0 = clock not set yet (early boot)
    uint32_t uptimeMs;  // millis() when logged
    char     text[56];
  };

  constexpr size_t MAX_ENTRIES {40};

  struct Record {
    uint32_t magic;          // layout version; anything else is discarded
    uint32_t alarmAt;        // scheduled Unix time
    uint8_t  stage;          // Stage
    uint8_t  reserved;
    uint16_t count;          // entries used
    uint16_t dropped;        // entries lost once full (the last slot keeps
                             // being overwritten, so the latest is kept)
    uint16_t reserved2;
    char     alarm[28];      // "1 (06:00 weekdays)"
    char     outcome[96];
    Entry    entries[MAX_ENTRIES];
  };

  // Load both records from flash and note why the chip reset. Call first
  // thing in setup().
  void begin();

  // Heartbeat and throttled save. Call every loop.
  void loop();

  // Start a new current record for the alarm at `at`. The old current record
  // is dropped, so finish() it first. Entries added after finish() (e.g. at
  // boot, before the next alarm is known) carry over into the new one.
  void arm(time_t at, const char* alarm);

  // The schedule changed before the alarm went off: follow the new one
  void retarget(time_t at, const char* alarm);

  void setStage(Stage stage);

  // Add an entry to the current record (printf-style, cut to fit)
  void add(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
  void addv(const char* fmt, va_list args);

  // The alarm is over: set the outcome, and make this the last record
  void finish(const char* fmt, ...) __attribute__((format(printf, 1, 2)));

  const Record& current();
  const Record& last();

  // Why the chip last reset ("power on", "panic", "brownout", ...)
  const char* resetReason();

  // Unix time the loop was last running before this boot, from memory that
  // survives a reset but not a power loss. 0 if unknown.
  uint32_t lastAliveBeforeBoot();

  // A flash save failed since boot (flash full?)
  bool saveFailed();

}  // namespace AlarmLog

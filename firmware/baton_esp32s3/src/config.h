#pragma once
// Your Wi-Fi. Leave empty to set it from the web page (the board opens "Baton-setup" first).
#define BATON_WIFI_SSID ""
#define BATON_WIFI_PASS ""
#define BATON_HOSTNAME "baton"           // http://baton.local/
#define BATON_AP_NAME "Baton-setup"
#define BATON_AP_PASS "baton1234"        // at least 8 characters
#define BATON_HOLD_EXTRA 48              // characters to wait for after the anchor before stitching
#define BATON_MAX_ANSWER (96 * 1024)     // longest answer kept for hand-offs (PSRAM)
#define BATON_HTTP_TIMEOUT_MS 30000

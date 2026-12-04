"""Constants for the Origin Energy integration."""

DOMAIN             = "origin_energy"
CONF_AGREEMENT_ID  = "agreement_id"

# How often to poll the Origin Energy API (in seconds)
# Billing data updates at most once per day so 30 min is plenty
SCAN_INTERVAL_SECS = 1800

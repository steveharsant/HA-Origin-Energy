# Origin Energy — Home Assistant Custom Component

Adds Origin Energy electricity usage sensors to Home Assistant via the Origin Energy GraphQL API.

## Installation

1. Copy the `custom_components/origin_energy` folder into your HA config directory:
   ```
   <config>/custom_components/origin_energy/
   ```

2. Restart Home Assistant.

3. Go to **Settings → Devices & Services → Add Integration** and search for **Origin Energy**.

4. Enter your credentials:
   - **Email** — your Origin Energy login email
   - **Password** — your Origin Energy password
   - **Agreement ID** — found in your Origin Energy account URL when logged in (e.g. `19861832`)

## Sensors

All sensors are grouped under a single **Origin Energy** device.

| Sensor | Description | Unit |
|---|---|---|
| Current Bill Cost | Total cost so far this billing period | AUD |
| Current Bill Usage Cost | Energy usage component of the bill | AUD |
| Current Bill Supply Cost | Daily supply/connection charge component | AUD |
| Current Bill Net | Total cost minus feed-in earnings | AUD |
| Current Bill Cost Per Day | Average daily net cost | AUD |
| Predicted Bill | Projected full-cycle bill based on daily average | AUD |
| Current Bill Consumed Energy | kWh consumed from grid this period | kWh |
| Current Bill Feed-in Energy | kWh exported to grid this period | kWh |
| Current Bill Feed-in Earnings | $ earned from solar feed-in this period | AUD |
| Billing Period Days Elapsed | Days since billing period started | days |
| Billing Period Days Remaining | Days until billing period ends | days |
| Last Meter Reading Date | Timestamp of the most recent meter read | timestamp |

## Update Frequency

Data is polled every **30 minutes**. Origin Energy typically updates meter data once per day so more frequent polling is unnecessary.

## Energy Dashboard

To use the **Consumed Energy** and **Feed-in Energy** sensors in the HA Energy Dashboard:
1. Go to **Settings → Dashboards → Energy**
2. Under **Electricity grid**, add `Current Bill Consumed Energy` as *Grid consumption*
3. Under **Solar panels**, add `Current Bill Feed-in Energy` as *Return to grid*

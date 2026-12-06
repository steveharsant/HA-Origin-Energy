# Origin Energy for Home Assistant

Shows your Origin Energy electricity bill so far, and adds Origin's hourly
cost and usage to the Home Assistant Energy dashboard.

It reads the same data as Origin's My Account website. Origin does not offer a
public API; if Origin changes its website, this integration can stop working.

## Install with HACS

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/steveharsant/HA-Origin-Energy` with the type **Integration**.
3. Find **Origin Energy** in HACS and select **Download**.
4. Restart Home Assistant.

## Set up

Origin asks for a one-time code (SMS or email) at every login, and Home
Assistant cannot receive it. So you log in once in your browser:

1. Go to **Settings → Devices & services → Add integration → Origin Energy**.
2. Open the login link that the form shows, log in, and enter Origin's code.
3. Origin then opens your account page. Copy the whole address from the
   browser's address bar (it contains `code=`) and paste it into the form
   within a few minutes.

Home Assistant then stays logged in with a refresh token. It does not store
your password. If Origin ends the session (for example, after a password
change), Home Assistant shows a **Reconfigure** notice; repeat the steps above.

The integration finds your current electricity contract by itself. Origin
issues a new contract number at each renewal.

## Sensors

All sensors are on one **Origin Energy** device. Totals cover the current
billing cycle and include only the hours that Origin has meter data for.

| Sensor | Description |
|---|---|
| Current bill cost | Usage and supply charges so far |
| Current bill usage cost | Usage charges so far |
| Current bill supply cost | Daily supply charges so far |
| Current bill feed-in earnings | Solar feed-in credit so far |
| Current bill net | Cost minus feed-in earnings |
| Net cost per day | Average net cost of the whole days with data |
| Predicted bill | Net cost per day × days in the cycle |
| Current bill grid consumption | kWh from the grid so far |
| Current bill feed-in energy | kWh sent to the grid so far |
| Billing period start / end | Dates of the current cycle |
| Billing period days elapsed / remaining | Days in the cycle |
| Last meter reading | Time of the latest data Origin has |

## Energy dashboard

Origin's meter data arrives one to two days late, so sensors cannot place it
on the right hours. The integration writes hourly statistics instead, filled
back to the start of your current contract:

| Statistic | Use in the Energy dashboard |
|---|---|
| `origin_energy:grid_cost` | Grid consumption → *Use an entity tracking the total costs* |
| `origin_energy:feed_in_earnings` | Return to grid → *Use an entity tracking the total received* |
| `origin_energy:grid_consumption` | Grid consumption (if you have no local meter) |
| `origin_energy:grid_feed_in` | Return to grid (if you have no local meter) |

Costs include the daily supply charge. Recent days update as Origin receives
meter reads.

## Update frequency

Origin is polled every hour.

## Development

```sh
pip install -r requirements_test.txt ruff mypy
ruff check . && ruff format --check .
mypy --strict --ignore-missing-imports custom_components/origin_energy
pytest
```

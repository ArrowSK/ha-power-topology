# Power Topology

Power Topology helps Home Assistant users spot meters that may already include another socket’s consumption. It listens to reported values without operating switches or changing the Energy dashboard.

## Installation

In HACS, open **Custom repositories**, add `https://github.com/ArrowSK/ha-power-topology` as an **Integration**, download Power Topology and restart Home Assistant. Under **Settings → Devices & services → Add integration**, select **Power Topology**. One instance covers all areas and integrations.

For manual installation, copy `custom_components/power_topology` into the corresponding folder under your Home Assistant configuration directory. Restart and add the integration as above.

## Reading the results

Open `sensor.power_topology` in Developer Tools → States. A parent is a possible upstream meter whose readings include the child. Check wiring before changing accounting. To avoid double counting, use the parent or its children for a total.

- **waiting** means fewer than two power channels are reporting.
- **learning** means evidence is still insufficient. An empty list cannot establish independence.
- **suspected** means a passive pattern or repeated switch evidence warrants investigation.
- **strong** and **confirmed** describe switch evidence only. Even a confirmed pattern is statistical. Synchronized loads can mimic nesting.

The sensor reports eligible channels by integration, missing readings (up to 20 IDs), unpaired switches, switch changes, ignored events and load changes. `relationships` shows up to five promoted switch relationships. `passive_suggestions` shows up to ten possible upstream links. Support is the share of evaluated comparisons that matched, not a probability of physical wiring.

## How it works

The integration discovers device-backed power sensors in W or kW, regardless of vendor. Known derived platforms such as Powercalc and templates are excluded. Device metadata cannot prove a meter is physical. Energy-only counters without live power cannot be analysed. Discovery runs at setup, after Home Assistant starts and every five minutes.

**Switch evidence.** A switch change is evaluated after 22 seconds. The child must move at least 5 W in the expected direction. Concurrent switching, ambiguous matches and missing samples can prevent a decision. A suspected link needs three consecutive matches and at least 75% support. Strong requires five matches and 85%. Confirmed requires eight matches, both directions and 90%. Known intermediate meters can mark an ancestor as indirect.

**Passive evidence.** Once per minute the learner compares cached readings without polling devices. This covers appliances cycling behind always-on sockets and individually reported strip channels. The primary comparison needs a child change of at least 12 W, a similar signed upstream change and at least 4 W of extra upstream load at both ends. Six matches with at least two rises and two falls, 80% support and no credible reverse relationship are required. For devices drawing up to 40 W, changes from 2 W to below 12 W also count when only one upstream meter matches. Suggestions depending on these smaller steps need twelve matches, four in each direction and 90% support. Contradictions weaken candidates. Sibling channels on a single device are excluded. Constant loads, slow reporting and changes split across sample boundaries may be missed.

Single-channel devices support switch matching. For multi-channel devices, a ZHA switch can be matched through its exact electrical measurement endpoint. Unmapped channels still participate in passive comparisons. Configuration switches are excluded.

## Persistence and upgrades

Version 0.2 reads 0.1 relationship data. It also retains diagnostic counters and the last observation across restarts. Recent changes are saved after a short delay, so an abrupt power loss may lose pending observations. Each evidence set retains up to 200 relationships over 100 days. Counters are cumulative. Raw sample snapshots stay in memory and restart with a fresh baseline.

## Development

Use Python 3.13 and install `pytest` and `homeassistant==2026.2.3` in a virtual environment. Run `python -m pytest -q`. CI also runs hassfest and HACS validation.

## Licence

Power Topology is distributed under the [GNU General Public License, version 3 only](LICENSE) (GPL-3.0-only).

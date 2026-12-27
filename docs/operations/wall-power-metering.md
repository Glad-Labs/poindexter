# Wall-power metering

Poindexter can measure what your PC really draws from the wall. It uses that to work out the electricity cost of each post, and to warn you when the mains voltage or the power supply has a problem.

You need a Shelly smart plug (Gen 2 or newer) for the wall reading. Without one, the cost is based on an estimate from the CPU and graphics card.

## Set up the plug

1. Plug **only the PC** (and its UPS, if you have one) into the Shelly. Monitors go elsewhere, or they are counted too.
2. Connect the plug to your Wi-Fi and give it a fixed address in your router. You don't need a Shelly cloud account.
3. Add its address to `~/.poindexter/bootstrap.toml`:

   ```toml
   shelly_psu_url = "http://192.168.1.50"
   ```

4. Restart the service that reads it:

   ```bash
   bash scripts/start-stack.sh up -d gpu-exporter
   ```

5. Check that it works. You should see a number of watts:

   ```bash
   curl -s http://localhost:9835/metrics | grep psu_total_power_watts
   ```

Nothing there? Ask the plug directly, with its own address. If that fails too, the plug is off the network:

```bash
curl "http://192.168.1.50/rpc/Switch.GetStatus?id=0"
```

## Which reading is used for the cost

The best one available:

1. The Shelly plug. This is what your electricity company bills.
2. iCUE's log file. Windows only.
3. An estimate from the CPU and graphics card.
4. A fixed 150 watts.

When it has had to use an estimate for 3 checks in a row (about 15 minutes), you are paged once. Change that with `psu_watchdog_degraded_cycles_before_page`. When the plug is back you get a notice on Discord.

## What each number measures

```
wall ──[ Shelly plug ]──▶ UPS ──[ power supply input ]──▶ power supply ──▶ PC parts
```

These points give different numbers, and that is normal. The plug shows more than the power supply does, because the UPS uses some power itself.

| Reading                                               | From                                                  | In Prometheus                                                              |
| ----------------------------------------------------- | ----------------------------------------------------- | -------------------------------------------------------------------------- |
| Wall voltage, watts, amps                             | Shelly plug                                           | `psu_line_voltage_volts`, `psu_total_power_watts`, `psu_line_current_amps` |
| UPS voltage, load, battery                            | [NUT](ups-monitoring.md)                              | `network_ups_tools_*`                                                      |
| Power supply input, output voltages, temperature, fan | Corsair HX1500i, through Linux's `corsair-psu` driver | `node_hwmon_*` with `chip=~".*1b1c:1c1f.*"`                                |
| CPU and motherboard temperatures and fans             | Linux's own drivers                                   | `node_hwmon_*`                                                             |
| Pump, coolant and iCUE LINK fans                      | [OpenLinkHub](water-loop-monitoring.md)               | `openlinkhub_*`                                                            |
| Graphics cards                                        | `nvidia-smi`                                          | `nvidia_gpu_*`                                                             |
| Each pin of the graphics card's power plug            | A sensor on ASUS ROG Astral cards                     | `gpu_12vhpwr_pin_volts`, `gpu_12vhpwr_pin_current_amps`                    |

They are all on the **Hardware & Power** dashboard. A reading your hardware doesn't have simply isn't there, and its alerts stay quiet.

For the power supply you don't have to install anything. The driver also reads other Corsair HXi and RMi models, but they have another number than `1c1f`, so the dashboard and alerts don't show them yet. Don't let another program, such as OpenLinkHub or liquidctl, read it as well: only one can.

## Alerts

| Alert                        | Fires when                                                                        | You get |
| ---------------------------- | --------------------------------------------------------------------------------- | ------- |
| `MainsVoltageLow`            | Below 92% of normal for 30 minutes                                                | Notice  |
| `MainsVoltageCritical`       | Below 87% of normal for 1 minute. The PC may switch off                           | Page    |
| `PsuVrmTempHigh`             | The power supply is above 85 °C for 10 minutes                                    | Notice  |
| `PsuRailVoltageOutOfBand`    | An output voltage is more than 5% off for 5 minutes                               | Notice  |
| `GpuPowerPinCurrentHigh`     | One pin carries more than 8 A for 3 minutes                                       | Notice  |
| `GpuPowerPinCurrentCritical` | One pin carries more than 9.2 A for 1 minute. It can melt                         | Page    |
| `GpuPowerPinImbalance`       | The pins differ by more than 3 A for 10 minutes. Often a plug that isn't fully in | Notice  |

**The two mains alerts are off until you say what your normal voltage is.** Use 120 in North America, 230 in most other places:

```bash
poindexter settings set prometheus.threshold.psu_nominal_line_voltage_volts 120 --allow-new
```

The limits can be changed the same way. Their names are in `DEFAULT_THRESHOLDS` in `services/prometheus_rule_builder.py`. A change is active within 5 minutes.

### When the mains voltage is low

A PC that switches off because of low voltage leaves nothing in its logs. So compare voltage and watts on the dashboard:

- **The voltage drops when the PC works hard.** The wiring or the outlet before the plug is the problem. Call an electrician. If the plug or outlet feels warm, stop using it: that is a fire risk.
- **It drops regardless of the PC.** It comes from the power company. A UPS that corrects voltage (line-interactive, pure sine wave) helps.

These alerts can't see a dip shorter than about 30 seconds. Only a UPS protects against those.

## The plug can switch the PC off

The Shelly is also a switch. If it turns off while there is power, the PC runs on the UPS until the battery is empty. The brain notices this and switches it back on. See [Outlet guard](ups-monitoring.md#outlet-guard--the-brain-turns-our-own-outlet-back-on).

## For developers

- **Never write a full `chip` name in a query.** Part of it changes at every start. Match `1b1c:1c1f`, as above. The bus number of the graphics card's pin sensor changes too, so the reader looks for it each time.
- **The numbers are collected in the background** every 10 seconds or so, and `:9835` returns the last set. A slow sensor can't delay Prometheus or the brain.
- The code is in `scripts/nvidia-smi-exporter.py` (reading), `brain/psu_power.py` (choosing a source) and `services/prometheus_rule_builder.py` (alerts).

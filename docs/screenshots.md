# Screenshots

Generated in demo mode (seed 42) by `tools/screenshots.py`.

- [Overview](#overview)
- [DSL](#dsl)
- [Outages & SLA](#outages--sla)
- [Wi-Fi](#wi-fi)
- [System & Energy](#system--energy)
- [Devices](#devices)
- [Traffic](#traffic)
- [Smart Home & DECT](#smart-home--dect)
- [Telephony](#telephony)
- [Event Log](#event-log)
- [Data Quality](#data-quality)

## Overview

Current key figures of the FRITZ!Box with deltas against the state 30 days ago and the availability of the selected period, followed by sparklines of sync rate, SNR margin, CPU temperature and active devices and a table of the latest warnings and errors.

![Overview](images/screenshot_overview.jpg)

## DSL

Quality of the DSL line from the FRITZ!Box snapshots. Dashed lines show the technical limit (DSLAM) and the line capacity; a rate that stays below them means the line was throttled.

![DSL](images/screenshot_dsl.jpg)

### Sync rate

Down- and upstream sync rate over time, its distribution and key figures.

![Sync rate](images/screenshot_dsl_sync_rate.jpg)

### Signal quality

SNR margin (higher is more stable) and line attenuation (lower is better).

![Signal quality](images/screenshot_dsl_signal_quality.jpg)

### Errors

DSL error counters (ES, SES, CRC, uncorrected DTUs) per interval, optionally log-scaled.

![Errors](images/screenshot_dsl_errors.jpg)

### Details & Spectrum

Hourly values of the last 7 days from the newest snapshot and the current DSL spectrum.

![Details & Spectrum](images/screenshot_dsl_details_and_spectrum.jpg)

## Outages & SLA

Outages derived from the device log: an outage starts when the DSL sync is lost and ends when the internet connection is back. Shows count, total, median and longest outage.

![Outages & SLA](images/screenshot_outages.jpg)

### Calendar

Calendar heatmap with one cell per day; the darker the red, the more outages.

![Calendar](images/screenshot_outages_calendar.jpg)

### Pattern & Duration

Outages by weekday and hour, and the distribution of their durations.

![Pattern & Duration](images/screenshot_outages_pattern_and_duration.jpg)

### Timeline

Outage minutes per week or month and the data rates negotiated after each resync.

![Timeline](images/screenshot_outages_timeline.jpg)

### Availability (SLA)

Availability per year and month against the SLA target, plus the 10 longest outages.

![Availability (SLA)](images/screenshot_outages_availability_sla.jpg)

### Causes

Connection-relevant device log events per month and category.

![Causes](images/screenshot_outages_causes.jpg)

## Wi-Fi

Airtime is the share of time the radio channel is busy (own and foreign networks); permanently high values point to congestion or interference. Band and threshold are selectable.

![Wi-Fi](images/screenshot_wlan.jpg)

### Airtime

Airtime over time for the selected band with threshold, as heatmap and as boxplot.

![Airtime](images/screenshot_wlan_airtime.jpg)

### Channels

Radio channel used by the FRITZ!Box per band over time and how often each channel was used.

![Channels](images/screenshot_wlan_channels.jpg)

### Neighbors

Foreign WLAN networks in range over time and per channel; many on one channel mean more interference.

![Neighbors](images/screenshot_wlan_neighbors.jpg)

## System & Energy

Load and temperature of the FRITZ!Box. The band shows minimum to maximum per day, the line the daily mean.

![System & Energy](images/screenshot_system.jpg)

### CPU

CPU usage per day and its distribution.

![CPU](images/screenshot_system_cpu.jpg)

### Temperature

CPU temperature per day, a date-by-time-of-day heatmap and its distribution.

![Temperature](images/screenshot_system_temperature.jpg)

### RAM

RAM usage per day and its distribution.

![RAM](images/screenshot_system_ram.jpg)

### Energy

Share of each component in the energy consumption of the FRITZ!Box (daily mean, stacked).

![Energy](images/screenshot_system_energy.jpg)

## Devices

Number of devices connected to the FRITZ!Box (active, online, WLAN, LAN), new and vanished devices per month or week, and a searchable table of the devices in the newest snapshot.

![Devices](images/screenshot_devices.jpg)

## Traffic

Data volume of the internet access (downstream received, upstream sent) in GiB, reconstructed from the FRITZ!Box counters.

![Traffic](images/screenshot_traffic.jpg)

### Month

Monthly traffic as bars with a table.

![Month](images/screenshot_traffic_month.jpg)

### Day

Daily traffic for the selected period.

![Day](images/screenshot_traffic_day.jpg)

### Year

Yearly totals as chart and table.

![Year](images/screenshot_traffic_year.jpg)

## Smart Home & DECT

Temperatures, battery levels and connection state of the FRITZ!DECT devices as well as radio channel and interference of the DECT base.

![Smart Home & DECT](images/screenshot_smarthome.jpg)

### Smart Home

Device temperatures, battery levels against an adjustable threshold and a table of the latest state.

![Smart Home](images/screenshot_smarthome_smart_home.jpg)

### DECT

DECT channel, interference and handsets over time.

![DECT](images/screenshot_smarthome_dect.jpg)

## Telephony

Evaluation of the call list. Only counts and durations are shown, no phone numbers or names.

![Telephony](images/screenshot_telephony.jpg)

## Event Log

Device log events of the FRITZ!Box, categorized automatically and filterable, plus the history of changes of the external IP address. The period follows the log, not the sidebar.

![Event Log](images/screenshot_eventlog.jpg)

## Data Quality

Checks whether the snapshots are gap-free and whether the FRITZ!Box queries succeeded: gaps between snapshots longer than one day and the program versions involved.

![Data Quality](images/screenshot_quality.jpg)

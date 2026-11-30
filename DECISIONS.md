# DECISIONS.md

> **Candidate draft - personalise before submission.** The brief asks for this section in your own words. Verify the assumptions and rewrite it so you can defend every sentence.

## 1. The visit

I would send the technician to **S06 - South Hills Fire Station**. First, compare the logger clock with the live UTC time in a `$GPRMC` sentence. After the 24 March battery replacement, GPS is six hours ahead of the logger and the CSV timestamp sequence rolls backward from 16:00 to 10:10. Shifting the rows after that point by six hours restores 6,048 unique observations at exact 10-minute intervals. This affects the timing of every channel, not just one sensor.

In one hour: (1) compare logger, GPS and a trusted UTC reference; (2) inspect the backup battery and reboot history; (3) set the logger timezone to UTC and enable GPS time discipline; (4) power-cycle and check that the clock persists; and (5) verify the next two records and RMC fix. S02 is second-best: its uncalibrated pressure-board swap affects one channel, whereas S06's clock affects all channels.

## 2. My least certain call

I would **keep, but annotate, S04 temperature after the 15 March repaint**. The station-minus-peer residual rises about 1.8 C in bright sun, but changes only about -0.4 C in low irradiance. That is consistent with a radiation-shield exposure effect, but peer stations are not calibrated co-located references. A second calibrated thermometer in an independent aspirated shield beside S04 on a clear day would best settle it.

## 3. Where the AI was wrong

An early draft recommended, in effect, **“drop S06's repeated timestamps as duplicates.”** Source-row order and GPS time showed that these were real observations with a clock rollback; dropping them would lose data. The checker now corrects time only when a stable GPS offset and restored 10-minute cadence agree. I also initially treated RMC field 9 as the date; inspection of the raw sentence showed it is course, while the date is field 10. I fixed the parser and checked the resulting timestamps against the CSV.

## 4. Next year

For 500 stations I would keep immutable raw data, schema/cadence checks, GPS clock validation, flatline/gap detection and maintenance-linked peer comparisons. I would precompute regional/elevation-aware baselines instead of comparing every station with every other station, then add instrument metadata, seasonal and time-of-day baselines, confidence/severity scores and a review queue. I would drop global absolute thresholds as the main classifier. I would not train a classifier from this single unlabelled pack. I would refuse to automate sensor recalibration, causal diagnosis from notes or gap imputation without independent evidence. Only deterministic fixes, such as a GPS-confirmed clock shift or identical duplicate removal, should run unattended.

## 5. By hand: S04 solar noon on 20 March 2025

S04 longitude is 105.146 degrees west. At four minutes per degree, the longitude offset is 105.146 x 4 = 420.6 minutes = 7 h 00 min 35 s. Mean solar noon is therefore about 19:00:35 UTC. The equation of time near 20 March is roughly -8 minutes, giving apparent solar noon near **19:09 UTC**. This is a useful independent check of the GHI timing; S04's largest GHI reading that day is at 19:40 UTC, close to the solar-midday window.

# DECISIONS.md

## 1. The visit

I would choose **S06 – South Hills Fire Station** for the technician's visit. The main reason is that its clock problem affects the timestamps of all six weather parameters, rather than just one sensor.

Before changing anything, I would first compare the logger time with the GPS UTC time. After the battery replacement on 24 March, the GPS time is six hours ahead of the logger. In the weather CSV, the timestamps also move backwards from 16:00 to 10:10. When I add six hours to the records after this point, the sequence becomes continuous again, with 6,048 unique records at 10-minute intervals.

During the one-hour visit, I would check the logger clock against a trusted UTC reference, inspect the backup battery and reboot history, and check whether GPS time synchronisation is enabled. I would then correct the timezone configuration, restart the logger and verify that the next few readings have the correct timestamps.

S02 would be my second choice because its pressure sensor was replaced without calibration. However, that problem is limited to one channel, while the S06 clock issue affects the timing of the entire station.

## 2. My least certain call

The decision I am least certain about is to **keep the S04 temperature readings after the 15 March maintenance event, but add a warning**.

The maintenance log mentions that the post supporting the radiation shield was repainted white. After this, I noticed that the temperature difference compared with nearby stations increased by around 1.8°C during bright sunlight. During low sunlight, the difference was much smaller, around -0.4°C.

This could indicate that the repainting affected the temperature measurement, but I cannot confirm that it was the actual cause. Nearby stations are not calibrated reference instruments, so using them alone would not be enough to reject the readings.

The most useful way to confirm this would be to place a calibrated thermometer in an independent aspirated radiation shield next to S04 and compare both readings on a clear day.

## 3. Where the AI was wrong

One mistake in the early AI-assisted analysis was treating the repeated S06 timestamps as duplicate records that could simply be removed. When I checked the original CSV row order and compared it with the GPS timestamps, I found that these were actually valid observations recorded after a clock rollback. Removing them would have resulted in losing useful data. I therefore used a six-hour correction, supported by the GPS evidence.

Another issue was with the GPS parser. An early parsing attempt used the wrong field positions because the NMEA sentence was preceded by an additional logger timestamp in the file. I checked the original `$GPRMC` sentences and corrected the parsing so that GPS time and date were read from the correct fields.

## 4. Next year

For 500 stations, I would keep the basic checks for missing records, duplicate timestamps, clock errors, sensor freezes and physically invalid readings. I would also improve the comparison between stations by considering their location, elevation and local weather conditions.

I would add a confidence or severity score so that the system can prioritize the most important issues for human review. Instead of comparing every station with every other station, I would use regional and elevation-based reference groups.

I would not rely on a machine-learning classifier trained on this dataset because we do not have labelled examples of confirmed sensor failures. I would also avoid automatically correcting sensor readings or filling missing data without enough evidence. Sensor recalibration and decisions about the actual cause of a fault should remain under human supervision.

## 5. By hand: S04 solar noon on 20 March 2025

The longitude of S04 is approximately 105.146° W.

Since every degree of longitude represents roughly four minutes of solar time:

105.146 × 4 = 420.6 minutes, which is approximately 7 hours.

So, mean solar noon at S04 would be around 19:00 UTC.

The equation of time around 20 March is approximately -8 minutes. Accounting for this, apparent solar noon is roughly **19:09 UTC**.

This calculation is useful for checking the timing of sunlight readings. In the S04 dataset, the highest GHI reading on that date is at 19:40 UTC, around half an hour after the estimated solar noon. This is a useful comparison, although the maximum reading alone does not prove the exact solar-noon time.

---
name: weather
description: Free weather from Open-Meteo - forecast up to 16 days (temperature, rain probability, wind) for any place, the weather of past days, and towns to coordinates. Use for a trip, an outing, an event outdoors, or what the weather is usually like at a season.
---

# Weather (Open-Meteo)

Free, no key; read through the gateway like any page.

- Place to coordinates: `https://geocoding-api.open-meteo.com/v1/search?name=Lisbonne&count=3&language=fr`
  (`latitude`, `longitude`, `timezone`, `country_code`: check it is the right town).
- Forecast, up to 16 days:
  `https://api.open-meteo.com/v1/forecast?latitude=38.72&longitude=-9.14&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max&forecast_days=16&timezone=auto`
  (`hourly=` for hour by hour). `weather_code` follows the WMO codes: 0 clear, 1–3 partly cloudy to overcast,
  45–48 fog, 51–67 drizzle and rain, 71–77 snow, 80–82 showers, 95–99 thunderstorm.
- Past days (a season's usual weather: the same dates over several past years):
  `https://archive-api.open-meteo.com/v1/archive?latitude=38.72&longitude=-9.14&start_date=2026-03-05&end_date=2026-03-07&daily=temperature_2m_max,temperature_2m_min,precipitation_sum&timezone=auto`

Beyond about 7 days a forecast is a trend, not a certainty: say so. For dates further away than 16 days, give
what past years looked like at those dates, presented as such.

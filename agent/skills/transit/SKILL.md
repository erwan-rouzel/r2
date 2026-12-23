---
name: transit
description: Free public transport timetables - trains, buses, trams, coaches across Europe (Transitous, an open journey planner fed by the operators' official data) and Switzerland (transport.opendata.ch, with platforms). Journeys from A to B at a given time, departure boards. Timetables only, no fares. Free.
---

# Public transport timetables

Both services are free, without key or account; they are read through the gateway like any page. Send a
`User-Agent` (`curl -A 'r2-research/1.0'`) and do not fire many requests in a row: they are shared community
services. They give **timetables, not fares**: for prices, see the sellers' sites or resellers, and give the
official site's link prefilled.

Checked on 14 Dec 2026 against Google Maps on six routes (Geneva–Paris, Paris–Lyon,
Lyon–Marseille, Geneva–Zurich, Lausanne–Milan, Annecy–Geneva): every train both found had the same times and
numbers. Transitous sometimes misses an option Google shows (a Trenitalia train in France, a connection with a
bus), and proposes slow regional routes Google leaves out. For a journey that matters, cross-check the trains you
recommend with another source.

## Transitous (Europe)

1. Find the stations: `https://api.transitous.org/api/v1/geocode?text=Paris%20Gare%20de%20Lyon`. Take a result
   of `type` `STOP` (a station), with its `lat`, `lon`. **Start from a station, not a town**: from a town
   centre (type `PLACE`) the walk to the station can exceed the planner's limit and give no result at all.
2. Journeys: `https://api.transitous.org/api/v1/plan?fromPlace=46.2102,6.1424&toPlace=48.8448,2.3735&time=2027-01-15T05:00:00Z&numItineraries=8`
   - `time` is **UTC** (`Z`): 07:00 in Paris in winter is `06:00Z`, in summer `05:00Z`. Add `arriveBy=true`
     to arrive by that time.
   - `itineraries[].legs[]`: `mode` (`HIGHSPEED_RAIL`, `LONG_DISTANCE`, `REGIONAL_RAIL`, `BUS`, `COACH`,
     `TRAM`, `WALK`…), `tripShortName` (train number), `displayName`, `agencyName`, `from.name`, `to.name`,
     `startTime`, `endTime` (**UTC**: convert to local time before giving them). `nextPageCursor` gives the
     next ones (`pageCursor=`).
3. Departure board of a station: `https://api.transitous.org/api/v1/stoptimes?stopId=<id of the STOP>&n=10`
   (`time=` in UTC for another moment).

## transport.opendata.ch (Switzerland, with platforms)

- `https://transport.opendata.ch/v1/connections?from=Geneve&to=Lausanne&date=2027-01-15&time=07:00&limit=4`:
  local times (with their offset), platforms, `products` (IC 1, IR 90…), changes, delays when known.
- `https://transport.opendata.ch/v1/stationboard?station=Lausanne&limit=10`: next departures.

---
name: places
description: Free place data - an address, district or landmark to coordinates and back (OpenStreetMap Nominatim, worldwide; Base Adresse Nationale for French addresses), and public holidays of a country (Nager.Date). Use to get the coordinates other tools need (hotel searches by radius, journeys, weather), to check an address, or to know if a day is a holiday.
---

# Places and public holidays

Free, no key; read through the gateway like any page.

## OpenStreetMap Nominatim (worldwide)

- Search: `https://nominatim.openstreetmap.org/search?q=Baixa%20Lisboa&format=json&limit=3&accept-language=fr`
  (`lat`, `lon`, `display_name`, `type`).
- Reverse: `https://nominatim.openstreetmap.org/reverse?lat=38.7105&lon=-9.1366&format=json`.
- Its usage policy is strict: **one request per second at most**, a `User-Agent` (`curl -A 'r2-research/1.0'`),
  no bulk use. Prefer one well-written query.

## Base Adresse Nationale (France)

`https://api-adresse.data.gouv.fr/search/?q=8+bd+du+port+amiens&limit=3`: official French addresses, with
coordinates (`geometry.coordinates` is longitude then latitude), postcode and town.

## Public holidays

`https://date.nager.at/api/v3/PublicHolidays/2027/CH` (country code in capitals): date, local name, and
`counties` when the holiday is only regional (a Swiss canton, a German Land).

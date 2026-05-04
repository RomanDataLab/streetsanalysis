"""
Fetch Freiburg tram/train trips from EFA-BW API and generate
Kepler.gl Trip layer GeoJSON with timestamps for animated moving points.
"""

import json
import time
import urllib.request
import ssl
from datetime import datetime, timedelta

BASE_URL = "https://efa.vagfr.de/vagfr3"
COORD_FMT = "WGS84%5BDD.DDDDD%5D"  # Request WGS84 coords directly


def fetch_json(url):
    """Fetch JSON from URL with SSL workaround."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def find_terminal_stops(line_number):
    """Find terminal stops for a tram line by querying departures at Bertoldsbrunnen."""
    url = (
        f"{BASE_URL}/XML_DM_REQUEST?outputFormat=JSON&type_dm=stop&name_dm=6930100"
        f"&useRealtime=1&mode=direct&limit=50"
        f"&itdDateDay=5&itdDateMonth=5&itdDateYear=2026"
        f"&itdTimeHour=7&itdTimeMinute=0"
        f"&coordOutputFormat={COORD_FMT}"
    )
    data = fetch_json(url)
    deps = data.get("departureList", [])
    if isinstance(deps, dict):
        deps = [deps]
    if not deps:
        return []

    destinations = {}
    for dep in deps:
        sl = dep.get("servingLine", {})
        if sl.get("symbol") == str(line_number):
            dest_id = sl.get("destID", "")
            dest_name = sl.get("direction", "")
            if dest_id and dest_id not in destinations:
                destinations[dest_id] = dest_name

    return list(destinations.items())


def fetch_trip(origin_id, dest_id, hour=7, minute=0):
    """Fetch a single trip between two stops."""
    url = (
        f"{BASE_URL}/XML_TRIP_REQUEST2?outputFormat=JSON"
        f"&type_origin=stop&name_origin={origin_id}"
        f"&type_destination=stop&name_destination={dest_id}"
        f"&itdDateDay=5&itdDateMonth=5&itdDateYear=2026"
        f"&itdTimeHour={hour}&itdTimeMinute={minute}"
        f"&calcNumberOfTrips=1"
        f"&coordOutputFormat={COORD_FMT}"
    )
    data = fetch_json(url)
    trips = data.get("trips", [])
    if isinstance(trips, dict):
        trips = [trips]
    if not trips:
        return None
    trip = trips[0]
    if isinstance(trip, dict) and "trip" in trip:
        trip = trip["trip"]
    return trip


def parse_path_coords(path_str):
    """Parse EFA path string into WGS84 [lon, lat] pairs."""
    coords = []
    pairs = path_str.strip().split(" ")
    for pair in pairs:
        parts = pair.split(",")
        if len(parts) == 2:
            try:
                lon, lat = float(parts[0]), float(parts[1])
                coords.append([lon, lat])
            except ValueError:
                continue
    return coords


def parse_stop_time(stamp_str):
    """Parse '20260505 08:00:30' to unix timestamp."""
    try:
        dt = datetime.strptime(stamp_str.strip(), "%Y%m%d %H:%M:%S")
    except ValueError:
        try:
            dt = datetime.strptime(stamp_str.strip(), "%Y%m%d %H:%M")
        except ValueError:
            return None
    return dt.timestamp()


def interpolate_timestamps(coords, stop_seq):
    """Assign timestamps to each path coordinate by interpolating between stops."""
    if not coords or not stop_seq:
        return []

    # Get stop positions and times
    stop_points = []
    for stop in stop_seq:
        ref = stop.get("ref", {})
        c = ref.get("coords", "")
        parts = c.split(",")
        if len(parts) != 2:
            continue
        try:
            lon, lat = float(parts[0]), float(parts[1])
        except ValueError:
            continue

        dep_t = ref.get("depDateTimeSec") or ref.get("depDateTime")
        arr_t = ref.get("arrDateTimeSec") or ref.get("arrDateTime")
        t_str = dep_t or arr_t
        if not t_str:
            continue
        ts = parse_stop_time(t_str)
        if ts is None:
            continue
        stop_points.append({"lon": lon, "lat": lat, "ts": ts})

    if len(stop_points) < 2:
        return []

    # Find nearest path coord index for each stop
    def nearest_idx(target_lon, target_lat, start_idx=0):
        best_i = start_idx
        best_d = float("inf")
        for i in range(start_idx, len(coords)):
            dx = coords[i][0] - target_lon
            dy = coords[i][1] - target_lat
            d = dx * dx + dy * dy
            if d < best_d:
                best_d = d
                best_i = i
        return best_i

    stop_indices = []
    last_idx = 0
    for sp in stop_points:
        idx = nearest_idx(sp["lon"], sp["lat"], last_idx)
        stop_indices.append({"idx": idx, "ts": sp["ts"]})
        last_idx = idx

    # Interpolate timestamps for all coords
    timestamps = [0.0] * len(coords)
    for si in range(len(stop_indices) - 1):
        i1 = stop_indices[si]["idx"]
        i2 = stop_indices[si + 1]["idx"]
        t1 = stop_indices[si]["ts"]
        t2 = stop_indices[si + 1]["ts"]
        if i2 <= i1:
            i2 = i1 + 1
        for i in range(i1, min(i2 + 1, len(coords))):
            frac = (i - i1) / (i2 - i1) if i2 != i1 else 0
            timestamps[i] = t1 + frac * (t2 - t1)

    # Fill edges
    if stop_indices:
        for i in range(0, stop_indices[0]["idx"]):
            timestamps[i] = stop_indices[0]["ts"]
        last = stop_indices[-1]
        for i in range(last["idx"], len(coords)):
            timestamps[i] = last["ts"]

    return timestamps


def build_trip_geojson_feature(trip, line_name, direction, color):
    """Build a GeoJSON feature for a single trip leg with timestamps."""
    legs = trip.get("legs", [])
    if isinstance(legs, dict):
        legs = [legs]

    features = []
    for leg in legs:
        path_str = leg.get("path", "")
        stop_seq = leg.get("stopSeq", [])
        if isinstance(stop_seq, dict):
            stop_seq = [stop_seq]

        if not path_str:
            continue

        coords = parse_path_coords(path_str)
        if len(coords) < 2:
            continue

        timestamps = interpolate_timestamps(coords, stop_seq)
        if not timestamps:
            continue

        # Build coordinate array with timestamps [lon, lat, alt, timestamp]
        coords_with_time = []
        for i, (c, t) in enumerate(zip(coords, timestamps)):
            coords_with_time.append([c[0], c[1], 0, t])

        mode = leg.get("mode", {})
        feature = {
            "type": "Feature",
            "properties": {
                "line": mode.get("number", line_name),
                "direction": mode.get("destination", direction),
                "product": mode.get("product", "Stadtbahn"),
                "color": color,
            },
            "geometry": {
                "type": "LineString",
                "coordinates": coords_with_time,
            },
        }
        features.append(feature)

    return features


def main():
    print("Fetching Freiburg tram trips from EFA API...")

    # First discover actual destinations for each line
    all_features = []
    colors = {
        "1": "#e6194b",
        "2": "#3cb44b",
        "3": "#4363d8",
        "4": "#f58231",
        "5": "#911eb4",
    }

    for line_num in ["1", "2", "3", "4", "5"]:
        print(f"\nLine {line_num}: finding destinations...")
        dests = find_terminal_stops(line_num)
        print(f"  Destinations: {dests}")

        if not dests:
            print(f"  No destinations found for line {line_num}, skipping")
            continue

        # Fetch trips from Bertoldsbrunnen to each destination at different times
        for dest_id, dest_name in dests:
            for hour in [7, 8, 9, 12, 15, 17, 18]:
                for minute in [0, 30]:
                    print(f"  Fetching trip -> {dest_name} at {hour}:{minute:02d}...")
                    try:
                        trip = fetch_trip("6930100", dest_id, hour, minute)
                        if trip:
                            features = build_trip_geojson_feature(
                                trip, line_num, dest_name, colors.get(line_num, "#ffffff")
                            )
                            all_features.extend(features)
                            print(f"    Got {len(features)} leg(s)")
                        time.sleep(0.3)
                    except Exception as e:
                        print(f"    Error: {e}")

            # Also fetch reverse direction
            for hour in [7, 8, 9, 12, 15, 17, 18]:
                for minute in [0, 30]:
                    print(f"  Fetching trip {dest_name} -> Bertoldsbrunnen at {hour}:{minute:02d}...")
                    try:
                        trip = fetch_trip(dest_id, "6930100", hour, minute)
                        if trip:
                            features = build_trip_geojson_feature(
                                trip, line_num, "Bertoldsbrunnen", colors.get(line_num, "#ffffff")
                            )
                            all_features.extend(features)
                            print(f"    Got {len(features)} leg(s)")
                        time.sleep(0.3)
                    except Exception as e:
                        print(f"    Error: {e}")

    print(f"\nTotal trip features: {len(all_features)}")

    geojson = {
        "type": "FeatureCollection",
        "features": all_features,
    }

    output_file = "freiburg_tram_trips.geojson"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(geojson, f)

    print(f"Saved to {output_file}")
    print(f"Load this file in Kepler.gl and select 'Trip' layer type.")
    print(f"The timestamp field enables the animation playback.")


if __name__ == "__main__":
    main()

"""
Integrate freiburg_tram_trips.geojson into the existing Kepler.gl HTML
as a Trip layer with animated moving points.
"""

import json
import re


def build_tram_dataset(geojson_path):
    """Build a Kepler.gl dataset from the tram trips GeoJSON."""
    with open(geojson_path, "r", encoding="utf-8") as f:
        geojson = json.load(f)

    # Build allData array - each row is [geojson_feature, prop1, prop2, ...]
    fields = [
        {"name": "_geojson", "type": "geojson", "format": "", "analyzerType": "GEOMETRY"},
        {"name": "line", "type": "string", "format": "", "analyzerType": "STRING"},
        {"name": "direction", "type": "string", "format": "", "analyzerType": "STRING"},
        {"name": "product", "type": "string", "format": "", "analyzerType": "STRING"},
        {"name": "color", "type": "string", "format": "", "analyzerType": "STRING"},
    ]

    all_data = []
    for feature in geojson["features"]:
        props = feature.get("properties", {})
        row = [
            feature,
            props.get("line", ""),
            props.get("direction", ""),
            props.get("product", ""),
            props.get("color", ""),
        ]
        all_data.append(row)

    dataset = {
        "version": "v1",
        "data": {
            "id": "tram_trips",
            "label": "freiburg_tram_trips.geojson",
            "color": [0, 255, 200],
            "allData": all_data,
            "fields": fields,
        },
    }
    return dataset


def build_trip_layer_config():
    """Build Kepler.gl Trip layer configuration."""
    return {
        "id": "tram_trip_layer",
        "type": "trip",
        "config": {
            "dataId": "tram_trips",
            "columnMode": "geojson",
            "label": "Tram Trips",
            "color": [0, 255, 200],
            "highlightColor": [252, 242, 26, 255],
            "columns": {"geojson": "_geojson"},
            "isVisible": True,
            "visConfig": {
                "opacity": 0.8,
                "thickness": 4,
                "colorRange": {
                    "name": "Custom",
                    "type": "custom",
                    "category": "Custom",
                    "colors": [
                        "#e6194b",
                        "#3cb44b",
                        "#4363d8",
                        "#f58231",
                        "#911eb4",
                    ],
                },
                "trailLength": 120,
                "sizeRange": [0, 10],
            },
            "hidden": False,
            "textLabel": [
                {
                    "field": None,
                    "color": [255, 255, 255],
                    "size": 18,
                    "offset": [0, 0],
                    "anchor": "start",
                    "alignment": "center",
                    "outlineWidth": 0,
                    "outlineColor": [255, 0, 0, 255],
                    "background": False,
                    "backgroundColor": [0, 0, 200, 255],
                }
            ],
        },
        "visualChannels": {
            "colorField": {"name": "line", "type": "string"},
            "colorScale": "ordinal",
            "sizeField": None,
            "sizeScale": "linear",
        },
    }


def main():
    print("Loading tram trips data...")
    tram_dataset = build_tram_dataset("freiburg_tram_trips.geojson")
    print(f"  {len(tram_dataset['data']['allData'])} trip features loaded")

    print("Reading existing HTML...")
    with open("freiburg_streetmap.html", "r", encoding="utf-8") as f:
        html = f.read()

    # Find the datasets line and parse it
    # Pattern: const datasets = [...];
    ds_match = re.search(r"const datasets = (\[.*?\]);\s*\n", html, re.DOTALL)
    if not ds_match:
        print("ERROR: Could not find 'const datasets' in HTML")
        return

    datasets_str = ds_match.group(1)
    datasets = json.loads(datasets_str)
    datasets.append(tram_dataset)
    print(f"  Now {len(datasets)} datasets total")

    # Find the config line and parse it
    cfg_match = re.search(r"const config = (\{.*?\});\s*\n", html, re.DOTALL)
    if not cfg_match:
        print("ERROR: Could not find 'const config' in HTML")
        return

    config = json.loads(cfg_match.group(1))

    # Add trip layer to config
    trip_layer = build_trip_layer_config()
    config["config"]["visState"]["layers"].append(trip_layer)

    # Add tooltip config for tram dataset
    tooltip_fields = config["config"]["visState"]["interactionConfig"]["tooltip"][
        "fieldsToShow"
    ]
    tooltip_fields["tram_trips"] = [
        {"name": "line", "format": None},
        {"name": "direction", "format": None},
        {"name": "product", "format": None},
    ]

    # Enable animation
    config["config"]["visState"]["animationConfig"] = {
        "currentTime": None,
        "speed": 1,
    }

    # Replace datasets and config in HTML
    new_datasets_str = json.dumps(datasets, ensure_ascii=False)
    new_config_str = json.dumps(config, ensure_ascii=False)

    html = html[: ds_match.start(1)] + new_datasets_str + html[ds_match.end(1) :]
    # Re-find config match after datasets replacement shifted positions
    cfg_match2 = re.search(r"const config = (\{.*?\});\s*\n", html, re.DOTALL)
    html = html[: cfg_match2.start(1)] + new_config_str + html[cfg_match2.end(1) :]

    # Write output
    output = "freiburg_streetmap_with_trams.html"
    with open(output, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Saved to {output}")

    # Also copy to public/ for Vercel
    with open("public/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print("Updated public/index.html for Vercel")


if __name__ == "__main__":
    main()
